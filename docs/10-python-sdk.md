# Python SDK 设计与使用指南

本文档说明 ModelCompass 官方 Python SDK（发行名 `modelcompass`，导入名 `modelcompass`，当前版本 `0.1.1`）的产品参考、架构决策、缓存与降级策略、接口映射和工程化规范。具体代码示例另见 [sdk/python/README.md](../sdk/python/README.md)。

## 1. 定位与主流设计参考

ModelCompass 除了通过 HTTP API 供其他语言/框架消费外，面向 Python 应用提供两类能力：

1. **配置管理控制面**：在 Python 代码中创建、查询、修改、删除 ModelProfile，测试模型健康并调整监控策略。
2. **运行时配置消费面**：业务 Python 应用按 `profile_id` 高频读取上游连接与默认参数，要求低延迟、自动同步更新、中心短暂不可用时不影响已缓存的业务流量。

### 参考的开源 SDK 设计

| 参考对象 | 关键机制 | 本 SDK 的采用情况 |
| --- | --- | --- |
| **OpenAI Python SDK** | `OpenAI` / `AsyncOpenAI` 成对客户端、资源命名空间（`.models`）、Pydantic 响应 + TypedDict 参数、自动分页迭代、结构化错误类、`If-Match`/`extra_headers`、重试遵循 `Retry-After` | 全面借鉴：`ModelCompassClient`/`AsyncModelCompassClient`，挂载 `.profiles` 与 `.health` 资源；异常类层级与重试策略对齐 OpenAI 风格 |
| **Langfuse Prompt 管理缓存** | 内存 TTL 缓存、TTL 到期先返回旧值并后台刷新（stale-while-revalidate）、启动预取 `prefetch`、显式 `fallback` 与关闭缓存开关 | 采用 TTL（默认 60s）+ 后台续期 + `prefetch` + `fallback`/`fallback_file` + `cache_ttl=0`，并叠加 ModelCompass 已有的 `ETag`/`If-None-Match` 304 条件请求 |
| **LaunchDarkly Server SDK** | `offline` 离线模式、单应用长生命周期客户端、`start`/`close` 生命周期、后台组件懒启动避免 fork 前预创建 | 采用 `offline=True` + 静态配置、上下文管理器关闭、线程池懒启动，并在文档注明 gunicorn 多进程预热时机 |
| **Portkey Python SDK** | 数据面推理与控制面配置分离、与 OpenAI SDK 保持兼容 | ModelCompass 不做推理转发；SDK 提供 `to_openai_kwargs()`、`openai_client()`、`chat_kwargs()` 等适配助手，将配置交给原生 `openai` SDK 直连上游 |

**明确不做的事**：不在 SDK 中封装 `chat.completions.create` 推理代理，不引入 SSE/WebSocket 长连接订阅（服务端无推送端点，ETag 304 轮询成本低且离线内网友好），默认不把含明文 `api_key` 的配置写入本地磁盘缓存。

## 2. 包与依赖边界

- **发行与导入**：PyPI 发行名 `modelcompass`，导入包 `modelcompass`（与服务端导入包 `app` 隔离，同环境共存互不覆盖）。SDK 以 **Apache-2.0** 开源许可证发布（许可证全文位于 `sdk/python/LICENSE`），包元数据作者署名为 `onwardever`，遵循 PEP 639（`license = "Apache-2.0"`，`License-Expression` 元数据）。
- **代码位置**：仓库内 `sdk/python/`，独立 `pyproject.toml` 与 `uv.lock`，采用 `src/` 布局；根服务端 `pyproject.toml` 只打包 `app*`，两者完全隔离构建和发布。
- **Python 支持范围**：`>=3.10`（服务端本身要求 `>=3.12`，SDK 刻意放宽下限以适配存量 Python 3.10/3.11 业务系统）。Ruff 以 `target-version = "py310"` 检查语法兼容，mypy 以 `python_version = "3.10"` 做严格类型检查。
- **运行依赖**：`httpx>=0.28,<1`、`pydantic>=2.7,<3`、`typing-extensions>=4.12,<5`。不引入 FastAPI、SQLAlchemy 或服务端任何代码。
- **可选 extras**：`openai`（`openai>=1.50`），仅在调用 `config.openai_client()` 等便捷构造方法时需要；不安装该 extra 也可使用 `config.to_openai_kwargs()` 自行构造客户端或处理非 OpenAI 协议端点。
- **类型提示分发**：包内含 PEP 561 `py.typed` 标记并打入 wheel，使用方开启 mypy/Pyright 后可直接获得完整类型推导。
- **版本策略**：SDK 独立 SemVer（当前 `0.1.1`），对应服务端公开契约 `/v1`；响应模型配置 `extra="ignore"`，服务端未来新增非破坏性字段时旧版 SDK 仍可正常解析。

## 3. 模块结构

```text
sdk/python/src/modelcompass/
├── __init__.py            # 公开导出所有客户端、Provider、模型、参数 TypedDict、异常
├── _version.py            # __version__（独立模块避免 __init__ 循环导入）
├── _client.py             # 同步/异步 httpx 传输层：URL 规范化、超时、重试、错误映射、ETag 条件请求
├── client.py              # ModelCompassClient / AsyncModelCompassClient
├── resources/
│   ├── profiles.py        # Profile CRUD、iter_all 自动分页、get_runtime_config（支持 304）
│   └── health.py          # 草稿探针、健康统计、健康摘要、监控策略更新、手动检查、历史分页
├── models.py              # Pydantic frozen 响应模型与 ModelConfig 适配方法（api_key 设 repr=False）
├── params.py              # TypedDict 请求参数（Create/Patch/MonitorPatch/Connection）
├── exceptions.py          # 异常层级及 HTTP 状态码 + 业务 code 映射
├── provider.py            # ModelConfigProvider / AsyncModelConfigProvider 缓存与降级
└── integrations/openai.py # 函数式 OpenAI 参数与客户端助手
```

## 4. 服务端接口映射

SDK 默认 `base_url` 为 `http://127.0.0.1:8000/model-compass/api/v1`（可由参数或 `MODELCOMPASS_API_BASE_URL` 环境变量指定）。SDK 自动规范化末尾斜杠，并在拼接相对路径时不使用以 `/` 开头的路径字符串，保证命名空间前缀 `/model-compass/api/v1` 不被 httpx URL 合并规则吞掉。

| SDK 方法 | HTTP 接口 | 说明 |
| --- | --- | --- |
| `profiles.list` / `iter_all` | `GET /model-profiles` | 摘要列表，返回 `health` 简要状态，不含密钥 |
| `profiles.create` | `POST /model-profiles` | 默认自动生成 UUID4 `Idempotency-Key`（可显式传入） |
| `profiles.get` | `GET /model-profiles/{id}` | 管理详情含 `enabled` |
| `profiles.update` | `PATCH /model-profiles/{id}` | `expected_revision` 映射为 `If-Match: "<n>"` |
| `profiles.delete` | `DELETE /model-profiles/{id}` | 支持 `expected_revision` |
| `profiles.get_runtime_config` | `GET /model-profiles/{id}/runtime-config` | 支持 `if_none_match`；`200` 返回配置与 ETag，`304` 返回 `not_modified=True` |
| `health.test_draft` | `POST /model-profiles/health-checks` | 草稿探针，不落库；HTTP 超时自动放大至 `max(15, timeout_seconds+5)` |
| `health.overview` | `GET /model-profiles/health-summary` | 全局健康状态计数 |
| `health.get` | `GET /model-profiles/{id}/health` | 返回 `HealthSummary`（含 `health_revision`） |
| `health.update_monitor` | `PATCH /model-profiles/{id}/health-monitor` | `expected_health_revision` 映射为 `If-Match` |
| `health.check` | `POST /model-profiles/{id}/health-checks` | 手动检查并写历史；HTTP 超时默认 35s |
| `health.list_checks` | `GET /model-profiles/{id}/health-checks` | 分页与状态过滤 |
| `client.get_server_health()` | `GET .../healthz` | 由 `base_url` 去掉尾部 `/api/v1` 推导命名空间根路径 |

鉴权预留：构造函数 `token`（或环境变量 `MODELCOMPASS_TOKEN`）设置发往 ModelCompass 服务端的 `Authorization: Bearer ...` 请求头。刻意命名为 `token` 而非 `api_key`，以区别于上游模型连接中的 `connection.api_key`。

## 5. 运行时缓存与降级设计

### 5.1 状态与流程

`ModelConfigProvider`（及异步版）内部维护 `_CacheEntry`：`config`、`etag`、`expires_at`（monotonic 时钟）、`last_success_ts`（墙上时间）、`is_stale`、`last_error`、`refreshing` 标记。

```text
provider.get(pid)
   │
   ├─ offline=True ──► 返回预置 fallbacks / 本次 fallback（不发网络请求）
   │
   ├─ cache_ttl == 0 或 force_refresh 或 无缓存 ──► 同步拉取 runtime-config
   │       ├─ 200 ──► 写入缓存并返回深拷贝
   │       ├─ 404 ──► 按 disabled 策略处理（见下表）
   │       └─ 瞬时错误 ──► 有旧缓存且 stale_if_error ─► 返回旧缓存；否则 fallback；否则抛出
   │
   ├─ 缓存新鲜（未过 TTL）──► 直接返回深拷贝（零网络）
   │
   └─ 缓存已过期 ──► 先在锁内快照当前 config ──► 提交后台刷新任务 ──► 立即返回快照深拷贝
```

### 5.2 关键机制说明

1. **Singleflight（请求合并）**：过期触发后台刷新前在锁内检查并设置 `refreshing=True`，同一 Profile 同一时间最多一个后台刷新请求在途；其余并发 `get` 直接返回各自锁内快照。快照在提交后台任务之前拷贝，消除了“后台线程刷新过快导致本次读取读到新值”的竞态（已通过单元测试复现与回归验证）。
2. **条件请求（304）**：后台刷新携带 `If-None-Match: "<当前revision>"`。收到 `304` 时只延长 TTL 并更新成功时间戳，不清空缓存也不触发 `on_update`。
3. **回调**：`on_update(profile_id, new_config)` 仅在服务端返回了新 `revision` 时触发（例如重建应用自己缓存的长连接 OpenAI 客户端）；`on_error(profile_id, exc)` 在拉取失败时触发。回调内部异常会被捕获记录到 logger（`modelcompass.provider`），不会打断刷新循环。
4. **瞬时失败的重试间隔**：后台刷新遇到连接/超时/429/5xx 时保留旧配置并标记 `is_stale=True`，同时将 `expires_at` 设为 `min(max(cache_ttl, 5), 10)` 秒之后，使网络恢复后能较快刷新回新配置（而不是等满原始 TTL）。
5. **禁用与删除（404）语义**：`runtime-config` 返回 `404` 属于业务状态变更而非网络抖动。默认 `serve_stale_on_disabled=False`：抛出专门的 `ProfileUnavailableError`（`NotFoundError` 子类）并驱逐本地缓存；显式开启 `serve_stale_on_disabled=True` 或提供 fallback 时可继续返回旧值/兜底值。
6. **Fallback 配置**：支持三种来源——`get(..., fallback={...})` 单次传入、`fallbacks={pid: {...}}` 字典、`fallback_file` JSON 文件。为便于编写，fallback 中省略的 `id`（默认取请求的 `profile_id`）、`name`、`endpoint`（按 `protocol` 推导）、`revision`（默认 `0`）和时间字段会自动补齐后再经 Pydantic 校验。预配置的 fallback 在构造 Provider 时即校验，格式错误立即报错。
7. **生命周期与 fork 安全**：同步 Provider 的 `ThreadPoolExecutor`（最多 4 个工作线程）在首次需要时才创建；`close()` 会关闭线程池并关闭自有的 `httpx.Client`。若用户传入自定义 `http_client`，SDK 不会关闭该客户端。异步 Provider 的后台刷新通过 `asyncio.create_task` 创建并跟踪在任务集合中，`close()` 会取消这些任务、等待其退出并关闭客户端。
8. **数据隔离与安全**：所有响应模型 `frozen=True`；Provider 每次返回 `model_copy(deep=True)`，调用方修改 `default_params` 字典不会影响缓存内对象。`ProfileConnection.api_key` 配置 `Field(repr=False)`，对象字符串表示不包含明文密钥。

## 6. 与 OpenAI Python SDK 的适配

- `config.to_openai_kwargs(**overrides)`：生成 `base_url`、`api_key`、`timeout`（取 `connection.timeout_seconds`）、`max_retries`（取 `connection.max_retries`）和 `default_headers`（过滤掉自定义头中的 `Authorization`，避免与 OpenAI 自带认证头冲突或重复）。当 `auth_type="none"` 且密钥为空时填入占位值 `"none"` 以满足 OpenAI 构造器非空校验。**不包含** `default_params`（如 `temperature` 不能传给 `OpenAI(...)` 构造器）。
- `config.openai_client(**overrides)` / `config.async_openai_client(**overrides)`：延迟导入 `openai` 包并构造原生 `OpenAI` / `AsyncOpenAI` 实例（构造函数本身为同步方法，异步客户端调用其 API 时才 `await`）。未安装 `openai` 时抛出带安装指引的 `ImportError`。
- `config.chat_kwargs(**overrides)` / `embed_kwargs(**overrides)`：合并 `default_params` 与本次覆盖参数，并强制将 `model` 固定为 `config.model`，防止 `default_params` 中误存的 `model` 覆盖 Profile 指定的模型。
- `config.upstream_url` 与 `config.auth_headers`：供 Rerank、ASR、TTS 等非标准 OpenAI 接口用 `httpx` 直接发起请求。

## 7. 异常映射与重试规则

### 7.1 异常层级

- `ModelCompassError`
  - `ModelCompassConnectionError`（含 `request_id`）
    - `ModelCompassTimeoutError`（超时单独类型，方便业务单独统计）
  - `ModelCompassAPIError`（含 `status_code`、`code`、`message`、`details`、`body`、`headers`、`request_id`）
    - `BadRequestError`（400）
    - `NotFoundError`（404）→ `ProfileUnavailableError`（Provider 读取 runtime-config 遇 404）
    - `ConflictError`（409）→ `IdempotencyConflictError`、`HealthCheckInProgressError`
    - `RateLimitError`（429）
    - `PreconditionFailedError`（412，提供 `.current_revision` 与 `.current_health_revision` 属性）→ `RevisionConflictError`、`HealthRevisionConflictError`
    - `ValidationError`（422，提供 `.errors` 字段错误列表）
    - 其他状态码直接映射为 `ModelCompassAPIError`

当响应体非 JSON 或响应 JSON 结构与 SDK 模型不匹配时抛出 `ModelCompassAPIError(code="INVALID_RESPONSE")`。

### 7.2 重试决策表

`max_retries` 表示初次尝试之外的额外重试次数（默认 `2`，即最多发送 3 次）。退避公式为基础值 `min(5s, 0.5 * 2^attempt)` 乘以随机抖动；优先解析 `Retry-After-Ms` 和 `Retry-After`（上限 30s）。

| 请求 | 可重试条件 | 触发状态/异常 |
| --- | --- | --- |
| 所有 GET 请求（含 Provider 读取） | 默认允许 | 连接/传输错误、超时、408、429、500/502/503/504 |
| 草稿测试 `POST .../health-checks` | 显式 `retryable=True`（服务端不落库无副作用） | 同上 |
| 创建 `POST /model-profiles` | 自动携带 `Idempotency-Key`（即使重试也复用同一个键，服务端重放返回原记录） | 同上 |
| PATCH / DELETE / 手动健康检查 POST | 默认不重试（非幂等或可能已在途） | 直接抛出对应异常 |

每个逻辑请求生成一个 `X-Client-Request-Id`（UUID），重试期间保持不变并暴露在异常的 `request_id` 属性上，便于跨请求关联。

## 8. 网络代理说明（Windows 内网实测）

`httpx` 默认 `trust_env=True` 会读取环境变量代理与操作系统代理（在 Windows 上包括注册表里的系统代理）。实测当 Windows 系统代理软件（如本机 `127.0.0.1:7890`）未正确放行回环地址时，Python 客户端发往 `http://127.0.0.1:8000/...` 的请求会被转发给代理并返回空体 502（服务端日志无此请求记录），而 `curl` 正常。

处理建议：

- 设置 `NO_PROXY=127.0.0.1,localhost` 或内网目标网段；或
- 注入 `http_client=httpx.Client(trust_env=False)`（Provider 与 Client 均支持注入自定义 `http_client`）。

## 9. 构建、测试与发布材料

### 9.1 本地质量门禁

```bash
bash scripts/check-sdk.sh
```

脚本依次执行：`uv lock --check`、ruff format/check（`src` 和 `tests`）、mypy strict（分别检查 `src` 与 `tests`）、pytest（带分支覆盖率门禁 `--cov-fail-under=85`）。

### 9.2 测试构成与实测结果

- **单元测试**（29 项）：使用 `respx` 与 `httpx.MockTransport` 拦截 HTTP 流量，不访问外部网络，覆盖全部资源接口、错误映射分支、重试与超时计算、模型脱敏与冻结、OpenAI 适配、同步与异步 Provider 的 TTL 命中/过期刷新/singleflight/304/5xx 旧值兜底/冷启动 fallback/fallback_file/404 停用/offline 模式/生命周期与任务取消。实测分支覆盖率 **91.59%**（门禁 85%）。
- **真实服务端集成测试**（1 项，`tests/integration/test_sdk_live.py`）：设置 `MODELCOMPASS_LIVE_TEST=1` 后连接正在运行的 ModelCompass 与真实 MySQL，使用独立 UUID 命名的临时 Profile 验证完整 CRUD、幂等重放、ETag/304、`If-Match` 412、草稿与已保存配置的 connectivity 探针、监控策略更新（不修改 Profile `revision` 与模型摘要状态）、历史记录，以及同步/异步 Provider 消费，结束后在 `finally` 中清理临时配置并断言已删除。已在本地运行中的 Docker 实例实测通过。

### 9.3 构建 wheel 与离线分发

```bash
cd sdk/python
uv run python -m build
# 产物：
#   dist/modelcompass-0.1.1-py3-none-any.whl
#   dist/modelcompass-0.1.1.tar.gz
```

已验证 wheel 内包含 `modelcompass/py.typed` 且不混入服务端 `app` 或测试代码；并已在独立新建的干净虚拟环境（仅安装 wheel 及其运行依赖）中导入 SDK 并调用运行中的 ModelCompass 服务成功。

### 9.4 发布历史与验证记录（v0.1.0 / v0.1.1）

SDK `modelcompass 0.1.0` 已于 **2026-12-23** 按照 PyPI 规范**直接发布至正式 PyPI**（经确认跳过 TestPyPI）：

- 项目主页：https://pypi.org/project/modelcompass/
- 版本页面：https://pypi.org/project/modelcompass/0.1.0/
- 许可证与署名：Apache-2.0（PEP 639 `License-Expression`），作者 `onwardever`。
- 已验证：
  - 上传前 `twine check --strict` 对 wheel 和 sdist 均通过。
  - PyPI JSON API（`https://pypi.org/pypi/modelcompass/json`）返回 `version == "0.1.0"`、`author == "onwardever"`、`license_expression == "Apache-2.0"`、`requires_python == ">=3.10"`，包含 `bdist_wheel` 与 `sdist` 两个分发文件。
  - 在全新干净虚拟环境中执行 `pip install "modelcompass[openai]==0.1.1"`（指定 PyPI 官方索引）安装成功，安装包包含 `py.typed`，可正常连接本地 ModelCompass 服务并调用 OpenAI 适配方法。

### 9.4.1 `0.1.1`：接入 GitHub 仓库与元数据补齐

源码推送至官方仓库 **https://github.com/onwardever/ModelCompass** 后，SDK `0.1.1` 同步补充了 `pyproject.toml` 的 `[project.urls]`（`Homepage`、`Repository`、`Documentation`、`Issues` 均指向该 GitHub 仓库）以及 README 中的仓库/文档链接。按 PyPI 不可覆盖同名版本文件的规则，使用补丁版本号 `0.1.1` 重新构建上传至正式 PyPI（https://pypi.org/project/modelcompass/0.1.1/ ），许可证（Apache-2.0）与 API 契约不变。

同时仓库 `.github/workflows/ci.yml` 新增了独立的 `sdk-test` 任务，在每次 push 与 PR 时自动运行 Python SDK 的锁文件、Ruff、mypy 与 pytest 门禁。

### 9.5 后续版本发布到 PyPI 的规范流程

SDK 使用 PEP 517/518 标准构建后端 `setuptools.build_meta`（`requires = ["setuptools>=77"]`），构建产物符合 PEP 639 许可证元数据与 PEP 561 类型包规范。

1. **发布前检查**：确保 `dist/` 只含本次构建的全新 wheel 与 sdist，运行 `twine check --strict dist/*` 校验 README 渲染和元数据（必须为 PASSED）。
2. **上传凭据**：PyPI 与 TestPyPI 均禁用账号密码上传，必须使用 API Token（`username = __token__`，`password = pypi-...`）。首次上传尚未创建的 `modelcompass` 项目需要 Account-wide（全局范围）Token；项目创建成功后可在 PyPI 后台为后续版本生成限定项目的 Scoped Token，并吊销全局 Token。
3. **本机 `.pypirc` 配置示例**（位于用户主目录 `~/.pypirc`，不放在仓库目录内）：

   ```ini
   [distutils]
   index-servers =
       pypi
       testpypi

   [pypi]
   username = __token__
   password = pypi-<正式PyPI的Token>

   [testpypi]
   repository = https://test.pypi.org/legacy/
   username = __token__
   password = pypi-<TestPyPI的Token>
   ```

4. **先 TestPyPI 验证再正式 PyPI**：

   ```bash
   cd sdk/python
   # 清理并重新构建
   rm -rf dist build src/modelcompass.egg-info
   uv run python -m build
   uv run --with twine twine check --strict dist/*

   # 上传 TestPyPI 并做干净虚拟环境安装验证（依赖从正式 PyPI 获取）
   uv run --with twine twine upload --non-interactive --repository testpypi dist/*
   pip install --index-url https://test.pypi.org/simple/ \
     --extra-index-url https://pypi.org/simple/ "modelcompass==0.1.1"

   # 验证无误后上传正式 PyPI
   uv run --with twine twine upload --non-interactive --repository pypi dist/*

   # 正式 PyPI 安装验证
   pip install "modelcompass[openai]==0.1.1"
   ```

注意：PyPI 上已发布的同一版本同一文件名**不可重新上传**（即使删除 release 也不能重用文件名）；如需修复请递增版本号（如 `0.1.1`）。

如需生成内网离线 pip wheelhouse：

```bash
mkdir -p wheelhouse
pip wheel --wheel-dir wheelhouse ./sdk/python "openai>=1.50"
# 内网目标机执行：
pip install --no-index --find-links wheelhouse "modelcompass[openai]"
```
