# 数据模型与配置格式

## 1. 领域与存储

领域实体为 `ModelProfileRecord`，对应 MySQL 表 `model_profiles`。连接信息作为 Profile 内嵌值对象，不存在 `connection_id`、外键或关联表。

## 2. `model_profiles` 字段

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | 是 | UUID | 主键，也是 `profile_id` |
| `name` | `VARCHAR(128)` | 是 | 无 | 配置方案名称 |
| `description` | `TEXT` | 否 | `NULL` | 唯一允许显式为 null 的 PATCH 字段 |
| `model` | `VARCHAR(255)` | 是 | 无 | 上游模型 ID，大小写敏感 |
| `model_type` | `VARCHAR(32)` | 是 | 无 | 六类模型枚举 |
| `protocol` | `VARCHAR(64)` | 是 | 无 | 调用协议枚举 |
| `endpoint` | `VARCHAR(128)` | 是 | 协议生成 | 相对资源路径 |
| `default_params` | `JSON` | 是 | `{}` | 默认调用参数 |
| `capabilities` | `JSON` | 是 | `{}` | 能力元数据 |
| `metadata` | `JSON` | 是 | `{}` | 扩展元数据 |
| `provider` | `VARCHAR(64)` | 是 | 无 | 供应商 |
| `base_url` | `VARCHAR(1024)` | 是 | 无 | API 根地址 |
| `api_key` | `TEXT` | 是 | `''` | 明文 Key，Bearer 时非空 |
| `auth_type` | `VARCHAR(32)` | 是 | `bearer` | `bearer` 或 `none` |
| `headers` | `JSON` | 是 | `{}` | 字符串请求头 |
| `timeout_seconds` | `INT` | 是 | `60` | 1–600 |
| `max_retries` | `SMALLINT` | 是 | `2` | 0–10 |
| `enabled` | `BOOLEAN` | 是 | `TRUE` | 是否允许分发 runtime-config |
| `revision` | `INT` | 是 | `1` | 修订号 |
| `idempotency_key` | `VARCHAR(128)` | 否 | `NULL` | 创建幂等键，非空唯一 |
| `request_hash` | `CHAR(64)` | 否 | `NULL` | 规范化请求 SHA-256 |
| `created_at` | `DATETIME(6)` | 是 | UTC | 创建时间 |
| `updated_at` | `DATETIME(6)` | 是 | UTC | 更新时间 |

约束与索引前缀统一为 `ck_model_profiles_*`、`ix_model_profiles_*`、`uq_model_profiles_idempotency_key`。`model`、`model_type`、`protocol` 等唯一性只约束其自身含义；模型 ID 不设全局唯一约束。

## 3. JSON 结构

管理详情 `ModelProfile`：

```json
{
  "id": "8b59de50-aa6d-4f83-972d-f7b4f84c7988",
  "name": "通用 DeepSeek 对话",
  "description": "多个应用共用",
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
  "revision": 1,
  "created_at": "2026-01-01T00:00:00Z",
  "updated_at": "2026-01-01T00:00:00Z"
}
```

`runtime-config` 返回相同结构，但不包含 `enabled`。摘要 `ModelProfileSummary` 包含 `id`、`name`、`model`、`model_type`、`protocol`、`endpoint`、`provider`、`health`、`enabled`、`revision` 和时间字段，其中 `health` 为 `ProfileHealthBrief`（`status`、`checked_at`、`latency_ms`、`stale`、`revision_outdated`、`monitor_enabled`），不返回密钥或策略细节。

## 4. 生命周期

- 创建时 revision=1。
- 成功 PATCH 后 revision+1，未变化字段保留。
- 只有 description 可以显式传 null 清空，其他 null 返回 422。
- 更新和删除按行加锁，有 If-Match 时先核对 revision。
- 幂等键与请求哈希随 Profile 持久化，不出现在公开响应中。
- 停用后 runtime-config 返回 404，管理详情和列表仍可读取。
- 删除是永久删除，不保存历史内容。

## 4.1 健康监控表（0005 新增）

两张表均通过外键关联 `model_profiles.id` 并设置 `ON DELETE CASCADE`，删除 Profile 时健康数据一并删除；日期列均为 MySQL `DATETIME(6)`（UTC 朴素时间存储，接口输出带 `Z`）。

### `model_profile_health`（一对一健康摘要与监控策略）

- 主键与外键：`profile_id`（`VARCHAR(36)`）。
- 策略列：`monitor_enabled`（默认跟随 Profile `enabled`）、`interval_seconds`（30–86400，默认 300）、`timeout_seconds`（1–30，默认 10）、`failure_threshold`（1–10，默认 2）、`params_override`（JSON，默认 `{}`）。
- 状态列：`status`（`unknown`/`healthy`/`degraded`/`unhealthy`）、`last_checked_at`、`last_success_at`、`next_check_at`、`last_checked_revision`、`last_latency_ms`、`last_http_status`、`last_error_code`、`last_error_message`、`consecutive_failures`、`consecutive_successes`。
- 并发与租约列：`health_revision`（策略版本，默认 1）、`lease_owner`、`lease_until`、`created_at`、`updated_at`。
- 约束与索引：检查约束限制状态枚举、区间和 `health_revision >= 1`；`ix_health_next_check (monitor_enabled, next_check_at)` 支撑到期任务扫描。

### `model_profile_health_checks`（检查历史）

- 主键：`id`（`VARCHAR(36)` UUID）。
- 字段：`profile_id`、`trigger_type`（`manual_profile` / `scheduled`）、`mode`（`model` / `connectivity`）、`profile_revision`、`status`（`healthy`/`degraded`/`unhealthy`）、`started_at`、`finished_at`、`latency_ms`、`http_status`、`error_code`、`error_message`。
- 索引：`ix_health_checks_profile_time (profile_id, started_at)`、`ix_health_checks_status_time (status, started_at)`。
- 默认只保留最近 14 天的历史记录，由后台调度线程每日清理。

## 5. 迁移历史

| 迁移 | 作用 |
| --- | --- |
| `0001_initial` | 初始 `connections` 和 `model_configs` |
| `0002_model_cards` | 合并为自包含卡片并保留原配置 ID |
| `0003_card_api_hardening` | 增加创建幂等字段 |
| `0004_model_profiles` | 将 `model_cards` 改名 `model_profiles` 并统一约束与索引名称 |
| `0005_profile_health` | 新增 `model_profile_health` 和 `model_profile_health_checks`，并为既有 Profile 回填健康摘要 |

0004 只改变表和物理约束命名，保留全部记录、ID、revision、启停用和幂等数据。降级时恢复 `model_cards` 名称。

0005 升级时为每个既有 Profile 插入一条健康摘要：`monitor_enabled` 取该 Profile 当前 `enabled`，初始 `status='unknown'`，`next_check_at` 在 0–300 秒内按 `CRC32(id)` 打散。回填不修改 `model_profiles` 的任何字段。降级先删除历史表再删除摘要表，保留 `model_profiles` 完整数据。
