# 模型健康测试与监控设计

本文说明 ModelCompass v0.5.0 引入的上游模型健康测试、周期监控、历史记录与 Prometheus 指标的设计与实现，并对比相关开源产品的实现方式。

## 1. 目标与边界

模型健康解决两个不同时间点的需求：

1. **创建或修改前验证**：管理员在管理台填写模型和连接参数时，先验证上游是否可达、模型是否可调用，避免保存错误配置。
2. **运行期持续监控**：已保存的 ModelProfile 按策略周期检测上游可用性，记录健康历史并通过 Prometheus 暴露指标供外部告警。

必须严格区分三类概念：

| 概念 | 路径 / 字段 | 语义 |
| --- | --- | --- |
| 服务自身健康 | `GET /model-compass/healthz` | 只检查 ModelCompass 进程与 MySQL 连接，决定容器健康状态，不受上游模型影响 |
| 配置分发开关 | `ModelProfile.enabled` | 管理员控制的业务开关；上游异常**不会**自动修改 `enabled` |
| 模型配置修订号 | `ModelProfile.revision` | 配置内容变更版本；探针执行和健康状态变化**不会**递增 `revision` |

模型健康异常时，`runtime-config` 仍照常返回配置。是否熔断、切换模型或告警，由消费方或外部告警系统基于健康接口和指标决定。

## 2. 开源实现调研与对比

| 产品 / 工具 | 实现方式 | 优点 | 对本项目的局限 |
| --- | --- | --- | --- |
| **LiteLLM Proxy** | 提供 `/health`（按模型列表测试）与后台 `background_health_checks`；向模型发最小推理请求，区分慢/超时/异常并暴露 Prometheus 指标 | 直接覆盖多协议模型探针，指标维度清晰 | 强绑定模型路由代理与负载均衡状态，配置模型与部署实例耦合较重 |
| **New API / One API** | 渠道管理支持“测试渠道”（可选指定模型）和定时测速；失败可自动禁用渠道或调整优先级，支持恢复测试 | 创建后验证、定时检测、状态面板体验直观 | 测试与“渠道”绑定，自动禁用会直接影响业务分发；重度面向令牌转发网关 |
| **Dify 模型供应商** | 保存供应商凭证时做凭证/模型校验（credential validation），自定义模型可测试 | 保存前即时反馈，校验失败阻止保存 | 主要是一次性凭证校验，缺少持续健康历史与状态机 |
| **Gatus** | 声明式探针（HTTP/TCP/DNS/ICMP），支持条件断言、失败/成功阈值（`failure-threshold` / `success-threshold`）、间隔与告警 | 健康状态机（healthy/unhealthy/degraded）和阈值恢复规则成熟 | 面向通用端点可用性，不理解 Chat/Embedding/Rerank/ASR/TTS 响应结构 |
| **Uptime Kuma** | 多种监控类型、心跳历史、状态页、通知渠道 | 心跳历史可视化与通知能力强 | 同样不理解模型响应结构；独立重型组件 |
| **Prometheus Blackbox Exporter** | 外部 HTTP/TCP 黑盒探测 + Prometheus 告警规则 | 探测与业务解耦，指标生态标准 | 需要额外部署 exporter，且模型 API Key 鉴权与请求体模板配置繁琐 |

### 选型结论

- 借鉴 **LiteLLM** 的轻量模型探针：不发大请求、限制 token 数、覆盖多种模型协议。
- 借鉴 **Gatus** 的阈值状态机：区分瞬时异常（429/408）、硬错误（401/403/404/参数错误）与软失败（超时/5xx），支持连续成功恢复。
- 借鉴 **New API** 的管理台体验，但**不自动修改** ModelProfile 的 `enabled`，避免监控探针故障导致业务配置突然 404。
- 不引入 Gatus/Uptime Kuma/Redis/Celery 等额外基础设施，直接复用现有 **FastAPI + MySQL** 实现单 Profile 租约去重与后台调度。

## 3. 探针模式与协议实现

### 3.1 两种探针模式

| 模式 `mode` | 探测内容 | 是否消耗模型推理 | 是否更新健康摘要状态 |
| --- | --- | --- | --- |
| `connectivity` | 对 `base_url` 的 host:port 建立 TCP 连接（HTTPS 额外做 TLS 握手，校验证书链） | 否 | 否，仅写入检查历史 |
| `model`（默认） | 按协议向上游发送最小真实模型调用并校验响应结构 | 是（极小 token 量） | 是，写入历史并更新状态机 |

`connectivity` 适合只确认网关/网络可达的场景；要确认模型权限、模型 ID 和推理可用性，应使用 `model`。

### 3.2 各协议探针请求与成功判定

请求 URL 统一为 `rstrip(base_url, "/") + endpoint`。成功要求 HTTP 2xx 且响应满足对应结构：

| `protocol` | 默认探针请求 | 响应成功判定 |
| --- | --- | --- |
| `openai.chat_completions` | `{"model": ..., "messages": [{"role": "user", "content": "ping"}], "max_tokens": 16, "stream": false}` | JSON 含列表 `choices`（Responses 风格端点兼容判断见下） |
| `openai.responses` | `{"model": ..., "input": "ping", "max_output_tokens": 32, "stream": false}` | JSON 含 `output` 或 `output_text` |
| `openai.embeddings` | `{"model": ..., "input": "ping"}` | JSON 的 `data` 为非空列表 |
| `jina.rerank` | `{"model": ..., "query": "health", "documents": ["alpha", "beta"], "top_n": 1}` | JSON 的 `results` 为列表 |
| `openai.audio_transcriptions` | multipart 上传内置生成的 1 秒 16kHz 正弦波 `health-check.wav` 与 `model` 字段 | JSON 包含 `text` 字段 |
| `openai.audio_speech` | `{"model": ..., "input": "ping", "voice": ...}` | `Content-Type` 为 `audio/*` 或 `application/octet-stream` 且内容非空 |

对于 `chat_completions`，代码同时接受含 `choices` 或含 `output`/`output_text` 的响应，以兼容部分网关统一包装返回。

### 3.3 参数合并与覆盖规则

- **默认不合并业务 `default_params`**：避免业务参数中的 `messages`、`max_tokens`、流式开关或复杂参数导致探针失败或成本放大。唯一例外是 TTS 的 `voice`：按 `params_override.voice` → `default_params.voice` → `alloy` 顺序取值。
- **`params_override`**：在监控策略或探针参数中额外覆盖的 JSON 对象，允许如 `temperature`、`max_tokens` 等推理参数。
- **禁止覆盖字段**：`model`、`messages`、`input`、`query`、`documents`、`file`、`stream`，以及 `api_key`、`api-key`、`apikey`、`authorization`、`access_token`、`token`。保存监控策略时包含这些字段直接返回 422；运行时探针也会过滤。
- **认证与请求头**：复用 Profile 的 `headers` 和 `auth_type`（`bearer` 时自动带 `Authorization: Bearer ...`，显式 `headers.Authorization` 优先）。

### 3.4 安全与资源保护

- 超时：`timeout_seconds` 范围 1–30 秒（草稿测试可单独传，默认 10 秒；已保存配置取监控策略值）。
- **禁用 HTTP 重定向**（`follow_redirects=False`），防止探针被 30x 引向内网其他地址。
- **响应体上限**：JSON 响应 64 KB，TTS 音频响应 1 MB；超限判为响应异常。
- **错误脱敏与最小留存**：错误消息中的 `sk-...` 替换为 `sk-***`，长度截断至 480 字符；**不保存模型输出内容**，只保存状态、HTTP 状态码、延迟与脱敏错误信息。
- **目标地址限制**：解析目标主机 IP，拒绝 link-local（如 `169.254.169.254` 云元数据地址）、multicast 和 unspecified 地址；允许内网私有地址（自部署模型如 Ollama、vLLM 常见场景）。返回 `error_code=UNSAFE_TARGET`。

## 4. 健康状态与状态机

### 4.1 状态定义

| 状态 `status` | 含义 |
| --- | --- |
| `unknown` | 尚未执行过模型健康检查（新建回填或手动清空后） |
| `healthy` | 最近一次模型检查正常，且满足恢复条件 |
| `degraded` | 部分异常或处于恢复/重试观察期：如触发限流（408/429）、首次软失败未达阈值、异常恢复中首次成功 |
| `unhealthy` | 确认不可用：硬错误（鉴权失败、模型不存在、参数无效、响应结构不符）或软失败达到阈值 |

辅助字段：

- `stale`：`last_checked_at` 为空，或早于 `max(3 × interval_seconds, 600)` 秒之前。表示健康数据已过期或从未检查。
- `revision_outdated`：`last_checked_revision != profile.revision`。表示探针发起时的配置版本与当前 Profile 修订号不一致（例如探针期间配置被修改，或修改后尚未完成新一轮模型检查）。
- `monitor_enabled`：是否参与后台周期监控。

### 4.2 失败严重度分类

探针原始结果带有内部严重度 `severity`：

| 触发条件 | `error_code` | `severity` | 对状态机的影响 |
| --- | --- | --- | --- |
| 探针成功且结构合法 | 无 | `success` | `consecutive_successes + 1`，`consecutive_failures = 0`；若原状态为 `unhealthy` 且连续成功 < 2，则转为 `degraded`，否则转 `healthy` |
| HTTP 408 / 429 | `RATE_LIMITED` | `transient` | 转为 `degraded`，不计入 `consecutive_failures` |
| HTTP 401 / 403 | `AUTH_FAILED` | `hard` | 立即 `unhealthy` |
| HTTP 404 | `MODEL_NOT_FOUND` | `hard` | 立即 `unhealthy` |
| HTTP 400 / 422 | `INVALID_REQUEST` | `hard` | 立即 `unhealthy` |
| HTTP 2xx 但响应结构不符 / JSON 解析失败 / 超大小 | `INVALID_RESPONSE` | `hard` | 立即 `unhealthy` |
| HTTP 5xx / 其他非 2xx | `UPSTREAM_ERROR` / `HTTP_ERROR` | `soft` | `consecutive_failures + 1`；达到 `failure_threshold` 转 `unhealthy`，否则转 `degraded` |
| 超时 / 连接失败 / 目标地址被拒 | `UPSTREAM_TIMEOUT` / `CONNECTION_FAILED` / `UNSAFE_TARGET` 等 | `soft`（目标地址拒绝为 `hard`） | 同软失败阈值规则；`UNSAFE_TARGET` 立即 `unhealthy` |

### 4.3 历史记录状态语义

- `model` 模式的历史记录 `status` 记录**应用状态机后的健康结论**，因此 `POST .../health-checks` 返回值与随后查询 `GET .../health` 的 `status` 一致（例如阈值 2 下首次 5xx 返回 `degraded`）。
- `connectivity` 模式的历史记录 `status` 为本次连接探测结果（`healthy` 或 `unhealthy`），且不改变 Profile 摘要状态。

### 4.4 下次检查时间（退避与恢复）

- 成功：`now + interval_seconds`。
- 瞬时异常（429/408）：`now + max(30, interval_seconds / 2)`，更快复测以确认限流是否缓解。
- 其他失败：指数退避 `now + min(86400, interval_seconds * min(4, 2^consecutive_failures))`（退避系数上限 4，即最多延迟到 4 倍间隔）。
- 修改监控策略 `interval_seconds` 或开启 `monitor_enabled` 时，`next_check_at` 提前到约 2 秒后，便于立即生效。
- 修改 Profile 配置（PATCH）时，将健康摘要 `next_check_at` 提前约 2 秒触发复测，并将 `revision_outdated` 标为 true。

## 5. 调度与并发租约

### 5.1 为什么用 MySQL 租约

ModelCompass 以轻量单容器或小规模部署为主，不希望为了周期任务强制引入 Redis、Celery 或独立调度服务。MySQL 本身可提供跨进程/跨副本的原子条件更新：

```sql
UPDATE model_profile_health
SET lease_owner = :owner, lease_until = :now_plus_lease, updated_at = :now
WHERE profile_id = :profile_id
  AND (lease_until IS NULL OR lease_until < :now)
```

- 影响行数为 0 表示已有其他执行者持有有效租约：手动触发返回 `409 HEALTH_CHECK_IN_PROGRESS`，周期任务直接跳过。
- 租约时长为 `timeout_seconds + 30` 秒，即使执行进程崩溃，租约到期后也会自动释放，不会永久卡死。
- 外部 HTTP 探针执行期间**不持有数据库连接事务**：认领租约后提交并关闭会话，调用上游完成后重新开启事务、校验 `lease_owner` 仍是本人再更新摘要、释放租约并插入历史。

### 5.2 周期调度器

- 生命周期：FastAPI lifespan 中启动 `HealthScheduler`（`MODELCOMPASS_HEALTH_MONITOR_ENABLED=true` 时启用，默认开启），应用退出时停止接收新任务并回收线程池。
- 线程模型：1 个调度轮询线程 + `ThreadPoolExecutor`（默认 `concurrency=4` 个工作线程），使用信号量限制在途任务数。
- 轮询间隔：默认每 `5` 秒扫描一次 `monitor_enabled=true`、`model_profiles.enabled=true` 且 `next_check_at <= now` 的记录（按 `next_check_at` 排序，每批最多 `concurrency * 5` 个）。
- 停用的 Profile 不执行周期探针，但仍可在管理台手动执行健康检查。
- 新建 Profile 的首次周期检查时间在 `0 ~ 300` 秒内按 UUID 打散；迁移回填的既有记录用 `CRC32(id) % 300` 打散，避免重启后集中请求上游。
- 历史清理：调度线程每天执行一次清理，删除超过 **14 天**的检查历史。

## 6. 数据模型与并发版本

### 6.1 `model_profile_health`（健康摘要与策略，一对一）

每个 ModelProfile 对应一行（`profile_id` 主键，`ON DELETE CASCADE`）：

- 策略：`monitor_enabled`、`interval_seconds`（30–86400，默认 300）、`timeout_seconds`（1–30，默认 10）、`failure_threshold`（1–10，默认 2）、`params_override`（JSON，默认 `{}`）。
- 状态：`status`、`last_checked_at`、`last_success_at`、`next_check_at`、`last_checked_revision`、`last_latency_ms`、`last_http_status`、`last_error_code`、`last_error_message`、`consecutive_failures`、`consecutive_successes`。
- 并发与租约：`health_revision`（策略乐观锁版本，初始 1）、`lease_owner`、`lease_until`、时间戳。

### 6.2 `model_profile_health_checks`（检查历史）

字段：`id`（UUID 主键）、`profile_id`（外键级联删除）、`trigger_type`（`manual_profile` / `scheduled`）、`mode`（`model` / `connectivity`）、`profile_revision`、`status`、`started_at`、`finished_at`、`latency_ms`、`http_status`、`error_code`、`error_message`。

索引：`ix_health_checks_profile_time (profile_id, started_at)` 与 `ix_health_checks_status_time (status, started_at)`。默认保留 14 天。

### 6.3 独立 `health_revision` ETag

健康监控策略修改使用独立的 `health_revision` 而非 `profile.revision`：

- `GET .../{profile_id}/health` 返回响应头 `ETag: "<health_revision>"`。
- `PATCH .../{profile_id}/health-monitor` 支持 `If-Match: "<health_revision>"`（或 `*`）；不匹配返回 `412 HEALTH_REVISION_CONFLICT`。
- 周期探针更新健康状态只写状态字段，**不递增** `health_revision` 和 `profile.revision`；只有用户修改监控策略才递增 `health_revision`。

## 7. 接口与使用示例

所有业务路径前缀为 `/model-compass/api/v1/model-profiles`（下表省略此前缀）：

| 方法与相对路径 | 说明 | 关键响应 / 错误码 |
| --- | --- | --- |
| `POST /health-checks` | 测试未保存的草稿配置，不落库、不写历史 | `200 HealthProbeResult`；`422` 参数非法 |
| `GET /health-summary` | 全局各健康状态数量统计（基于当前所有健康摘要） | `200 {total, healthy, degraded, unhealthy, unknown}` |
| `GET /{profile_id}/health` | 获取健康摘要与监控策略 | `200 HealthSummaryRead` + `ETag`；`404` |
| `PATCH /{profile_id}/health-monitor` | 部分更新监控策略 | `200 HealthSummaryRead` + `ETag`；`412 HEALTH_REVISION_CONFLICT`；`422` |
| `POST /{profile_id}/health-checks` | 对已保存配置立即执行一次检查，写入历史 | `200 HealthCheckRead`；`409 HEALTH_CHECK_IN_PROGRESS`；`404` |
| `GET /{profile_id}/health-checks` | 分页查询检查历史，支持 `status` 过滤 | `200 {items, total, page, page_size}` |

### 7.1 创建前草稿测试

```bash
curl -s http://127.0.0.1:8000/model-compass/api/v1/model-profiles/health-checks \
  -H 'Content-Type: application/json' \
  -d '{
    "mode": "model",
    "timeout_seconds": 10,
    "config": {
      "name": "待创建对话",
      "model": "deepseek-chat",
      "model_type": "llm",
      "protocol": "openai.chat_completions",
      "connection": {
        "provider": "deepseek",
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "sk-xxx",
        "auth_type": "bearer"
      }
    }
  }'
```

返回示例：

```json
{
  "mode": "model",
  "status": "healthy",
  "latency_ms": 612,
  "http_status": 200,
  "error_code": null,
  "message": "Model probe succeeded",
  "checked_at": "2026-12-23T02:00:00Z"
}
```

注意：草稿测试上游失败时接口本身仍返回 `200`，通过响应体中的 `status`（`degraded`/`unhealthy`）和 `error_code` 判断结果；只有请求体结构非法（如 URL 格式错误）才返回 `422`。

### 7.2 立即检查已保存配置与更新策略

```bash
# 立即检查（默认 model 模式；可加 {"mode":"connectivity"}）
curl -s -X POST http://127.0.0.1:8000/model-compass/api/v1/model-profiles/<profile_id>/health-checks \
  -H 'Content-Type: application/json' -d '{}'

# 读取策略后更新（使用 health_revision 作为 If-Match）
curl -s -X PATCH http://127.0.0.1:8000/model-compass/api/v1/model-profiles/<profile_id>/health-monitor \
  -H 'Content-Type: application/json' \
  -H 'If-Match: "1"' \
  -d '{"interval_seconds": 120, "failure_threshold": 3, "params_override": {"max_tokens": 8}}'
```

## 8. Prometheus 指标与告警

### 8.1 抓取端点

`GET /model-compass/metrics`（公开文本格式 `text/plain; version=0.0.4`，不带 API 版本号，不返回任何 API Key）。

| 指标名 | 类型 | 标签 | 说明 |
| --- | --- | --- | --- |
| `modelcompass_profile_up` | gauge | `profile_id`, `model_type` | 当前状态为 `healthy` 时为 1，否则为 0 |
| `modelcompass_profile_health_status` | gauge | `profile_id`, `model_type`, `status` | 状态 one-hot，四种状态各一条序列 |
| `modelcompass_profile_health_stale` | gauge | `profile_id`, `model_type` | 健康数据过期或从未检查时为 1 |
| `modelcompass_profile_health_latency_seconds` | gauge | `profile_id`, `model_type` | 最近一次模型探针延迟（秒），未检查时不输出该序列 |
| `modelcompass_profile_last_success_timestamp_seconds` | gauge | `profile_id`, `model_type` | 最近一次成功模型探针的 Unix 时间戳 |
| `modelcompass_profile_last_check_timestamp_seconds` | gauge | `profile_id`, `model_type` | 最近一次模型探针的 Unix 时间戳 |
| `modelcompass_profile_checks_total` | counter | `profile_id`, `model_type`, `status` | 已记录历史中 `healthy`/`degraded`/`unhealthy` 的数量（清理 14 天前历史后计数会相应回落） |

注意：`modelcompass_profile_checks_total` 统计的是数据库当前保留窗口内的历史条数，不是进程内单调递增计数器；做长期增长告警建议主要使用 `up`、`health_status` 和 `last_success_timestamp_seconds`。

### 8.2 Prometheus 抓取与告警规则示例

```yaml
scrape_configs:
  - job_name: modelcompass
    metrics_path: /model-compass/metrics
    static_configs:
      - targets: ["modelcompass-host:8000"]

# alerting_rules.yml 示例
groups:
  - name: modelcompass-profile-health
    rules:
      - alert: ModelProfileUnhealthy
        expr: modelcompass_profile_health_status{status="unhealthy"} == 1
        for: 5m
        labels:
          severity: critical
        annotations:
          summary: "模型配置 {{ $labels.profile_id }} 持续异常超过 5 分钟"

      - alert: ModelProfileDegradedOrStale
        expr: modelcompass_profile_health_status{status="degraded"} == 1 or modelcompass_profile_health_stale == 1
        for: 15m
        labels:
          severity: warning
        annotations:
          summary: "模型配置 {{ $labels.profile_id }} 长时间降级或健康数据过期"
```

## 9. 配置参数与故障排查

### 9.1 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MODELCOMPASS_HEALTH_MONITOR_ENABLED` | `true` | 是否启动后台周期监控调度器（测试环境通常设为 `false`） |
| `MODELCOMPASS_HEALTH_MONITOR_CONCURRENCY` | `4` | 单个实例同时执行的模型探针最大并发数 |
| `MODELCOMPASS_HEALTH_MONITOR_POLL_SECONDS` | `5` | 后台调度器扫描到期任务的间隔秒数 |

### 9.2 管理台操作路径

- 新建/编辑弹窗底部提供 **“仅测试连接”** 与 **“测试模型健康”** 按钮。表单内容修改后，已显示的旧测试结果会标记为“配置已修改，以下测试结果已失效”。
- 列表新增独立的 **“健康状态”** 列（与“启用”开关分开），显示 `配置已变更` 或 `数据待更新` 提示。
- 每行 **“健康”** 按钮打开健康详情抽屉：查看摘要、立即检查模型/网络连通、编辑监控策略（自动携带 `health_revision` If-Match）、分页查看检查历史。

### 9.3 常见问题

- **TCP 通但模型探针 401/403**：网络可达但 API Key 无效或权限不足，属于硬错误立即 `unhealthy`，应检查密钥和模型访问权限。
- **模型探针 400 或响应结构异常**：常见于上游要求特定参数（例如部分推理模型限制 `max_tokens` 名称）或网关返回非标准包装。可在 `params_override` 中指定兼容参数，或先用 `connectivity` 模式验证连通性。
- **TTS 探针失败提示非音频**：检查上游是否实际兼容 OpenAI `/audio/speech` 接口并返回 `audio/*` Content-Type。
- **频繁 429 导致状态在 degraded 与 healthy 间波动**：429 被视为瞬时异常，系统会缩短一半周期复测；可适当增大 `interval_seconds` 降低探针频率。
