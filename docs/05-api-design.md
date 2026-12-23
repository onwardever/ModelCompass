# API 设计

## 1. 基础信息

共享域名、端口或反向代理下的规范形式：

- API Base URL：`http://127.0.0.1:8000/model-compass/api/v1`
- 资源前缀：`{API_BASE_URL}/model-profiles`
- 公开契约主版本：`v1`
- 当前项目版本：`0.5.0`
- 媒体类型：`application/json`
- 字段：`snake_case`
- ID：UUID
- 时间：UTC ISO 8601
- 认证：当前 MVP 无认证
- 机器契约：[openapi.yaml](./openapi.yaml)

应用应配置完整 `MODELCOMPASS_API_BASE_URL`，不要拼接 `/api/v1`。

## 2. 接口总览

| 方法与路径 | 说明 |
| --- | --- |
| `GET /model-compass/api/v1/model-profiles` | 摘要分页列表 |
| `POST /model-compass/api/v1/model-profiles` | 创建完整 ModelProfile |
| `GET /model-compass/api/v1/model-profiles/{profile_id}` | 管理详情，包含 `enabled` |
| `PATCH /model-compass/api/v1/model-profiles/{profile_id}` | 部分更新或启停用，revision 递增 |
| `DELETE /model-compass/api/v1/model-profiles/{profile_id}` | 删除 Profile |
| `GET /model-compass/api/v1/model-profiles/{profile_id}/runtime-config` | 获取启用 Profile 的运行时配置 |
| `POST /model-compass/api/v1/model-profiles/health-checks` | 草稿健康/连通探针测试（不落库） |
| `GET /model-compass/api/v1/model-profiles/health-summary` | 各健康状态数量统计 |
| `GET /model-compass/api/v1/model-profiles/{profile_id}/health` | 获取健康摘要与监控策略（ETag） |
| `PATCH /model-compass/api/v1/model-profiles/{profile_id}/health-monitor` | 更新监控策略（If-Match health_revision） |
| `POST /model-compass/api/v1/model-profiles/{profile_id}/health-checks` | 立即检查已保存 Profile 并写历史 |
| `GET /model-compass/api/v1/model-profiles/{profile_id}/health-checks` | 分页查询检查历史 |

运维与文档：

```text
/model-compass/healthz
/model-compass/metrics
/model-compass/openapi.json
/model-compass/docs
```

## 3. 摘要列表

参数：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `page` | `1` | 大于等于 1 |
| `page_size` | `20` | 1–100 |
| `keyword` | 无 | 匹配名称、模型 ID 或供应商 |
| `enabled` | 无 | 启停用筛选 |
| `model_type` | 无 | 六类模型枚举 |
| `protocol` | 无 | 协议枚举 |

`items` 为 `ModelProfileSummary`，包含 `id`、`name`、`model`、`model_type`、`protocol`、`endpoint`、`provider`、`health`、`enabled`、`revision` 和时间字段，不返回密钥和大型 JSON。`health` 摘要含 `status`、`checked_at`、`latency_ms`、`stale`、`revision_outdated`、`monitor_enabled`。

应用可使用 `?enabled=true` 发现可用 Profile。

## 4. 创建 ModelProfile

```http
POST /model-compass/api/v1/model-profiles
Content-Type: application/json
Idempotency-Key: deploy:profile-001
```

```json
{
  "name": "通用 DeepSeek 对话",
  "description": "多个 AI 应用共用",
  "model": "deepseek-chat",
  "model_type": "llm",
  "protocol": "openai.chat_completions",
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
  "enabled": true
}
```

返回 `201`、完整 Profile、`Location`、ETag 和 `Idempotency-Replayed`。

幂等规则：

- 相同键、相同规范化请求：返回第一次的 Profile，回放响应 `Idempotency-Replayed: true`。
- 相同键、不同请求：`409 IDEMPOTENCY_CONFLICT`。
- 键允许字母、数字、点、下划线、冒号和连字符，最长 128。
- 数据持久化后重放能力不受服务重启影响。

## 5. 管理读取与更新

管理详情始终可以读取启用的或停用的 Profile，响应包含 ETag。

PATCH 示例：

```json
{
  "protocol": "openai.responses",
  "connection": {
    "base_url": "https://new.example.com/v1",
    "api_key": "sk-new"
  }
}
```

未提交字段保持不变。每次成功更新 revision 递增 1，ID 不变，`endpoint` 重新生成。

空值规则：

- `description: null` 表示清空备注。
- 其他顶层字段和嵌套连接字段传 null 均返回 422。
- 空 PATCH 和空 connection 对象返回 422。

并发规则：

```http
If-Match: "3"
```

- 当前 revision 匹配时执行更新或删除。
- 不匹配返回 `412 REVISION_CONFLICT`，details 包含当前 revision。
- `If-Match: *` 只检查存在。
- 格式错误返回 `400 INVALID_ETAG`。
- 服务通过行锁保证相同 revision 的并发更新只有一个成功。

## 6. runtime-config

```http
GET /model-compass/api/v1/model-profiles/{profile_id}/runtime-config
```

启用 Profile 返回完整模型与连接信息，不包含管理态 `enabled`：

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
  "revision": 1,
  "created_at": "2026-01-01T00:00:00Z",
  "updated_at": "2026-01-01T00:00:00Z"
}
```

卡片或配置停用时返回 `404 NOT_FOUND`。响应包含 ETag，支持：

```http
If-None-Match: "3"
```

revision 未变化返回 304 无响应体；变化时返回 200、完整配置和新 ETag。

应用构造上游地址：

```text
rstrip(config.connection.base_url, "/") + config.endpoint
```

## 7. 消费示例

使用 Python 的应用可以直接安装官方 Python SDK（`sdk/python/`）获取类型化客户端和带缓存/降级能力的配置加载器，免去手写 HTTP 与缓存逻辑，详见 [Python SDK 设计与使用指南](./10-python-sdk.md)。以下示例展示不依赖 SDK 的原生 HTTP 调用方式：

```python
import json
from urllib.request import urlopen
from openai import OpenAI

base_url = "http://127.0.0.1:8000/model-compass/api/v1"
profile_id = "8b59de50-aa6d-4f83-972d-f7b4f84c7988"
with urlopen(f"{base_url}/model-profiles/{profile_id}/runtime-config") as response:
    config = json.load(response)

connection = config["connection"]
client = OpenAI(
    base_url=connection["base_url"],
    api_key=connection["api_key"],
    timeout=connection["timeout_seconds"],
    max_retries=connection["max_retries"],
    default_headers=connection["headers"],
)
result = client.chat.completions.create(
    model=config["model"],
    messages=[{"role": "user", "content": "你好"}],
    **config["default_params"],
)
print(result)
```

## 7.1 健康测试与监控接口

详细状态机、字段定义和探针规则见 [08-health-monitoring.md](./08-health-monitoring.md) 与 [openapi.yaml](./openapi.yaml)。以下路径均位于 `{API_BASE_URL}/model-profiles` 下（即 `/model-compass/api/v1/model-profiles`）：

### 草稿测试 `POST /health-checks`

请求体：

```json
{
  "mode": "model",
  "timeout_seconds": 10,
  "config": {
    "name": "草稿验证",
    "model": "deepseek-chat",
    "model_type": "llm",
    "protocol": "openai.chat_completions",
    "connection": {
      "provider": "deepseek",
      "base_url": "https://api.deepseek.com/v1",
      "api_key": "sk-example",
      "auth_type": "bearer"
    }
  }
}
```

- `mode`：`model`（默认，真实轻量模型调用）或 `connectivity`（TCP/TLS 连通测试）。
- `timeout_seconds`：可选，1–30，默认 10。
- 成功调用接口返回 `200` 和 `HealthProbeResult`（`mode`、`status`、`latency_ms`、`http_status`、`error_code`、`message`、`checked_at`），不创建 Profile、不写历史。上游不可达或鉴权失败同样返回 `200`，以 `status` 与 `error_code` 表达结果。

### 健康统计 `GET /health-summary`

返回 `200`：`{"total": 5, "healthy": 3, "degraded": 1, "unhealthy": 1, "unknown": 0}`（统计所有健康摘要记录）。

### 健康摘要 `GET /{profile_id}/health`

返回 `HealthSummaryRead`，并在响应头返回 `ETag: "<health_revision>"`。除策略和状态字段外，还包含 `stale` 与 `revision_outdated`。

### 更新监控策略 `PATCH /{profile_id}/health-monitor`

请求头可携带 `If-Match: "<health_revision>"`（或 `*`）。请求体至少包含一个字段，且字段不允许为 null：

```json
{
  "monitor_enabled": true,
  "interval_seconds": 120,
  "timeout_seconds": 10,
  "failure_threshold": 2,
  "params_override": { "max_tokens": 8 }
}
```

- `interval_seconds`：30–86400；`timeout_seconds`：1–30；`failure_threshold`：1–10。
- `params_override` 禁止包含 `model`、`messages`、`input`、密钥字段等（见 08 文档），违反返回 `422`。
- 成功后 `health_revision` 加 1，返回新 ETag。不匹配返回 `412` 且 `code=HEALTH_REVISION_CONFLICT`（`details.current_health_revision` 给出当前值）。

### 立即检查 `POST /{profile_id}/health-checks`

请求体可选（默认 `{"mode": "model"}`），也可传 `{"mode": "connectivity"}`。返回 `200 HealthCheckRead`。若该 Profile 已有检查在执行（持有有效租约），返回 `409 HEALTH_CHECK_IN_PROGRESS`。手动检查不受 `monitor_enabled` 或 `enabled` 限制。

### 历史查询 `GET /{profile_id}/health-checks`

参数：`page`（默认 1）、`page_size`（默认 20，1–100）、`status`（可选，按健康状态过滤）。返回 `{items, total, page, page_size}`，按开始时间倒序排列。历史默认保留 14 天。

## 8. 旧 API 兼容

兼容期内以下接口仍工作，但不进入规范 OpenAPI：

```text
/api/v1/model-cards
/api/v1/model-cards/{profile_id}
/api/v1/model-cards/{profile_id}/config
```

兼容响应带：

```http
Deprecation: true
Link: </model-compass/api/v1/model-profiles>; rel="successor-version"
```

旧 `/config` 与规范 `runtime-config` 返回相同模型配置。建议调用方尽快改用 `MODELCOMPASS_API_BASE_URL` 和 `/model-profiles/{id}/runtime-config`。

## 9. 错误与健康检查

| 状态 | `code` | 场景 |
| --- | --- | --- |
| `400` | `INVALID_ETAG` | If-Match 格式无效 |
| `404` | `NOT_FOUND` | Profile 不存在，或 runtime-config 时 Profile 停用 |
| `409` | `IDEMPOTENCY_CONFLICT` | 幂等键对应不同请求体 |
| `409` | `HEALTH_CHECK_IN_PROGRESS` | 该 Profile 已有健康检查持有有效租约 |
| `412` | `REVISION_CONFLICT` | Profile If-Match 过期 |
| `412` | `HEALTH_REVISION_CONFLICT` | 监控策略 If-Match（health_revision）过期 |
| `422` | `VALIDATION_ERROR` | 字段、null、URL、枚举或 JSON 错误 |
| `500` | `INTERNAL_ERROR` | 未处理服务错误 |

`GET /model-compass/healthz` 正常返回 `{"status":"ok","database":"up"}`，数据库不可用返回 503 和 `{"status":"degraded","database":"down"}`。上游模型异常不会影响 `/healthz`。`GET /model-compass/metrics` 暴露上游模型健康 Prometheus 指标。
