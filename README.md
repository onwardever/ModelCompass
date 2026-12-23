# ModelCompass

[![Repository](https://img.shields.io/badge/GitHub-onwardever%2FModelCompass-blue)](https://github.com/onwardever/ModelCompass)
[![PyPI - modelcompass](https://img.shields.io/pypi/v/modelcompass?label=modelcompass%20PyPI)](https://pypi.org/project/modelcompass/)

面向多 AI 应用的轻量、API First 模型配置方案（ModelProfile）管理与分发中心。

源码仓库：https://github.com/onwardever/ModelCompass

> 许可证说明：Python SDK（`sdk/python/` 目录）采用 Apache-2.0 开源许可证发布（见 `sdk/python/LICENSE`）；ModelCompass 服务端代码当前按 `pyproject.toml` 声明为专有许可（`Proprietary`）。

一个 ModelProfile 是一份自包含、可独立修订的模型调用配置，包含模型、协议、默认参数和上游连接。多个应用可以引用同一个 `profile_id`，获取完整运行时配置后自行直连上游模型服务。中心只负责配置控制面，不转发模型请求。

## 领域语言与路径

- 领域实体：`ModelProfile`。
- 中文界面：**模型配置**。
- 引用标识：`profile_id`，即卡片配置的数据库 `id`。
- 修订号：`revision`，创建为 1，每次成功更新加 1。
- 前端展示：可以使用卡片或表格，领域和 API 不再使用 Card 命名。

## 推荐路径结构

共享域名、端口或反向代理下使用服务命名空间：

```text
/model-compass/api/v1/model-profiles
```

独立域名部署时可以使用简化形式 `/api/v1/model-profiles`。`/api/v1` 中的 `v1` 是公开 API 契约主版本，与项目版本 `0.5.0` 无关。

## 支持的模型与协议

| 模型类型 | `model_type` | `protocol` | `endpoint` |
| --- | --- | --- | --- |
| 大语言模型 | `llm` | `openai.chat_completions` / `openai.responses` | `/chat/completions` / `/responses` |
| 多模态大模型 | `multimodal_llm` | `openai.chat_completions` / `openai.responses` | `/chat/completions` / `/responses` |
| 向量模型 | `embedding` | `openai.embeddings` | `/embeddings` |
| 重排序模型 | `rerank` | `jina.rerank` | `/rerank` |
| 语音识别 | `asr` | `openai.audio_transcriptions` | `/audio/transcriptions` |
| 文字转语音 | `tts` | `openai.audio_speech` | `/audio/speech` |

## 规范 API

| 方法与路径 | 用途 |
| --- | --- |
| `GET /model-compass/api/v1/model-profiles` | 查询配置摘要与筛选 |
| `POST /model-compass/api/v1/model-profiles` | 一次创建完整 ModelProfile |
| `GET /model-compass/api/v1/model-profiles/{profile_id}` | 管理读取完整配置 |
| `PATCH /model-compass/api/v1/model-profiles/{profile_id}` | 部分更新、启停用和 revision 递增 |
| `DELETE /model-compass/api/v1/model-profiles/{profile_id}` | 删除 ModelProfile |
| `GET /model-compass/api/v1/model-profiles/{profile_id}/runtime-config` | 获取启用配置的运行时配置 |
| `POST /model-compass/api/v1/model-profiles/health-checks` | 未保存草稿的健康/连通测试（不落库） |
| `GET /model-compass/api/v1/model-profiles/health-summary` | 各健康状态配置数量统计 |
| `GET /model-compass/api/v1/model-profiles/{profile_id}/health` | 查询健康摘要与监控策略（独立 health_revision ETag） |
| `PATCH /model-compass/api/v1/model-profiles/{profile_id}/health-monitor` | 更新监控策略（If-Match 乐观锁） |
| `POST /model-compass/api/v1/model-profiles/{profile_id}/health-checks` | 立即检查已保存配置并写入历史 |
| `GET /model-compass/api/v1/model-profiles/{profile_id}/health-checks` | 分页查询检查历史 |

### 模型健康测试与监控

- 新建/编辑弹窗支持“仅测试连接”（TCP/TLS 连通性）和“测试模型健康”（真实轻量模型调用，覆盖全部六类协议）。
- 后台周期监控默认每 300 秒检查一次，使用 MySQL 租约防止多实例重复执行，带阈值状态机、指数退避和 14 天历史清理。
- 上游健康异常**不会**自动停用 Profile（`enabled` 不变），**不会**改变服务自身 `/healthz` 或递增 `profile.revision`。
- 健康详情抽屉提供状态、最近检查/成功时间、监控策略编辑、立即检查与检查历史。
- Prometheus 指标暴露在 `/model-compass/metrics`（健康状态、延迟、最近成功时间、stale 等），上游 API Key 不会出现在指标或日志中。

详细设计、状态机与告警规则示例见 [模型健康测试与监控设计](docs/08-health-monitoring.md)。

## Python SDK

面向 Python 应用提供官方 SDK（发行名与导入名均为 `modelcompass`，支持 Python `>=3.10`，Apache-2.0 许可证，已发布至 PyPI：https://pypi.org/project/modelcompass/ ，与服务端代码独立打包，源码位于 `sdk/python/`）：

- **配置管理客户端**：`ModelCompassClient` / `AsyncModelCompassClient`，提供 `.profiles`（CRUD、`runtime-config`、ETag 304、`If-Match`、创建自动幂等键）与 `.health`（草稿测试、手动检查、监控策略、历史）全部接口。
- **运行时配置加载器**：`ModelConfigProvider` / `AsyncModelConfigProvider`，提供内存 TTL 缓存、过期后台条件刷新（304 复用）、故障旧值兜底（stale-if-error）、启动预取 `prefetch`、fallback/离线模式与 `on_update` 回调。
- **OpenAI 适配**：`config.openai_client()` / `config.async_openai_client()` 和 `chat_kwargs()` 直接生成原生 OpenAI 客户端参数，不代理模型推理；`api_key` 在 `repr()` 中自动脱敏。

```bash
# 从 PyPI 直接安装（推荐）
pip install modelcompass
pip install "modelcompass[openai]"

# 或从本地源码目录安装
pip install ./sdk/python
pip install "./sdk/python[openai]"
```

```python
from modelcompass import ModelConfigProvider

with ModelConfigProvider("http://127.0.0.1:8000/model-compass/api/v1", cache_ttl=60) as provider:
    config = provider.get("<profile_id>")
    client = config.openai_client()   # 需 pip install "./sdk/python[openai]"
    resp = client.chat.completions.create(
        messages=[{"role": "user", "content": "你好"}],
        **config.chat_kwargs(),
    )
```

SDK 使用说明见 [sdk/python/README.md](sdk/python/README.md)，设计与实现文档见 [Python SDK 设计与使用指南](docs/10-python-sdk.md)。

### 运维与文档路径

```text
/model-compass/healthz
/model-compass/metrics
/model-compass/openapi.json
/model-compass/docs
/model-compass/
/model-compass/assets/...
```

这些路径不进入 `/api/v1`，避免和业务资源版本混在一起。

## 兼容迁移

以下旧接口暂时保留，响应带 `Deprecation: true` 和指向规范资源组的 `Link` 头：

```text
/api/v1/model-cards
/api/v1/model-cards/{profile_id}
/api/v1/model-cards/{profile_id}/config
```

旧接口与规范接口共享同一个 ModelProfile 数据库模型。旧 `/config` 映射到新的 `runtime-config`。建议已接入应用改用 `MODELCOMPASS_API_BASE_URL`，不再硬编码旧前缀。

## 配置示例

```json
{
  "id": "8b59de50-aa6d-4f83-972d-f7b4f84c7988",
  "name": "通用 DeepSeek 对话",
  "model": "deepseek-chat",
  "model_type": "llm",
  "protocol": "openai.chat_completions",
  "endpoint": "/chat/completions",
  "connection": {
    "provider": "deepseek",
    "base_url": "https://api.deepseek.com/v1",
    "api_key": "sk-example",
    "auth_type": "bearer",
    "headers": {},
    "timeout_seconds": 60,
    "max_retries": 2
  },
  "default_params": { "temperature": 0.2 },
  "capabilities": { "streaming": true },
  "metadata": {},
  "enabled": true,
  "revision": 1
}
```

## API 保障

- 列表只返回 `ModelProfileSummary`，不返回 API Key、请求头或大型 JSON 字段。
- 创建支持 `Idempotency-Key`，返回 `Location`、`ETag` 和 `Idempotency-Replayed`。
- 更新与删除支持 `If-Match`，revision 冲突返回 412。
- 运行时配置支持 `If-None-Match`，未变化返回 304。
- PATCH 只有 `description` 可以显式为 null，其余字段返回 422。

## Docker 快速启动

```bash
docker compose up --build -d
```

启动后自动执行迁移（0005 为既有 Profile 回填健康摘要记录，保留原配置、ID 与 revision）。

- 管理台：http://127.0.0.1:8000/model-compass/model-profiles
- Swagger UI：http://127.0.0.1:8000/model-compass/docs
- OpenAPI：http://127.0.0.1:8000/model-compass/openapi.json
- 服务健康检查：http://127.0.0.1:8000/model-compass/healthz
- Prometheus 指标：http://127.0.0.1:8000/model-compass/metrics

监控后台参数可通过 `.env` 或环境变量调整：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MODELCOMPASS_HEALTH_MONITOR_ENABLED` | `true` | 是否启动后台周期健康监控调度器 |
| `MODELCOMPASS_HEALTH_MONITOR_CONCURRENCY` | `4` | 单实例最大并发探针数 |
| `MODELCOMPASS_HEALTH_MONITOR_POLL_SECONDS` | `5` | 调度器扫描到期任务的间隔秒数 |

```bash
docker compose ps
docker compose logs -f app
docker compose down
```

## 使用 Docker 运行全部测试

```bash
bash scripts/docker-test.sh
```

脚本运行后端静态检查和 pytest、前端检查与测试，以及独立 MySQL 上的 Playwright E2E（通过 compose 内置的 `fake-model` 假模型服务完成健康探针场景，不访问外部模型供应商）。

Python SDK 的质量门禁与测试单独执行：

```bash
bash scripts/check-sdk.sh
# 针对运行中的 Docker ModelCompass 跑真实 SDK 集成测试：
cd sdk/python && MODELCOMPASS_LIVE_TEST=1 uv run pytest tests/integration/test_sdk_live.py --no-cov
```

如需用宿主机已安装的 Playwright 浏览器调试 E2E，`app-e2e` 已映射 `127.0.0.1:28081`，可启动 `db-e2e`、`app-e2e`、`fake-model` 后设置 `E2E_BASE_URL=http://127.0.0.1:28081/model-compass` 执行 `npx playwright test`。

## 内网离线部署

无需源码构建的内网离线部署包位于 `release/` 目录，提供 `modelcompass-offline-0.5.0-amd64.tar.gz`（x86_64）与 `modelcompass-offline-0.5.0-arm64.tar.gz`（ARM64）两种架构。解压后运行 `./load-and-start.sh`（Linux）或 `load-and-start.ps1`（Windows Docker Desktop）即可导入应用与 MySQL 镜像并离线启动。也可直接使用仓库内的 `compose.offline.yaml`，或用 `bash scripts/export-offline.sh --arch amd64|arm64` 重新生成离线包。完整步骤与升级备份说明见 [内网离线部署指南](docs/09-offline-deployment.md)。

## 本地开发

```bash
git clone https://github.com/onwardever/ModelCompass.git
cd ModelCompass
cp .env.example .env
docker compose up -d db
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

另开终端：

```bash
cd frontend
npm ci
npm run openapi:generate
npm run dev
```

Vite 管理台位于 http://127.0.0.1:5173/model-compass/，API 请求会代理到后端。

质量检查：

```bash
bash scripts/check-backend.sh
bash scripts/check-frontend.sh
```

## 项目结构

```text
app/
├── api/model_profiles.py       # ModelProfile CRUD 与 runtime-config
├── api/health.py               # 健康测试、策略与历史接口
├── health/probes.py            # 六协议模型探针与 TCP/TLS 连通探针
├── health/service.py           # 状态机、MySQL 租约、历史与策略服务
├── health/scheduler.py         # 后台周期监控调度器
├── health/metrics.py           # Prometheus 指标渲染
├── schemas/                    # ModelProfile 与健康契约
├── services/model_profiles.py  # 事务、revision、幂等和状态规则
├── models/                     # ModelProfileRecord 与健康表 ORM
└── static/                     # 生产镜像中的前端构建产物
alembic/                        # 数据库迁移（0004 改名 model_profiles，0005 健康表）
frontend/
├── src/components/             # 配置表单（含草稿测试）、HealthDrawer、ConfigPreview
├── src/pages/                  # 模型配置单页
├── src/api/                    # OpenAPI 类型与 Fetch 客户端
└── e2e/                        # Playwright 场景
tests/                          # 服务端单元、API、健康状态机、迁移和真实 MySQL 测试
sdk/python/                     # 官方 Python SDK（独立 pyproject.toml、uv.lock、测试与构建）
```

## 文档导航

| 文档 | 内容 |
| --- | --- |
| [竞品调研与产品定位](docs/01-competitive-research.md) | 开源产品抽象与 ModelCompass 定位 |
| [产品需求文档](docs/02-product-requirements.md) | ModelProfile、路径、兼容和验收 |
| [技术架构与选型](docs/03-architecture-and-tech-stack.md) | 服务命名空间、模块、流程和部署 |
| [数据模型与配置格式](docs/04-data-model.md) | `model_profiles`、revision 和迁移 |
| [API 设计](docs/05-api-design.md) | 规范 API、兼容 API、错误和消费示例 |
| [OpenAPI 3.1 契约](docs/openapi.yaml) | 机器可读接口定义 |
| [实施路线图](docs/06-roadmap.md) | SDK、可选共享凭证、安全和协议扩展 |
| [开发计划与实施状态](docs/07-development-plan.md) | 实施状态、质量门禁和开发规范 |
| [模型健康测试与监控设计](docs/08-health-monitoring.md) | 开源对比、六协议探针、状态机、租约调度与 Prometheus 告警 |
| [内网离线部署指南](docs/09-offline-deployment.md) | 镜像导出导入、`compose.offline.yaml`、离线包使用与升级备份 |
| [Python SDK 设计与使用指南](docs/10-python-sdk.md) | SDK 参考调研、缓存与降级策略、接口映射、重试与离线安装 |

## 边界

当前不包含用户、权限、审计、模型流量代理、协议转换、用量计费、实时推送或第三方客户端原生配置写入。API Key 明文存储并随运行时配置返回，服务面向本机或可信内网。
