# 产品需求文档（PRD）

## 1. 产品概述

ModelCompass 是面向多个 AI 应用的轻量、API First 模型配置方案管理与分发中心。核心实体为 `ModelProfile`：一份自包含、可独立修订的模型调用配置。

多个 AI 应用引用同一个 `profile_id`，获取完整运行时配置后自行直连上游模型服务。卡片只是前端展示形式，不再作为领域和 API 命名。

## 2. 核心概念

| 概念 | 定义 |
| --- | --- |
| ModelProfile | 包含模型、协议、连接、默认参数和能力元数据的配置方案 |
| `profile_id` | 稳定唯一标识，多个应用通过它引用同一配置 |
| `revision` | 服务端维护的修订号，创建为 1，成功更新递增 |
| `runtime-config` | 解析后供应用直接构造上游客户端的完整配置 |
| 卡片/表格 | 前端展示形式，不属于公开领域抽象 |

同一上游模型可以存在多个 ModelProfile，例如“通用对话”“低随机性代码生成”和“生产环境”。

## 3. 路径与命名空间

共享域名或统一网关下使用：

```text
/model-compass/api/v1/model-profiles
```

独立域名部署可使用 `/api/v1/model-profiles`。`v1` 是公开 API 契约版本，项目发布版本变化不要求修改该版本。

路径规则：

- 小写、复数、连字符资源名。
- ID 使用 UUID 路径参数 `profile_id`。
- 运维与文档接口放在 `/model-compass/` 下，不加 `/api/v1`。
- 不在路径中放置环境名、项目版本或用户信息。

## 4. 模型类型与协议

| `model_type` | 允许的 `protocol` | `endpoint` |
| --- | --- | --- |
| `llm` | `openai.chat_completions` | `/chat/completions` |
| `llm` | `openai.responses` | `/responses` |
| `multimodal_llm` | `openai.chat_completions` | `/chat/completions` |
| `multimodal_llm` | `openai.responses` | `/responses` |
| `embedding` | `openai.embeddings` | `/embeddings` |
| `rerank` | `jina.rerank` | `/rerank` |
| `asr` | `openai.audio_transcriptions` | `/audio/transcriptions` |
| `tts` | `openai.audio_speech` | `/audio/speech` |

`base_url` 包含版本前缀。完整上游地址为 `rstrip(base_url, "/") + endpoint`。

## 5. MVP 功能需求

### 5.1 ModelProfile 管理

| 编号 | 需求 | 验收要点 |
| --- | --- | --- |
| PRO-001 | 摘要列表 | 分页并按关键字、类型、协议和状态筛选，不返回密钥或大型 JSON |
| PRO-002 | 创建 Profile | 一次提交模型、连接、协议、默认参数和元数据 |
| PRO-003 | 输入校验 | 校验 URL、Bearer Key、JSON 对象和类型/协议组合 |
| PRO-004 | 管理详情 | 返回完整配置和 `enabled`，包含停用配置 |
| PRO-005 | 部分更新 | 支持嵌套连接部分更新，ID 不变，revision 递增 |
| PRO-006 | 严格空值 | 只有 `description` 可为显式 null，其余返回 422 |
| PRO-007 | 乐观并发 | 更新和删除支持 If-Match，冲突返回 412 |
| PRO-008 | 启停用与删除 | 停用后 runtime-config 返回 404；删除后管理接口也返回 404 |
| PRO-009 | 同模型多方案 | 模型 ID 和名称不设唯一约束 |
| PRO-010 | 创建幂等 | Idempotency-Key 重放返回原 Profile，不同请求体返回 409 |
| PRO-011 | 响应定位 | 创建返回 Location、ETag、Idempotency-Replayed |

### 5.2 运行时消费

| 编号 | 需求 | 验收要点 |
| --- | --- | --- |
| RUN-001 | 完整运行时配置 | 按 profile_id 一次返回全部上游连接和模型参数 |
| RUN-002 | 只分发启用配置 | 不存在或停用时返回 `404 NOT_FOUND` |
| RUN-003 | 条件读取 | 返回 revision ETag，支持 If-None-Match 和 304 |
| RUN-004 | 配置发现 | 应用可通过摘要列表的 `enabled=true` 查询可用 Profile |

### 5.3 管理台

| 编号 | 需求 | 验收要点 |
| --- | --- | --- |
| UI-001 | 模型配置单页 | 摘要列表、筛选、新建、编辑、启停用、预览和删除 |
| UI-002 | 单表单创建 | 同一表单编辑模型和连接信息 |
| UI-003 | 详情加载编辑 | 编辑前通过管理详情获取完整配置，不在列表中读取密钥 |
| UI-004 | 并发保护 | 编辑、启停用和删除自动携带 If-Match |
| UI-005 | 运行时预览 | 调用 runtime-config 并展示相同 JSON |
| UI-006 | 规范链接 | 页面位于 `/model-compass/model-profiles`，文档链接位于 `/model-compass/` |
| UI-007 | 创建前健康测试 | 表单内提供“仅测试连接”和“测试模型健康”按钮；显示状态、延迟、HTTP 状态码与脱敏错误；修改表单后提示旧结果失效 |
| UI-008 | 健康列表与详情 | 列表展示独立健康状态列与“健康”入口；抽屉展示摘要、监控策略编辑、立即检查与分页历史 |

### 5.4 模型健康测试与监控

| 编号 | 需求 | 验收要点 |
| --- | --- | --- |
| HLH-001 | 草稿探针不落库 | `POST .../health-checks` 接收完整 ModelProfileCreate，支持 `model` 和 `connectivity` 模式，不创建 Profile、不写历史 |
| HLH-002 | 全协议模型探针 | 覆盖 Chat、Responses、Embedding、Jina Rerank、ASR（WAV multipart）、TTS；校验 HTTP 2xx 与响应结构 |
| HLH-003 | 参数覆盖约束 | 默认不合并业务 `default_params`（TTS `voice` 除外）；`params_override` 拒绝 model/messages/input 等运行时字段和密钥字段 |
| HLH-004 | 健康状态机 | 状态为 `unknown/healthy/degraded/unhealthy`；408/429 为 degraded；401/403/404/400/422/结构错误立即 unhealthy；超时/5xx 达到阈值才 unhealthy；从 unhealthy 恢复需连续 2 次成功 |
| HLH-005 | 不影响业务开关与自身健康 | 上游异常不修改 Profile `enabled`、不递增 Profile `revision`、不改变 `/model-compass/healthz` 结果 |
| HLH-006 | 版本与过期提示 | 摘要返回 `stale` 和 `revision_outdated`；探针期间配置被修改时 `last_checked_revision` 保留探针发起版本 |
| HLH-007 | 周期监控租约 | 使用 MySQL 条件更新租约去重，单 Profile 同时最多一个模型检查；租约崩溃自动过期；支持退避、抖动和 14 天历史清理 |
| HLH-008 | 独立策略并发锁 | 监控策略使用独立 `health_revision` 和 ETag/If-Match；周期状态更新不递增 `health_revision` |
| HLH-009 | 安全边界 | 探针禁用重定向，超时上限 30 秒，响应体限 64KB（音频 1MB），拒绝 link-local 目标地址，错误脱敏且不保存模型输出 |
| HLH-010 | Prometheus 指标 | `GET /model-compass/metrics` 输出 up、状态 one-hot、stale、延迟、最近成功时间与历史计数指标，不含 API Key |

### 5.5 兼容与迁移

| 编号 | 需求 | 验收要点 |
| --- | --- | --- |
| COMP-001 | 旧 API 兼容 | 旧 `/api/v1/model-cards` CRUD 和 `/config` 暂时可用 |
| COMP-002 | 弃用标记 | 旧 API 响应带 `Deprecation: true` 和 `Link` 后继路径 |
| COMP-003 | 数据保留 | 表重命名保留 ID、revision、幂等键和全部配置字段 |
| MIG-001 | 历史数据升级 | 支持 v0.1 连接/模型数据升级到 ModelProfile；0005 为既有 Profile 回填健康摘要且不改变原字段 |

### 5.6 Python SDK（第一期）

| 编号 | 需求 | 验收要点 |
| --- | --- | --- |
| SDK-001 | 独立打包与类型支持 | 位于 `sdk/python/`，发行名与导入名均为 `modelcompass`，支持 Python `>=3.10`，仅依赖 httpx/pydantic/typing-extensions，wheel 含 `py.typed` 且不含服务端代码 |
| SDK-002 | 管理客户端 | 同步 `ModelCompassClient` 与异步 `AsyncModelCompassClient` 覆盖全部 ModelProfile CRUD、`runtime-config` 与全部健康接口；`.profiles`/`.health` 资源命名空间 |
| SDK-003 | 并发与幂等辅助 | 创建默认自动生成 UUID4 `Idempotency-Key`；更新/删除 `expected_revision` 自动转为 `If-Match`；`health.update_monitor` 使用 `expected_health_revision` |
| SDK-004 | 运行时配置 Provider | 提供同步/异步 `ModelConfigProvider`，默认 60s TTL 内存缓存、过期后台异步刷新并立即返回旧值、ETag 304 条件请求、单 Profile singleflight 合并 |
| SDK-005 | 高可用降级与离线模式 | 网络/超时/429/5xx 故障在 `stale_if_error=True` 下沿用旧缓存；支持预取 `prefetch`、per-call/字典/JSON 文件三种 fallback、`serve_stale_on_disabled` 开关与 `offline=True` 纯离线模式；404 默认抛 `ProfileUnavailableError` |
| SDK-006 | OpenAI 适配与安全 | `to_openai_kwargs()` 与 `default_params` 正确分离，`chat_kwargs()` 固定 `model`；`api_key` 不出现在 `repr()`，响应模型不可变且 Provider 返回深拷贝，默认不将密钥写入磁盘 |
| SDK-007 | 错误、超时与重试 | 提供对齐服务端 `{code,message,details}` 的异常层级（含 412 当前 revision 属性、409 细分错误）；探针类调用自动放宽 HTTP 超时；GET/草稿测试/带幂等键的 create 默认重试，PATCH/DELETE 默认不重试 |
| SDK-008 | 生命周期与构建分发 | 支持 `with`/`async with`、后台线程/任务懒启动避免 fork 问题、自定义 `http_client` 注入（不关闭外部客户端）；提供单元测试（覆盖率 >=85%）、真实服务集成测试、wheel/sdist 构建与离线 wheelhouse 安装说明 |

## 6. 非目标

- 模型请求代理、协议转换、路由和计费。
- 用户、登录、角色、权限、审计。
- 历史内容版本和一键回滚。
- 实时推送或第三方客户端原生配置写入。
- 强制使用统一域名部署。

## 7. 验收场景

1. 应用使用 `MODELCOMPASS_API_BASE_URL=http://host:8000/model-compass/api/v1` 拼接 `/model-profiles`。
2. 多个应用引用同一 `profile_id`，读取相同 revision 和 runtime-config。
3. 修改连接后 revision 和 ETag 更新，旧 If-Match 得到 412，旧 If-None-Match 得到完整新配置。
4. 未修改的轮询携带正确 If-None-Match 时得到 304。
5. 停用后 runtime-config 返回 404，管理详情仍可读取。
6. 旧 `/api/v1/model-cards` 在迁移期可继续读取同一数据并带弃用标记。
7. 独立域名与共享域名两种部署路径均通过验证。
