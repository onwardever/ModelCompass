# 开发计划与实施状态

## 1. 当前状态

| 阶段 | 状态 | 交付 |
| --- | --- | --- |
| ModelProfile 抽象 | 完成 | ModelProfile、profile_id、数据库表 model_profiles |
| 服务命名空间 | 完成 | `/model-compass/api/v1/model-profiles` |
| 运行时消费 | 完成 | `runtime-config`、ETag 与 304 |
| 管理台与静态资源 | 完成 | `/model-compass/model-profiles`、资源前缀 `/model-compass/assets` |
| 运维与文档 | 完成 | `/model-compass/healthz`、`docs`、`openapi.json` |
| 数据迁移 | 完成 | 0004 表名、索引名和检查约束名升级，数据不变 |
| 兼容路由 | 完成 | 旧 model-cards CRUD 和 `/config` 带弃用标记继续工作 |
| 既有 API 强化 | 完成 | 严格空值、If-Match、摘要列表、创建幂等 |
| 健康探针与草稿测试 | 完成 | 六协议模型探针 + TCP/TLS 连通探针、参数覆盖过滤、脱敏与资源上限 |
| 健康状态机与历史 | 完成 | unknown/healthy/degraded/unhealthy、阈值与恢复规则、历史分页与 14 天清理 |
| 周期监控与租约 | 完成 | MySQL 条件更新租约、ThreadPoolExecutor 后台调度、退避与抖动 |
| 健康 API 与指标 | 完成 | health-checks、health-summary、health、health-monitor 接口与 `/model-compass/metrics` |
| 健康数据迁移 | 完成 | 0005 创建两张健康表并回填既有 Profile，保留原配置与 revision |
| 管理台健康交互 | 完成 | 表单测试按钮与结果失效提示、健康列、HealthDrawer 监控与历史 |
| 健康文档与契约 | 完成 | OpenAPI 0.5.0 契约、08 健康监控专题文档、README/PRD/架构/数据模型同步 |
| Python SDK 第一期 | 完成 | `sdk/python/` 独立包（`modelcompass` 0.1.0），同步/异步管理客户端、`ModelConfigProvider`、OpenAI 适配、异常与重试 |
| Python SDK 测试与打包 | 完成 | 29 项单元测试（分支覆盖率 91.59%）、真实 Docker 服务集成测试、wheel/sdist 构建与干净环境安装验证、离线部署文档同步 |

## 2. 实施任务

| ID | 任务 | 验收重点 |
| --- | --- | --- |
| P-01 | 领域与类名从 Card 改为 Profile | API、Schema、Service、ORM 和前端一致 |
| P-02 | 数据库表与约束命名迁移 | 升级和降级保留数据及索引 |
| P-03 | 规范路径与 runtime-config | OpenAPI 只包含规范路径 |
| P-04 | 服务根下的运维与 UI | docs、OpenAPI、health、SPA 和资源路径无冲突 |
| P-05 | 旧 API 兼容 | CRUD、`/config`、Deprecation、Link 和 Location 正确 |
| P-06 | 前端 ModelProfile 命名 | 无 ModelCard 残留类型和路径 |
| P-07 | 全量验证 | 静态检查、MySQL 集成、迁移与 Playwright |
| H-01 | 0005 迁移与回填验证 | 真实 MySQL 升降级通过，回填数据保留原 Profile revision |
| H-02 | 探针与状态机集成测试 | 本地假模型 HTTP 服务覆盖六协议、429/401/5xx 状态流转与恢复，不访问外网 |
| H-03 | 租约与策略并发测试 | 活跃租约返回 409、周期任务跳过；health_revision If-Match 412；Prometheus 无密钥泄露 |
| H-04 | 前端与 E2E 测试 | Vitest 覆盖草稿测试与 HealthDrawer；E2E 通过 compose 内 fake-model 服务完成端到端健康验证 |
| S-01 | SDK 包骨架与模型异常 | `py310` 兼容、mypy strict、PEP 561 `py.typed`、api_key 脱敏与不可变模型 |
| S-02 | SDK 管理客户端 | 全部 CRUD/runtime-config/health 接口，幂等键、If-Match、ETag 304、探针超时放大与重试规则 |
| S-03 | SDK 运行时 Provider | TTL 缓存、后台 304 续期、快照深拷贝无竞态、singleflight、stale/fallback/offline 与回调 |
| S-04 | SDK 测试与离线分发 | `respx` 单元测试覆盖率 >=85%、真实 Docker 实例集成测试、wheel 干净环境安装与离线 wheelhouse 说明 |

## 3. 工程约定

- 完整 Base URL 由应用环境配置，业务路径中不写死环境域名。
- `v1` 是公开契约版本，项目版本变化不改 API 路径。
- 管理详情与 runtime-config 的语义不混淆。
- 兼容路径不出现在规范 OpenAPI，但必须有契约测试。
- 数据迁移必须验证升级、降级和数据保留。
- 数据库集成测试只使用 MySQL 8.0。
- 测试环境必须设置 `MODELCOMPASS_HEALTH_MONITOR_ENABLED=false`（已在 `tests/conftest.py` 默认设置），调度器逻辑通过 `run_due_once()` 或 `execute_profile_probe` 确定性测试，避免后台线程时间竞态。
- 健康测试只访问本地假模型服务或 compose 内 `fake-model` 服务，不在 CI/测试中调用真实外部模型供应商。

## 4. 质量门禁

```bash
uv lock --check
uv run ruff check app alembic tests
uv run ruff format --check app alembic tests
uv run mypy app
uv run pytest

cd frontend
npm run lint
npm run typecheck
npm run format:check
npm run test:run
npm run build
npm run e2e
```

完整服务端与前端验证使用 `bash scripts/docker-test.sh`。

Python SDK 质量门禁（独立于服务端环境，在 `sdk/python/` 下使用 uv 管理）：

```bash
bash scripts/check-sdk.sh
# 可选：对运行中的服务端执行真实集成测试
cd sdk/python && MODELCOMPASS_LIVE_TEST=1 uv run pytest tests/integration/test_sdk_live.py --no-cov
```
