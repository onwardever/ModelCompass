<div align="center">

# ModelCompass

**面向多 AI 应用的轻量模型配置管理与分发中心**

统一管理自包含的模型配置方案（ModelProfile），为多个 Python 与 HTTP 客户端应用提供可版本追踪的配置分发、模型健康测试与持续监控。应用获取运行时配置后直连上游模型服务，ModelCompass 只负责配置控制面，不代理模型推理流量。

[快速开始](#quickstart) · [Python SDK](#python-sdk) · [API 概览](#api-overview) · [部署指南](#deployment) · [项目文档](#documentation)

[![CI](https://github.com/onwardever/ModelCompass/actions/workflows/ci.yml/badge.svg)](https://github.com/onwardever/ModelCompass/actions/workflows/ci.yml)
[![PyPI - modelcompass](https://img.shields.io/pypi/v/modelcompass?label=SDK%20PyPI)](https://pypi.org/project/modelcompass/)
[![Python versions](https://img.shields.io/pypi/pyversions/modelcompass.svg)](https://pypi.org/project/modelcompass/)
[![API](https://img.shields.io/badge/API-v1-blue)](docs/openapi.yaml)
[![SDK License](https://img.shields.io/badge/SDK%20License-Apache--2.0-green)](sdk/python/LICENSE)

</div>

---

## 简介

ModelCompass 面向需要同时接入多个大模型、并让多个 AI 应用共享模型参数的组织或团队。核心抽象为 **`ModelProfile`（模型配置）**：一份自包含、可独立修订的配置记录，包含上游模型 ID、调用协议、默认推理参数、连接信息（Base URL、API Key、请求头、超时与重试）以及能力元数据。

多个应用只需配置中心地址和 `profile_id`，即可获取完整的运行时配置并直接调用上游模型服务。当模型密钥轮换、默认参数调整或上游地址变更时，只需修改一处 ModelProfile，所有引用方按修订号（`revision`）感知变更。

- **源码仓库**：https://github.com/onwardever/ModelCompass
- **Python SDK（PyPI）**：https://pypi.org/project/modelcompass/
- **API 交互文档**：启动后访问 `/model-compass/docs`（Swagger UI）

## 核心特性

- **自包含配置模型**：模型、协议、连接凭证与默认参数聚合为单一实体，不拆分为分散的连接表和配置表，支持同一上游模型对应多套业务参数方案。
- **控制面与数据面分离**：中心只提供配置 CRUD 与 `runtime-config` 读取，推理请求由客户端应用直连上游，中心不引入额外的推理延迟或带宽瓶颈。
- **面向生产的 API 契约**：创建支持 `Idempotency-Key` 幂等重放；更新与删除支持 `If-Match` 乐观锁；运行时读取支持 `ETag` / `If-None-Match`（304 未修改）；列表接口不返回密钥。
- **模型健康测试与监控**：支持保存前的草稿健康测试，以及运行期周期探针（覆盖六类协议与 TCP/TLS 连通性），内置阈值状态机、MySQL 租约去重、指数退避、检查历史与 Prometheus 指标。
- **官方 Python SDK**：提供同步/异步管理客户端和带本地缓存、后台条件刷新、故障旧值兜底与离线模式的 `ModelConfigProvider`，并原生适配 OpenAI Python SDK。
- **Docker 一键部署与内网离线交付**：单容器包含前端管理台、API 与 Alembic 自动迁移，数据库使用 MySQL 8.0；支持构建 x86_64 与 ARM64 纯离线镜像安装包。

## 目录

- [快速开始](#quickstart)
- [Python SDK](#python-sdk)
- [核心概念与支持的协议](#concepts)
- [模型健康测试与监控](#health-monitoring)
- [API 概览](#api-overview)
- [部署与环境变量](#deployment)
- [本地开发与测试](#development)
- [项目结构](#project-layout)
- [兼容性说明](#compatibility)
- [项目文档](#documentation)
- [使用边界与安全说明](#security-boundary)
- [贡献与问题反馈](#contributing)
- [许可证](#license)

## 快速开始<a id="quickstart"></a>

### 环境要求

- 已安装 Docker Engine 与 Docker Compose v2（推荐方式，无需本地安装 Python 或 Node.js）。
- 宿主机默认开放端口：`8000`（Web 与 API 服务）和 `3306`（MySQL，可通过 `.env` 修改映射端口）。

### 启动服务

```bash
git clone https://github.com/onwardever/ModelCompass.git
cd ModelCompass

docker compose up --build -d
docker compose ps
```

容器启动时会自动执行 Alembic 数据库迁移，无需手动建表。启动完成后可通过以下入口访问：

| 入口 | 默认地址 |
| --- | --- |
| 管理台（Web UI） | http://127.0.0.1:8000/model-compass/model-profiles |
| Swagger API 文档 | http://127.0.0.1:8000/model-compass/docs |
| OpenAPI JSON | http://127.0.0.1:8000/model-compass/openapi.json |
| 服务健康检查 | http://127.0.0.1:8000/model-compass/healthz |
| Prometheus 指标 | http://127.0.0.1:8000/model-compass/metrics |

### 创建并读取第一份模型配置

以下命令演示创建一份对话配置并获取应用实际消费的 `runtime-config`（Linux / macOS / Git Bash 可直接运行）：

```bash
API="http://127.0.0.1:8000/model-compass/api/v1"

PROFILE_ID=$(curl -s -X POST "$API/model-profiles" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: quickstart-chat-001" \
  -d '{
    "name": "通用对话模型",
    "model": "deepseek-chat",
    "model_type": "llm",
    "protocol": "openai.chat_completions",
    "connection": {
      "provider": "deepseek",
      "base_url": "https://api.deepseek.com/v1",
      "api_key": "sk-your-api-key",
      "auth_type": "bearer",
      "headers": {},
      "timeout_seconds": 60,
      "max_retries": 2
    },
    "default_params": { "temperature": 0.2 },
    "enabled": true
  }' | python -c "import sys, json; print(json.load(sys.stdin)['id'])")

curl -s "$API/model-profiles/$PROFILE_ID/runtime-config"
```

`runtime-config` 返回该配置的完整上游连接与默认参数，客户端应用据此构造 OpenAI 兼容客户端或其他 HTTP 客户端直接请求上游。重复使用相同 `Idempotency-Key` 和相同请求体会返回原配置（幂等重放）；若修改请求体，请更换新的 `Idempotency-Key`。

## Python SDK<a id="python-sdk"></a>

官方 Python SDK 已发布至 PyPI（包名与导入名均为 `modelcompass`），支持 Python `>=3.10`，采用 Apache-2.0 许可证。SDK 不代理模型推理，只负责获取配置、管理配置与生成原生 OpenAI 客户端参数。

### 安装

```bash
pip install modelcompass

# 安装 OpenAI 客户端适配支持
pip install "modelcompass[openai]"
```

### 运行时消费（带缓存与故障兜底）

```python
from modelcompass import ModelConfigProvider

# base_url 可省略，默认读取环境变量 MODELCOMPASS_API_BASE_URL
with ModelConfigProvider(
    "http://127.0.0.1:8000/model-compass/api/v1",
    cache_ttl=60,
) as provider:
    config = provider.get("<profile_id>")

    client = config.openai_client()  # 返回原生 openai.OpenAI 实例
    response = client.chat.completions.create(
        messages=[{"role": "user", "content": "你好"}],
        **config.chat_kwargs(),
    )
```

`ModelConfigProvider` 在 TTL 内直接读取本地内存；过期后先返回旧值并在后台携带 `If-None-Match` 异步刷新（304 复用）；当网络失败或上游管理接口异常时，默认沿用内存中最后一次成功配置，避免配置中心短暂不可用影响业务推理。

### 配置管理与健康检查

```python
from modelcompass import ModelCompassClient

with ModelCompassClient("http://127.0.0.1:8000/model-compass/api/v1") as client:
    # 创建前对草稿配置做真实模型健康测试（不落库）
    probe = client.health.test_draft({
        "name": "待验证配置",
        "model": "deepseek-chat",
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "connection": {
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-your-api-key",
        },
    })
    print(probe.status, probe.latency_ms)

    profile = client.profiles.create({
        "name": "通用对话模型",
        "model": "deepseek-chat",
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "connection": {
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-your-api-key",
        },
        "default_params": {"temperature": 0.2},
    })
```

异步接口分别对应 `AsyncModelCompassClient` 与 `AsyncModelConfigProvider`。完整参数、缓存策略、异常类型与离线安装说明见：

- [SDK 用户手册](sdk/python/README.md)
- [Python SDK 设计与使用指南](docs/10-python-sdk.md)

## 核心概念与支持的协议<a id="concepts"></a>

### 核心概念

| 概念 | 说明 |
| --- | --- |
| `ModelProfile` | 模型配置方案实体（界面显示为“模型配置”），自包含模型、协议、默认参数和上游连接信息 |
| `profile_id` | Profile 的唯一标识（UUID），应用通过它在 `runtime-config` 接口读取配置 |
| `revision` | 配置修订号，创建时为 `1`，每次成功更新递增 `1`，用于乐观并发控制和 ETag 缓存校验 |
| `enabled` | 业务启停开关；停用的 Profile 不允许通过 `runtime-config` 分发，但仍可通过管理接口查看 |
| `health` | 上游模型健康状态摘要（`unknown` / `healthy` / `degraded` / `unhealthy`），与 `enabled` 相互独立 |
| `runtime-config` | 面向消费方的子资源，返回应用构造上游客户端所需的完整配置（不含管理态 `enabled`） |

API 路径前缀为 `/model-compass/api/v1`。其中 `v1` 是公开 API 契约主版本，与服务端版本号和 SDK 版本号独立演进。若需使用独立域名下更短的 `/api/v1` 路径，可通过反向代理做路径映射，详见 [技术架构文档](docs/03-architecture-and-tech-stack.md)。

### 支持的模型类型与协议

| 模型类型 | `model_type` | 支持的 `protocol` | `endpoint` |
| --- | --- | --- | --- |
| 大语言模型 | `llm` | `openai.chat_completions` / `openai.responses` | `/chat/completions` / `/responses` |
| 多模态大模型 | `multimodal_llm` | `openai.chat_completions` / `openai.responses` | `/chat/completions` / `/responses` |
| 向量模型 | `embedding` | `openai.embeddings` | `/embeddings` |
| 重排序模型 | `rerank` | `jina.rerank` | `/rerank` |
| 语音识别 | `asr` | `openai.audio_transcriptions` | `/audio/transcriptions` |
| 文字转语音 | `tts` | `openai.audio_speech` | `/audio/speech` |

完整上游请求地址为 `rstrip(connection.base_url, "/") + endpoint`。

## 模型健康测试与监控<a id="health-monitoring"></a>

- **保存前测试**：管理台表单内提供“仅测试连接”（TCP/TLS 握手）与“测试模型健康”（发送最小推理请求并校验响应结构）两个按钮，也可通过 `POST .../model-profiles/health-checks` 调用，测试过程不创建配置、不写入历史。
- **周期监控**：默认每 300 秒对启用的 Profile 执行一次模型探针。使用 MySQL 条件更新租约保证多实例/并发场景下单个 Profile 不会被重复检查，无需引入 Redis。
- **阈值状态机**：`408/429` 归为降级（`degraded`）；认证失败、模型不存在、参数错误或响应结构异常立即判为异常（`unhealthy`）；超时与 `5xx` 在达到失败阈值后才判为异常；从异常恢复需连续 2 次成功。
- **边界隔离**：上游探针失败不会自动修改 `enabled`、不会递增 `profile.revision`，也不会改变 `/model-compass/healthz` 的结果。配置修改后会标记 `revision_outdated` 并提前触发复测。
- **可观测性**：提供分页检查历史（默认保留 14 天）以及 `/model-compass/metrics` Prometheus 指标，支持通过 PromQL 配置告警规则。

默认参数、状态机转移表与告警规则示例详见 [模型健康测试与监控设计](docs/08-health-monitoring.md)。

## API 概览<a id="api-overview"></a>

所有业务接口前缀为 `/model-compass/api/v1/model-profiles`：

| 方法与路径 | 说明 |
| --- | --- |
| `GET` / `POST` `/` | 查询摘要列表（分页与筛选）/ 创建 ModelProfile |
| `GET` / `PATCH` / `DELETE` `/{profile_id}` | 读取完整详情 / 部分更新与启停用 / 删除 |
| `GET` `/{profile_id}/runtime-config` | 获取启用配置的运行时配置（支持 `If-None-Match` 返回 304） |
| `POST` `/health-checks` | 未保存草稿的健康或连通性测试 |
| `GET` `/health-summary` | 全局各健康状态的配置数量统计 |
| `GET` / `PATCH` `/{profile_id}/health-monitor` 与 `GET` `/{profile_id}/health` | 查询健康摘要、按独立 `health_revision` 更新监控策略 |
| `POST` / `GET` `/{profile_id}/health-checks` | 对已保存配置立即执行检查 / 分页查询检查历史 |

契约保障：

- 列表仅返回 `ModelProfileSummary` 摘要（含健康摘要），不返回 API Key、请求头或大型 JSON 字段。
- `POST` 创建返回 `Location`、`ETag` 与 `Idempotency-Replayed` 响应头；`PATCH`/`DELETE` 支持 `If-Match` 乐观锁（冲突返回 `412`）。
- 错误响应统一为 `{ "code", "message", "details" }` 结构；`PATCH` 仅允许 `description` 显式传 `null`。

机器可读契约与完整请求/响应示例见 [docs/openapi.yaml](docs/openapi.yaml) 和 [API 设计文档](docs/05-api-design.md)。

## 部署与环境变量<a id="deployment"></a>

### Docker Compose 常用操作

```bash
# 后台启动并构建
docker compose up --build -d

# 查看运行状态与日志
docker compose ps
docker compose logs -f app

# 停止并移除容器（不加 -v，保留 MySQL 数据卷）
docker compose down
```

升级已有部署时执行 `docker compose up --build -d` 即可，入口脚本会自动运行 `alembic upgrade head` 增量升级数据库结构并保留已有数据。

### 内网离线部署

内网隔离环境无需访问 PyPI、npm 或 Docker Hub。离线镜像压缩包体积较大，不直接提交到 Git 仓库，而是在有网构建机上运行打包脚本生成：

```bash
# 生成 x86_64 离线包：release/modelcompass-offline-<版本>-amd64.tar.gz
bash scripts/export-offline.sh --arch amd64

# 生成 ARM64 离线包：release/modelcompass-offline-<版本>-arm64.tar.gz
bash scripts/export-offline.sh --arch arm64
```

将生成的 `.tar.gz` 文件通过 U 盘或内网文件传输拷贝到离线服务器，解压后执行包内脚本即可离线导入应用镜像与 MySQL 镜像并启动（包内使用 `pull_policy: never` 的 `docker-compose.yml`，不会尝试联网拉取镜像）：

```bash
tar -xzf modelcompass-offline-<版本>-amd64.tar.gz
cd modelcompass-offline-<版本>-amd64
cp .env.example .env   # 首次启动前建议修改数据库密码
./load-and-start.sh
```

仓库内也提供纯镜像引用的 [compose.offline.yaml](compose.offline.yaml)。详细前置条件、手动导入命令、数据备份与升级说明见 [内网离线部署指南](docs/09-offline-deployment.md)。

### 环境变量

服务通过 `MODELCOMPASS_` 前缀读取环境变量（也可写入 `.env` 文件；Compose 部署时 `compose.yaml` 已将相关变量透传进容器）：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MODELCOMPASS_DATABASE_URL` | 无（必填） | SQLAlchemy 连接串，格式如 `mysql+pymysql://user:pass@host:3306/dbname`（Compose 已内置） |
| `MODELCOMPASS_HOST` | `127.0.0.1` | 应用监听地址（Docker 镜像与 Compose 中设为 `0.0.0.0`） |
| `MODELCOMPASS_PORT` | `8000` | 应用监听端口（同时作为宿主机映射端口） |
| `MODELCOMPASS_LOG_LEVEL` | `INFO` | 日志级别 |
| `MODELCOMPASS_CORS_ORIGINS` | `[]` | CORS 允许来源 JSON 数组；同源托管管理台时无需配置 |
| `MODELCOMPASS_HEALTH_MONITOR_ENABLED` | `true` | 是否启动后台周期健康监控调度器 |
| `MODELCOMPASS_HEALTH_MONITOR_CONCURRENCY` | `4` | 单实例同时执行的探针最大并发数 |
| `MODELCOMPASS_HEALTH_MONITOR_POLL_SECONDS` | `5` | 后台扫描到期检查任务的轮询间隔（秒） |

## 本地开发与测试<a id="development"></a>

### 本地开发环境

后端（需要 Python 3.12+、`uv` 与运行中的 MySQL 8.0）：

```bash
cp .env.example .env
docker compose up -d db

uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

前端（另开终端，需要 Node.js 与 npm）：

```bash
cd frontend
npm ci
npm run openapi:generate
npm run dev
```

Vite 开发服务器运行在 http://127.0.0.1:5173/model-compass/ ，API 请求会自动代理到 `127.0.0.1:8000`。

### 质量检查与测试

| 命令 | 覆盖范围 |
| --- | --- |
| `bash scripts/docker-test.sh` | 全流程 Docker 验证：后端 Ruff/mypy/pytest（独立 MySQL）、前端 lint/类型/单测、带假模型服务的 Playwright E2E |
| `bash scripts/check-backend.sh` | 本地后端锁文件检查、Ruff、mypy strict 与 pytest（默认通过 Testcontainers 启动真实 MySQL，覆盖率门禁 85%） |
| `bash scripts/check-frontend.sh` | 本地前端 ESLint、`tsc`、Prettier、Vitest 与生产构建 |
| `bash scripts/check-sdk.sh` | Python SDK 锁文件、Ruff、mypy strict 与单元测试（覆盖率门禁 85%，默认无需网络） |

补充说明：

- 后端单元与集成测试通过 `tests/conftest.py` 默认关闭了后台健康调度线程（`MODELCOMPASS_HEALTH_MONITOR_ENABLED=false`），避免后台探针干扰测试。
- 在开启全局代理的 Windows 机器上本地跑测试或脚本时，如访问 `127.0.0.1` 被系统代理拦截返回 502，可在命令前设置 `NO_PROXY=127.0.0.1,localhost`。
- 若希望用宿主机 Playwright 调试 E2E，`compose.yaml` 中的 `app-e2e` 服务映射了 `127.0.0.1:28081`，详见测试脚本说明。

## 项目结构<a id="project-layout"></a>

```text
app/                         # FastAPI 后端源码
├── api/                     # ModelProfile、健康监控与系统路由
├── core/                    # 配置、数据库、ETag 与错误处理
├── domain/                  # 模型类型与协议端点映射
├── health/                  # 健康探针、状态机、MySQL 租约、后台调度与指标
├── models/                  # SQLAlchemy ORM 模型
├── schemas/                 # Pydantic 请求与响应契约
└── services/                # 配置事务、revision 与幂等业务逻辑
alembic/                     # 数据库迁移版本脚本
frontend/                    # React + TypeScript + Vite + Ant Design 管理台与 Playwright E2E
sdk/python/                  # 官方 Python SDK（独立 pyproject.toml、测试与构建）
docs/                        # 产品、架构、API、健康监控、离线部署与 SDK 文档及 OpenAPI 契约
scripts/                     # 质量门禁、Docker 测试与离线镜像打包脚本
tests/                       # 服务端单元测试、MySQL 集成测试与迁移测试
.github/workflows/           # CI 工作流
```

## 兼容性说明<a id="compatibility"></a>

旧版 `/api/v1/model-cards` 前缀的 CRUD 与 `/config` 接口在迁移期内仍然可用，与现行 `/model-compass/api/v1/model-profiles` 共享同一份数据库数据。旧接口响应会带有 `Deprecation: true` 和指向规范路径的 `Link` 头（旧 `/config` 对应 `runtime-config`）。新接入应用请统一配置完整基础地址（如 `http://host:8000/model-compass/api/v1`），不要使用旧前缀。

## 项目文档<a id="documentation"></a>

| 文档 | 内容 |
| --- | --- |
| [01 竞品调研与产品定位](docs/01-competitive-research.md) | 开源产品配置抽象对比与 ModelCompass 定位 |
| [02 产品需求文档（PRD）](docs/02-product-requirements.md) | ModelProfile、路径规范、功能需求与验收标准 |
| [03 技术架构与选型](docs/03-architecture-and-tech-stack.md) | 模块边界、服务命名空间、核心流程与部署形态 |
| [04 数据模型与配置格式](docs/04-data-model.md) | `model_profiles` 及健康表结构、JSON 格式与迁移历史 |
| [05 API 设计](docs/05-api-design.md) | 接口契约、幂等与并发规则、错误码与消费示例 |
| [OpenAPI 3.1 契约](docs/openapi.yaml) | 机器可读接口定义（前端类型生成来源） |
| [06 实施路线图](docs/06-roadmap.md) | 后续规划与演进方向 |
| [07 开发计划与实施状态](docs/07-development-plan.md) | 已完成里程碑、工程规范与质量门禁 |
| [08 模型健康测试与监控](docs/08-health-monitoring.md) | 开源健康检查对比、探针协议、状态机、租约与告警 |
| [09 内网离线部署指南](docs/09-offline-deployment.md) | 多架构离线打包、镜像导入、升级与数据备份 |
| [10 Python SDK 设计与使用指南](docs/10-python-sdk.md) | SDK 调研设计、缓存与降级策略、PyPI 发布与离线安装 |

## 使用边界与安全说明<a id="security-boundary"></a>

当前版本定位为轻量、内网可信环境下的模型配置中心，设计边界如下：

- **不包含的能力**：用户注册登录与权限控制（RBAC）、操作审计、模型推理流量代理、协议转换、Token 用量统计与计费、实时配置推送以及客户端配置文件自动写入。
- **凭证存储**：上游 `api_key` 目前以明文存储在 MySQL 中，并随 `runtime-config` 返回给已授权能访问该接口的调用方。
- **网络暴露建议**：生产或团队共享使用时，请部署在可信内网，并建议置于带 TLS 与访问鉴权的反向代理之后，限制能够调用管理接口和 `runtime-config` 的来源。
- **探针成本与网络**：模型健康探针会向目标上游发送极少量真实模型调用（默认 `max_tokens=16` 等），产生极小量的上游 Token 消耗；离线内网中的 Profile 请配置内网可达的上游地址。

## 贡献与问题反馈<a id="contributing"></a>

欢迎提交 Issue 或 Pull Request：

1. 在 [GitHub Issues](https://github.com/onwardever/ModelCompass/issues) 中描述问题场景、复现步骤或功能建议。
2. Fork 仓库并基于 `main` 创建功能分支，保持代码风格与现有结构一致。
3. 提交前确保对应组件的质量门禁全部通过（后端、前端与 SDK 命令见 [本地开发与测试](#development)），并为新增功能补充测试。
4. 提交 Pull Request 时说明变更动机、实现要点和验证结果；修改了接口契约或数据迁移时请同步更新相关文档与 `docs/openapi.yaml`。

## 许可证<a id="license"></a>

本项目仓库中各组件的许可证如下：

- **Python SDK（`sdk/python/` 目录）**：采用 **Apache-2.0** 许可证发布，许可证全文见 [sdk/python/LICENSE](sdk/python/LICENSE)。
- **ModelCompass 服务端与 Web 管理台代码**：当前在根目录 `pyproject.toml` 中声明为专有许可（`Proprietary`），未经授权不得对外再分发。如需开源授权或商业使用授权，请先通过 GitHub Issues 与作者联系确认。
