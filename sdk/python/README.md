# ModelCompass Python SDK（`modelcompass`）

[![PyPI version](https://img.shields.io/pypi/v/modelcompass.svg)](https://pypi.org/project/modelcompass/)
[![Python versions](https://img.shields.io/pypi/pyversions/modelcompass.svg)](https://pypi.org/project/modelcompass/)

面向 Python 应用的 ModelCompass 客户端与运行时配置加载器。

- PyPI 包主页：https://pypi.org/project/modelcompass/
- 源码仓库（本目录 `sdk/python/`）：https://github.com/onwardever/ModelCompass/tree/main/sdk/python
- 完整设计与使用文档：https://github.com/onwardever/ModelCompass/blob/main/docs/10-python-sdk.md

- **配置管理方**：`ModelCompassClient` / `AsyncModelCompassClient` 覆盖 ModelProfile 全部 CRUD、`runtime-config` 以及模型健康测试与监控接口。
- **运行时消费方**：`ModelConfigProvider` / `AsyncModelConfigProvider` 提供毫秒级内存缓存、ETag 条件刷新、后台异步续期、故障旧值兜底（stale-if-error）、启动预取、fallback 与离线模式，并提供与原生 `openai` Python SDK 的适配方法。

SDK 不代理模型推理请求：拿到配置后由应用使用原生 OpenAI 客户端或 HTTP 库直连上游模型服务。

## 安装

要求 Python `>=3.10`。许可证为 Apache-2.0，作者为 `onwardever`。

```bash
# 基础 SDK（仅依赖 httpx、pydantic、typing-extensions）
pip install modelcompass

# 附带 OpenAI 客户端适配支持
pip install "modelcompass[openai]"

# 从 TestPyPI 安装测试版本（需同时指定正式 PyPI 作为依赖源）
pip install --index-url https://test.pypi.org/simple/ \
  --extra-index-url https://pypi.org/simple/ "modelcompass[openai]"
```

当前仓库内直接安装或构建 wheel：

```bash
cd sdk/python
pip install .
# 或先构建 wheel（产物在 dist/）：
python -m build
pip install dist/modelcompass-0.1.1-py3-none-any.whl
```

### 内网离线安装 wheel

在有网机器构建 wheelhouse（包含 SDK 及其依赖 wheel）：

```bash
pip wheel --wheel-dir ./wheelhouse "modelcompass[openai]"
# 未发布到公共 PyPI 时直接从本地源码目录构建依赖 wheel：
pip wheel --wheel-dir ./wheelhouse ./sdk/python "openai>=1.50"
```

将整个 `wheelhouse` 目录拷入内网目标机后离线安装：

```bash
pip install --no-index --find-links ./wheelhouse modelcompass
```

## 快速开始：配置管理

```python
from modelcompass import ModelCompassClient

payload = {
    "name": "通用 DeepSeek 对话",
    "model": "deepseek-chat",
    "model_type": "llm",
    "protocol": "openai.chat_completions",
    "connection": {
        "provider": "deepseek",
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "sk-your-upstream-key",
        "auth_type": "bearer",
    },
    "default_params": {"temperature": 0.2},
    "enabled": True,
}

with ModelCompassClient("http://127.0.0.1:8000/model-compass/api/v1") as client:
    # 创建前测试模型健康（不落库）
    probe = client.health.test_draft(payload, mode="model", timeout_seconds=10)
    print(probe.status, probe.latency_ms, probe.message)

    # 创建自动携带 Idempotency-Key（也可显式传入 idempotency_key=...）
    profile = client.profiles.create(payload)
    print(profile.id, profile.revision)

    # 乐观锁更新：expected_revision 自动映射为 If-Match: "1"
    updated = client.profiles.update(
        profile.id,
        {"default_params": {"temperature": 0.5}},
        expected_revision=profile.revision,
    )
    print("new revision:", updated.revision)

    # 分页列表与自动翻页遍历（列表只返回摘要，不含密钥）
    for summary in client.profiles.iter_all(enabled=True, page_size=50):
        print(summary.id, summary.model, summary.health.status)

    # 监控策略与健康历史
    summary_h = client.health.get(profile.id)
    client.health.update_monitor(
        profile.id,
        {"interval_seconds": 120},
        expected_health_revision=summary_h.health_revision,
    )
    history = client.health.list_checks(profile.id, page=1, page_size=20)
    client.profiles.delete(profile.id, expected_revision=updated.revision)
```

异步用法完全对应（`AsyncModelCompassClient` 的方法均为 `await` 调用，支持 `async with`）：

```python
import asyncio
from modelcompass import AsyncModelCompassClient

async def main() -> None:
    async with AsyncModelCompassClient("http://127.0.0.1:8000/model-compass/api/v1") as client:
        health = await client.get_server_health()
        assert health.status == "ok"
        page = await client.profiles.list(enabled=True, page_size=20)
        for item in page.items:
            cfg = await client.profiles.get(item.id)
            print(cfg.id, cfg.connection.base_url)

asyncio.run(main())
```

## 运行时消费：`ModelConfigProvider`

面向业务热路径：默认 60 秒内直接命中本地内存，过期后**先返回旧值、后台异步刷新**（条件请求 `If-None-Match` 收到 `304` 只刷新 TTL）。

```python
from modelcompass import ModelConfigProvider

with ModelConfigProvider(
    base_url="http://127.0.0.1:8000/model-compass/api/v1",  # 或环境变量 MODELCOMPASS_API_BASE_URL
    cache_ttl=60,          # 秒；0 表示每次实时拉取
    timeout=5.0,           # 单次读取超时（快速失败以走缓存兜底）
    stale_if_error=True,   # 网络/5xx 故障时继续使用内存中最后一次成功配置
) as provider:
    # 应用启动时预热缓存（可选但推荐）
    provider.prefetch(["8b59de50-aa6d-4f83-972d-f7b4f84c7988"])

    config = provider.get("8b59de50-aa6d-4f83-972d-f7b4f84c7988")

    # 1) 构造原生 OpenAI 客户端（已正确分离 default_params，不会传给构造器）
    client = config.openai_client()  # 需要 modelcompass[openai]
    resp = client.chat.completions.create(
        messages=[{"role": "user", "content": "你好"}],
        **config.chat_kwargs(),      # 合并 default_params 并固定 model 为 Profile.model
    )

    # 2) 或者自己构造客户端（不依赖 modelcompass[openai]）
    from openai import OpenAI
    manual = OpenAI(**config.to_openai_kwargs())
```

异步业务应用使用 `AsyncModelConfigProvider`（在 `asyncio` 事件循环内运行，适合 FastAPI lifespan）：

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from modelcompass import AsyncModelConfigProvider

provider = AsyncModelConfigProvider("http://127.0.0.1:8000/model-compass/api/v1", cache_ttl=60)

@asynccontextmanager
async def lifespan(app: FastAPI):
    await provider.prefetch(["<profile_id>"])
    yield
    await provider.close()

app = FastAPI(lifespan=lifespan)

@app.get("/ask")
async def ask():
    cfg = await provider.get("<profile_id>")
    client = cfg.async_openai_client()  # 同步构造函数，返回 AsyncOpenAI 实例（无需 await）
    result = await client.chat.completions.create(
        messages=[{"role": "user", "content": "ping"}],
        **cfg.chat_kwargs(),
    )
    return {"text": result.choices[0].message.content}
```

### 缓存与降级行为说明

| 场景 | 默认行为 |
| --- | --- |
| 缓存新鲜（未过 `cache_ttl`） | 纯内存读取，零网络请求 |
| 缓存过期但有缓存记录 | 立即返回当前快照副本，后台任务用 `If-None-Match` 刷新；同一 Profile 并发刷新合并（singleflight） |
| 刷新返回 `304 Not Modified` | 保留原配置对象并延长 TTL，不触发 `on_update` |
| 刷新返回 `200` 且 `revision` 变化 | 替换缓存并触发 `on_update(profile_id, new_config)` 回调（可用于重建业务侧长连接 client） |
| 刷新遇到连接失败 / 超时 / `429` / `5xx` | 保留旧缓存继续使用（`stale_if_error=True`），标记 `is_stale=True` 并缩短下次重试间隔，触发 `on_error` |
| 冷启动（内存无缓存）且服务端不可达 | 若传了 `fallback` / `fallbacks` / `fallback_file` 则返回兜底配置，否则抛出对应异常 |
| `runtime-config` 返回 `404`（配置停用或删除） | 默认抛 `ProfileUnavailableError`（不沿用旧缓存）；设 `serve_stale_on_disabled=True` 可改为沿用旧缓存；有 fallback 时优先按 fallback 处理 |

- **读取缓存元信息**：`provider.get_cache_info(profile_id)`（异步版为 `await provider.get_cache_info(...)`）返回 `ProviderCacheInfo(is_stale, last_success_at, last_error, config)`。
- **手动控制**：`provider.refresh(profile_id)` 立即同步拉最新配置；`provider.invalidate(profile_id)` 或 `provider.invalidate()` 清除缓存；`provider.get(profile_id, force_refresh=True)` 强制同步拉取。
- **关闭缓存**：`cache_ttl=0`。
- **离线模式（单元测试/完全离线）**：`ModelConfigProvider(offline=True, fallbacks={"p1": {...}})` 完全不访问网络，仅返回 `fallbacks` 或 `get(..., fallback=...)` 提供的配置。
- **JSON 兜底文件**：`fallback_file="fallbacks.json"` 接收格式 `{"<profile_id>": {"model": ..., "model_type": ..., "protocol": ..., "connection": {"base_url": ..., "api_key": ...}}, ...}` 的 JSON 文件；`id`、`endpoint`、`name`、时间字段等有默认值自动补齐。

### 非对话协议（Embedding / Rerank / ASR / TTS）

`ModelConfig` 提供通用属性，方便直连对应端点：

- `config.upstream_url`：`rstrip(base_url, "/") + endpoint` 完整上游地址。
- `config.auth_headers`：包含 `Authorization`（Bearer 鉴权时）与自定义请求头的字典。
- `config.embed_kwargs(**overrides)`：合并 `default_params` 并固定 `model` 的向量调用参数。

例如 Jina Rerank 直接用 `httpx.post(config.upstream_url, json={...}, headers=config.auth_headers)` 调用。

### 安全细节

- `api_key` 在模型 `repr()` 中隐藏（`repr(config)` 与 `repr(config.connection)` 均不包含明文密钥），`model_dump()` 仍返回真实值供业务使用。
- 响应模型为 `frozen=True` 不可变对象，且 `provider.get()` 每次返回深拷贝，业务修改 `default_params` 字典不会污染共享缓存。
- 默认只在内存缓存配置，**不写入磁盘**，避免明文 API Key 落盘。

## 管理接口方法清单

`client.profiles`：

- `list(page=1, page_size=20, keyword=None, enabled=None, model_type=None, protocol=None)` → `ModelProfileList`
- `iter_all(page_size=50, **filters)` → 同步生成器（异步版 `async for`）自动翻页
- `create(payload, *, idempotency_key=None)` → `ModelProfile`（默认自动生成 UUID4 幂等键）
- `get(profile_id)` → `ModelProfile`
- `update(profile_id, payload, *, expected_revision=None)` → `ModelProfile`（自动设置 `If-Match`）
- `delete(profile_id, *, expected_revision=None)` → `None`
- `get_runtime_config(profile_id, *, if_none_match=None)` → `RuntimeConfigResult(config, not_modified, etag, revision)`

`client.health`：

- `test_draft(config, *, mode="model", timeout_seconds=None)` → `HealthProbeResult`
- `overview()` → `HealthOverview`
- `get(profile_id)` → `HealthSummary`（含 `health_revision`）
- `update_monitor(profile_id, patch, *, expected_health_revision=None)` → `HealthSummary`
- `check(profile_id, *, mode="model")` → `HealthCheckRead`
- `list_checks(profile_id, *, page=1, page_size=20, status=None)` → `HealthCheckList`

`client.get_server_health()` 请求 `/model-compass/healthz`，只反映 ModelCompass 服务与数据库自身健康。

## 错误处理、超时与重试

所有异常继承 `ModelCompassError`：

```python
from modelcompass import (
    ModelCompassConnectionError,   # 含子类 ModelCompassTimeoutError
    ModelCompassAPIError,          # status_code / code / message / details / headers / request_id
    RevisionConflictError,         # 412 REVISION_CONFLICT，含 .current_revision
    HealthRevisionConflictError,   # 412 HEALTH_REVISION_CONFLICT，含 .current_health_revision
    IdempotencyConflictError,      # 409 IDEMPOTENCY_CONFLICT
    HealthCheckInProgressError,    # 409 HEALTH_CHECK_IN_PROGRESS
    ProfileUnavailableError,       # runtime-config 404 时由 provider 抛出
    NotFoundError,                 # 404
    BadRequestError,               # 400 INVALID_ETAG 等
    ValidationError,               # 422 VALIDATION_ERROR，含 .errors 列表
)
```

超时规则：

- 客户端默认请求超时 `10s`（provider 默认 `5s`）。
- `health.test_draft` 的 HTTP 超时自动设为 `max(15s, timeout_seconds + 5s)`；`health.check` 默认 HTTP 超时 `35s`（覆盖服务端最长 30s 的探针超时），避免上游探针还在执行 SDK 提前超时。

默认重试（`max_retries=2`，指数退避加抖动，遵循 `Retry-After` / `Retry-After-Ms`，等待上限 30 秒）：

- GET 请求、无副作用的草稿测试 POST，以及**带有 `Idempotency-Key` 的 create POST** 对连接失败、超时、`408`、`429`、`5xx` 自动重试。
- PATCH、DELETE 和手动健康检查 POST 默认不重试，避免非幂等操作歧义。

## 环境变量与内网代理注意事项

- `MODELCOMPASS_API_BASE_URL`：默认业务 API 根地址，例如 `http://host:8000/model-compass/api/v1`。
- `MODELCOMPASS_TOKEN`：默认预留鉴权 Token（映射为发往 ModelCompass 服务的 `Authorization` 请求头；当前服务端未启用鉴权可忽略）。

**Windows 系统代理提示**：`httpx` 默认 `trust_env=True` 会读取系统代理设置（包括 Windows 注册表中的系统代理）。在开启了全局代理软件的内网/办公机上，发往 `127.0.0.1` 或内网 IP 的请求可能被代理拦截返回 502。解决办法任选其一：

1. 设置环境变量 `NO_PROXY=127.0.0.1,localhost,<内网网段>`（或在启动命令前临时设置 `NO_PROXY=...`）；
2. 传入不读取系统代理的自定义 HTTP 客户端：`ModelCompassClient(url, http_client=httpx.Client(trust_env=False))`（自定义 `http_client` 的关闭由调用方负责）。

## 多进程（gunicorn/uWSGI）注意事项

后台刷新线程池在第一次调用 `get`/`prefetch` 时才懒启动，不会在 `__init__` 启动。推荐在 worker 启动完成后（如 FastAPI lifespan 或 gunicorn `post_fork` 钩子中）创建并 `prefetch` 预热，避免主进程 preload 后 fork 带来的状态不一致。异步版 `AsyncModelConfigProvider` 应在应用的事件循环内创建、使用并在 lifespan 关闭时 `await provider.close()`。

## 许可证

Licensed under the Apache License, Version 2.0. 完整条款见包内 `LICENSE` 文件。

## 开发与测试

在仓库根目录或 `sdk/python/` 下执行：

```bash
# 一键质量门禁（锁文件检查、ruff、mypy strict、单元测试与覆盖率 >=85%）
bash scripts/check-sdk.sh

# 针对本地运行中的 ModelCompass 服务跑真实端到端集成测试（自动清理临时 Profile）
cd sdk/python
NO_PROXY=127.0.0.1,localhost MODELCOMPASS_LIVE_TEST=1 \
  uv run pytest tests/integration/test_sdk_live.py --no-cov
```
