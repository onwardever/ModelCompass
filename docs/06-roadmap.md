# 实施路线图

## 1. 当前状态

- 领域已统一为 `ModelProfile`，对应 MySQL 表 `model_profiles`。
- 规范业务路径为 `/model-compass/api/v1/model-profiles`。
- 消费路径为 `.../{profile_id}/runtime-config`。
- 运维、文档、管理台和资源统一位于 `/model-compass/` 下。
- 旧 `/api/v1/model-cards` 在迁移期兼容并带弃用标记。
- v0.3 的严格空值、If-Match、ETag/304、摘要列表和创建幂等继续保留。
- v0.5.0 已交付模型健康测试与持续监控：六协议草稿探针、TCP/TLS 连通探针、阈值状态机、MySQL 租约后台调度、独立 `health_revision` 乐观锁、检查历史、健康详情抽屉和 `/model-compass/metrics` Prometheus 指标。
- Python SDK 第一期（`modelcompass` 包，`sdk/python/`）已交付：同步/异步管理客户端、健康接口、带 TTL/ETag 304/stale 兜底/fallback/offline 的 `ModelConfigProvider`、OpenAI 适配和 wheel 离线打包支持。

## 2. 兼容窗口退出

1. 通知现有 AI 应用把完整 `MODELCOMPASS_API_BASE_URL` 配置为 `.../model-compass/api/v1`。
2. 确认旧路径日志与访问来源都已迁移。
3. 删除 `/api/v1/model-cards` 路由、旧 `/config` 别名和弃用中间件。
4. 规范 ModelProfile 路径不变。

## 3. M4：接入体验

- Python SDK 增强（按需二期）：LangChain/LlamaIndex 适配器、显式 0600 权限磁盘缓存、若服务端开启鉴权则支持 Token 刷新。
- TypeScript SDK，统一接收完整 API Base URL 和 `profile_id`，默认使用 ETag 本地缓存与条件读取。
- 卡片复制、批量启停用、导入导出按需求评审（连接测试与健康监控已完成）。
- 可选的 `/api/v1` 独立域名简化挂载或配置化入口前缀，需要保持 OpenAPI servers 与实际一致。
- 可选健康通知渠道（Webhook/飞书/钉钉/邮件）或内置告警规则：当前通过 Prometheus 告警规则覆盖外部通知。

## 4. M5：共享凭证

只有统一轮换成为明确需求时，再增加可选 `credential_id`。应用仍通过 runtime-config 一次获得完整配置，无需单独查询凭证。

## 5. M6：协议与安全扩展

- Cohere 原生 Rerank 和更多模型类型。
- 认证、权限、密钥加密、审计和历史回滚。
- 生产 TLS 与限流策略。

所有公开契约变更遵循语义化版本和 `/v2` 迁移原则，项目补丁版本不触发 API 主版本变化。
