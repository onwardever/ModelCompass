# 技术架构与选型

## 1. 架构原则

- 领域抽象为 ModelProfile，前端展示形式与领域命名解耦。
- 共享入口使用 `/model-compass/` 服务命名空间，独立域名可以简化路径。
- 管理配置与运行时消费分离：管理详情含启停状态，runtime-config 面向上游直连。
- 单服务、MySQL 和 React 同源静态托管，不处理模型流量数据面。

## 2. 系统上下文

```text
React 管理台 (/model-compass/model-profiles)
              │ 同源 API
其他管理工具 ─┼─▶ /model-compass/api/v1/model-profiles ─▶ MySQL model_profiles
AI 应用 ──────┘                                      ▲
   │                                               │ 按 profile_id 获取 runtime-config
   └──────── 直连上游模型服务（不经过中心） ─────────┘
```

应用只配置 `MODELCOMPASS_API_BASE_URL` 和 `profile_id`，不需要硬编码内部路径结构。

## 3. 技术栈

- Python 3.12+、FastAPI、Pydantic 2、SQLAlchemy 2、Alembic、PyMySQL、Uvicorn、httpx（上游健康探针）。
- MySQL 8.0，表名 `model_profiles`。
- React、TypeScript、Vite、Ant Design。
- 多阶段 Docker 构建、非 root 运行、Compose 健康检查。
- pytest、Testcontainers、Vitest、React Testing Library、Playwright 和 GitHub Actions。

## 4. 模块边界

```text
app/api/model_profiles.py       # 规范 CRUD、runtime-config、ETag 和 If-Match
app/api/health.py               # 健康测试、监控策略、检查历史接口（先于 {profile_id} 挂载）
app/schemas/model_profile.py    # ModelProfileCreate/Patch/Read/Summary/RuntimeConfig
app/schemas/health.py           # 健康请求与响应契约
app/services/model_profiles.py  # 查询、行锁、revision、事务、幂等
app/models/entities.py          # ModelProfileRecord → model_profiles
app/models/health.py            # ModelProfileHealth / ModelProfileHealthCheck
app/health/probes.py            # 六协议模型探针与 TCP/TLS 连通探针（httpx）
app/health/service.py           # 健康状态机、MySQL 条件更新租约、历史查询与清理
app/health/scheduler.py         # 后台调度线程 + ThreadPoolExecutor（线程内执行同步探针）
app/health/metrics.py           # Prometheus 文本格式指标渲染
app/domain/protocols.py         # 类型/协议/端点映射
app/core/etag.py                # If-Match 和 If-None-Match
app/main.py                     # lifespan 启停调度器、/model-compass/metrics、静态资源、兼容路由
```

`app/api/router.py` 同时挂载：

1. 规范路径，进入 OpenAPI。
2. 旧 `/api/v1/model-cards` 兼容路径，不进入 OpenAPI。

旧路径复用同一服务层，不维护第二份业务数据。

## 5. 路径分层

| 类型 | 路径 | 说明 |
| --- | --- | --- |
| 业务管理 | `/model-compass/api/v1/model-profiles*` | 版本化资源和公开契约 |
| 运行时消费 | `.../{profile_id}/runtime-config` | 版本化子资源，面向应用 |
| 服务健康检查 | `/model-compass/healthz` | 运维接口，只反映服务与 MySQL 状态，不受上游模型影响 |
| Prometheus 指标 | `/model-compass/metrics` | 运维抓取端点，文本格式，不带 API 版本 |
| OpenAPI | `/model-compass/openapi.json` | 文档入口 |
| Swagger | `/model-compass/docs` | 文档入口 |
| 管理台 | `/model-compass/model-profiles` | SPA 路由 |
| 静态资源 | `/model-compass/assets/*` | Vite 构建产物 |

Vite 的 `base` 设置为 `/model-compass/`，React `BrowserRouter` 的 `basename` 同样设置，确保独立域名下挂在子路径时资源地址正确。

## 6. 核心流程

- 创建：校验输入 → 处理幂等键 → 生成端点 → 事务写入 revision=1 → 返回 Location 和 ETag。
- 更新：行锁读取 → 校验 If-Match → 合并嵌套连接并拒绝非法 null → 重新生成端点 → revision+1 → 返回新 ETag。
- 消费：读取启用 Profile → 若 If-None-Match 匹配返回 304 → 否则返回完整 runtime-config 和 ETag。
- 旧请求：进入同一服务层 → 添加 `Deprecation` 和 `Link` 响应头。

## 6.1 健康监控架构

- 健康探针在同步线程中执行（FastAPI 同步路由线程池或调度器 `ThreadPoolExecutor`），使用 `httpx.Client` 直连上游，禁用重定向并限制响应体大小。
- 每次检查只在外部 HTTP 调用前后短暂访问 MySQL：先用单条条件 `UPDATE` 原子认领租约（`lease_owner` / `lease_until`），随后释放连接调用上游，最后加行锁校验租约归属并提交摘要与历史。多副本部署无需 Redis 或分布式锁中间件。
- 健康状态与 Profile 业务状态解耦：探针不修改 `model_profiles.enabled` 和 `revision`；Profile PATCH 会把健康摘要 `next_check_at` 提前以尽快复测，并通过 `last_checked_revision` 计算 `revision_outdated`。
- 后台调度器在 FastAPI lifespan 中启停，支持 `MODELCOMPASS_HEALTH_MONITOR_ENABLED=false` 关闭（测试环境默认关闭避免后台线程访问测试桩地址）。
- 详细状态机、探针模板与 Prometheus 告警见 [08-health-monitoring.md](./08-health-monitoring.md)。

## 6.2 Python SDK 架构边界

- SDK 位于 `sdk/python/`，是独立的纯客户端包（导入名 `modelcompass`），不导入服务端 `app` 包，也不依赖数据库或 FastAPI；通过公开的 `/model-compass/api/v1` HTTP 接口与服务端通信，因此服务端无需为第一期 SDK 修改任何代码。
- 两类入口分离：`ModelCompassClient`（管理控制面）与 `ModelConfigProvider`（运行时消费面）。消费面通过本地 TTL 内存缓存和 ETag 304 条件请求降低管理端压力；在中心不可达时采用内存旧值兜底，保证消费方 Python 应用的高可用。
- 密钥安全：SDK 默认只在内存中缓存明文上游 `api_key`，`repr()` 脱敏，返回深拷贝避免共享可变对象被业务代码污染；若未来增加磁盘缓存或持久化，必须显式 opt-in 并设置 `0600` 权限。
- 详细设计与实现见 [10-python-sdk.md](./10-python-sdk.md)。

## 7. 兼容策略

旧 `/api/v1/model-cards` CRUD 和 `/config` 暂时保留，用于已生成路径的 AI 应用迁移。兼容路由：

- 不出现在规范 OpenAPI 中。
- 不修改 canonical Location；创建响应的 Location 指向规范 `/model-profiles` 路径。
- 返回 `Deprecation: true` 和 `Link: </model-compass/api/v1/model-profiles>; rel="successor-version"`。

兼容窗口结束后删除旧路由和兼容中间件，规范路径保持不变。

## 8. 部署形态

### 共享域名或端口

外部地址使用：

```text
https://shared.example.com/model-compass/api/v1
```

反向代理按 `/model-compass/` 转发到 ModelCompass。

### 独立域名

外部地址可以简化为：

```text
https://model-compass.example.com/api/v1
```

该形态需要在入口代理或后续服务配置中将 `/api/v1` 映射到当前规范路由；当前代码已直接实现共享域名下的完整路径。

## 9. 一致性与安全边界

- 更新、删除使用数据库行锁，If-Match 防止旧版本覆盖。
- 幂等唯一约束防止并发重复创建，请求哈希防止键被复用于不同内容。
- 列表不返回密钥和大型 JSON；详情与 runtime-config 返回明文 Key，这是当前确认的无认证设计。
- 日志不记录请求体、响应体、API Key 或 Authorization。
- Docker 健康检查使用 `/model-compass/healthz`。
