# 竞品调研与产品定位

## 1. 调研目的

ModelCompass 需要解决的是：多个 AI 应用如何获得一致、可维护、可复用的模型连接与模型配置。调研重点关注三件事：

1. 配置保存在哪里，如何交付给应用。
2. 产品是否代理模型请求，是否承担路由、额度和用量治理。
3. 产品覆盖的是客户端配置文件、网关路由配置，还是可供任意应用消费的通用模型配置。

资料以产品官网、官方文档和官方仓库为主。未在公开资料中确认的能力不作推断。

## 2. 产品分类

### 2.1 本地客户端配置管理

代表产品：CC Switch。

[CC Switch](https://github.com/farion1231/cc-switch) 是跨平台桌面管理工具，面向 Claude Code、Codex、Gemini CLI、OpenCode、Kimi Code 等 AI 编程工具。它把供应商配置写入各工具使用的 JSON、TOML、YAML 或环境变量配置，减少手工编辑，并扩展了 MCP、Skills、Prompts 等管理能力。

其关键机制是**本机程序读写原生配置文件**。这种方式对现有客户端透明，但依赖每一种应用的配置路径、格式和版本适配。

### 2.2 带云同步的客户端配置管理

代表产品：KeySync、Pure Tokens。

[KeySync](https://www.merico.cn/keysync) 提供桌面客户端和网页端，支持统一配置模型、多设备同步以及团队分享。官方说明其客户端仍以各 AI 应用自己的格式写配置；密钥在离开设备前加密，写入前备份现有配置。网页端主要承担远程管理和同步，不能替代本机文件写入程序。

[Pure Tokens](https://www.puretokensx.com/) 将模型 API 服务与桌面端一键配置结合，用户选择客户端和模型后，由桌面端检查并应用配置。它更接近“模型服务 + 客户端接入工具”的一体化产品。

### 2.3 统一模型网关

代表产品：LiteLLM、New API、Portkey。

[LiteLLM](https://docs.litellm.ai/docs/proxy/docker_quick_start) 提供 OpenAI 兼容代理、Admin UI、模型管理、虚拟密钥、预算和用量追踪。完整模型管理和虚拟密钥能力依赖 PostgreSQL。应用把 Base URL 指向 LiteLLM，由 LiteLLM 请求上游模型服务。

[New API](https://docs.newapi.ai/zh/docs/guide/wiki/basic-concepts/project-introduction) 是自托管 AI 网关与用量管理系统，提供统一接口、多渠道路由、负载均衡、故障切换、令牌权限、模型访问控制、审计、成本分析和多租户能力。其[开源版本采用 AGPLv3](https://docs.newapi.ai/zh/docs/guide/wiki/basic-concepts/project-introduction)。

[Portkey](https://portkey.ai/docs/product/ai-gateway/universal-api) 提供统一模型 API、Gateway Configs、虚拟密钥、路由、重试、回退和可观测能力。其 Config 主要描述网关执行策略，与“向任意应用分发直连上游所需模型配置”不是同一种抽象。

## 3. 核心能力对比

| 维度 | CC Switch | KeySync | Pure Tokens | LiteLLM | New API | Portkey | ModelCompass 目标 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 核心抽象 | 本机应用供应商配置 | 多设备应用配置 | 模型服务与客户端接入 | 网关模型、虚拟密钥 | 渠道、令牌、用户与额度 | 网关 Config、虚拟密钥 | 自包含 ModelProfile |
| 配置交付 | 写原生配置文件 | 客户端写文件，云端同步 | 桌面端写配置 | 应用改接网关 | 应用改接网关 | 应用改接网关 | REST API 返回 JSON |
| 需要本机代理程序 | 是，桌面应用 | 是，桌面应用 | 是，桌面应用 | 否，但需部署网关 | 否，但需部署网关 | 否，但需部署或使用网关 | 否 |
| 通用配置拉取 API | 公开资料未见 | 公开资料未见 | 公开资料未见 | 有管理 API，但不是直连配置分发 | 有管理 API，但不是直连配置分发 | 有 Config API，语义偏网关策略 | 核心能力 |
| 模型流量经过中心 | 非核心定位 | 非核心定位 | 模型调用经过其服务 | 是 | 是 | 是 | 否 |
| 协议转换 | 非核心定位 | 非核心定位 | 由其模型服务承担 | 是 | 是 | 是 | 否 |
| 路由与故障切换 | 部分客户端/代理能力 | 非核心定位 | 由其服务承担 | 是 | 是 | 是 | MVP 不包含 |
| 用量、预算、计费 | 非核心定位 | 非核心定位 | 有模型服务计量 | 是 | 是 | 是 | MVP 不包含 |
| 用户与权限 | 非核心定位 | 有分享场景 | 有账号体系 | 有 | 完整多租户 | 有 | MVP 不包含 |
| 多模型类型 | 取决于目标客户端 | 取决于目标客户端 | 官方宣称覆盖多模态 | 广泛 | 广泛 | 广泛 | 显式管理六类 |
| 部署重心 | 单机桌面 | 桌面客户端 + 云服务 | 桌面客户端 + 云服务 | 网关 + PostgreSQL | 网关 + 数据库等 | 托管或自托管网关 | 单应用服务 + MySQL |
| 许可/交付 | [MIT](https://raw.githubusercontent.com/farion1231/cc-switch/main/LICENSE) | 免费客户端与服务，公开页未列开源许可 | 商业模型服务，公开页未列开源许可 | [核心 MIT，企业目录单独许可](https://raw.githubusercontent.com/BerriAI/litellm/main/LICENSE) | [AGPLv3，另有商业授权](https://docs.newapi.ai/zh/docs/guide/wiki/basic-concepts/project-introduction) | [网关 MIT](https://raw.githubusercontent.com/Portkey-AI/gateway/main/LICENSE)，另有托管服务 | 待定 |

表中的“公开资料未见”仅表示本次查阅未发现相应公开契约，不代表产品内部不存在相关接口。

## 4. 对 ModelCompass 的启示

### 4.1 控制面与数据面分离

模型网关同时承担控制面和数据面：既管理模型，也转发每一次模型请求。ModelCompass 只承担控制面：

```text
管理方 → ModelCompass → MySQL
AI 应用 → 拉取配置 → ModelCompass
AI 应用 → 模型请求 → 上游模型服务
```

因此 ModelCompass 不需要实现高并发流式转发、协议转换、Token 计量或路由故障切换，服务不可用也不会直接中断已经取得配置的模型调用。

### 4.2 API 分发与原生文件写入的边界

纯 Web 服务不能像 CC Switch 或 KeySync 那样自动修改本机第三方客户端配置。ModelCompass 的消费方必须满足至少一个条件：

- 应用自身实现 ModelCompass API 拉取逻辑。
- 应用通过后续提供的 SDK 接入。
- 外部适配器读取 ModelCompass 后，再转换并写入目标应用配置。

第一种是 MVP 的标准路径，后两种属于接入体验增强。

### 4.3 模型类型与调用协议必须分开

“多模态大模型”是模型能力分类，不决定调用端点；它仍可能使用 Chat Completions 或 Responses。相反，Embedding、Rerank、ASR、TTS 对应不同的请求结构和端点。

统一配置需要同时包含：

- `model_type`：模型用途分类。
- `protocol`：请求协议和字段语义。
- `endpoint`：相对于 API 根地址的资源路径。
- `default_params`：该模型配置的默认调用参数。

### 4.4 JSON 足够描述配置，但不能抹平协议差异

OpenAI 官方 SDK 表明，客户端公共连接字段主要是 `base_url`、`api_key`、超时、重试和默认请求头；模型调用再传入模型 ID 与请求参数。参考 [OpenAI Python SDK](https://github.com/openai/openai-python) 和 [OpenAI TypeScript SDK](https://github.com/openai/openai-node)。

ModelCompass 可以用 JSON 完整分发这些配置，但消费方仍需按协议处理：

- Chat Completions、Responses、Embedding 和 Rerank 的 JSON 请求体不同。
- ASR 上游请求通常使用 `multipart/form-data` 上传音频。
- TTS 上游可能返回二进制音频或音频事件流。

### 4.5 Rerank 需要显式标记扩展协议

OpenAI 官方 API 包含 [Embeddings](https://platform.openai.com/docs/api-reference/embeddings)、[语音转写](https://platform.openai.com/docs/api-reference/audio/createTranscription) 和 [语音合成](https://platform.openai.com/docs/api-reference/audio/createSpeech)，但没有通用 Rerank 端点。

MVP 采用 Jina、SiliconFlow 等服务常见的 `/v1/rerank` 形式，将其命名为 `jina.rerank`，避免错误宣称它是 OpenAI 官方协议。[Cohere Rerank](https://docs.cohere.com/reference/rerank-1) 等原生协议留待后续扩展。

## 5. ModelCompass 的差异化定位

ModelCompass 面向需要统一配置来源的自有应用和可改造应用，核心价值是：

- **方案复用**：多个应用引用同一 `profile_id`，共享模型、连接和默认参数的完整配置。
- **类型完整**：统一管理 LLM、多模态大模型、Embedding、Rerank、ASR、TTS。
- **接入直接**：应用通过稳定 ID 或筛选条件获取可直接构造客户端的 JSON 配置。
- **运行轻量**：不处理模型请求数据面，不引入路由、计费、消息队列或缓存集群。
- **边界清晰**：只承诺配置管理与分发，不以客户端适配数量或上游协议转换能力作为 MVP 目标。

它适合作为多个自有 AI 应用的共享配置控制面，也可以作为现有模型网关之外的配置登记与分发层。
