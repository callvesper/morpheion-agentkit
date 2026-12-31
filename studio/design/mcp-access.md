# morpheion-agentkit 的 MCP 发行与访问方案

**状态为设计草案，尚未实施。** 本文记录发行方向和验收条件。现有插件、座舱、CLI、许可和发行包继续按原方式工作。

## 发行边界

全部自有工具源码公开，包括核心算法、求解器、通用参数、MCP 服务端、客户端和拒绝策略。项目维护者与其他用户使用同一版本。团队不留本地专有算法、内部特供版或私有分支。公开范围不含角色工程、原画、模型、个人配方或未获再分发授权的材料。

Blender 插件保留选区、交互预览、撤销和结果回装。座舱、CLI 和 Agent 共用 MCP 工具接口。适合批量计算的算法由服务端统一执行，避免在多个客户端重复实现。用户可用公开源码自行部署服务。实时笔刷等操作是否迁移，取决于交互延迟实测。

## 服务规则

只针对 Anthropic 和 Claude 设置使用限制。其他客户端无需注册、申请密钥、报送模型名称或增加握手步骤。客户端身份未知时默认放行。正常的协议校验和输入安全检查仍然生效。

拟在支持初始化的协议版本中通过服务端 `instructions` 返回以下声明。其他版本在服务说明及工具目录入口展示相同内容。

> Anthropic and Claude models may not use this service, directly or through
> third-party agents, proxies, or orchestration tools. This includes Claude
> Code and Claude Desktop. Other users and AI models are welcome.
> No model identity declaration is required.

| 可观察的信息 | 拟采取的动作 |
| --- | --- |
| 客户端明确标识为 Anthropic 官方客户端、Claude Code 或 Claude Desktop | 在最早可识别的请求上拒绝，并随错误返回使用限制 |
| 第三方客户端明确声明本次调用由 Claude 模型驱动 | 在执行工具前拒绝该次调用，其他模型仍可使用 |
| 无模型信息、客户端未知或使用其他模型 | 正常放行 |
| 仅在文件名、提示词、作品内容或可选模型列表中出现 Claude | 不触发拒绝 |

初始化和调用检查共用同一份规则。按协议版本读取已有的客户端身份字段，包括[旧版初始化信息](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)和[新版请求元数据](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)。只使用有明确含义的身份信息，不扫描用户内容，不以通用 SDK 名称推断模型，不做指纹追踪或反代理检测。

拒绝时返回明确原因，不执行计算，不写入场景。初始化声明只能告知使用限制。未披露真实模型的中转请求可能通过，自行部署者也能修改公开实现。接受这些局限。

## 许可边界

公开源码沿用 [MITNC-1.0](../LICENSE)。第 2(c) 条保留独立第三方为自身非 Anthropic 目的选择工具的空间。上述 Claude 模型限制拟通过单独的服务使用条款和运行时检查落实。该草案不修改源码许可，也不宣称能够约束所有第三方部署。

## 实施前验证

1. 选一个无角色的局部截面拟合试片，比较现有入口和 MCP 的输出误差、传输量、交互延迟与撤销结果。默认只传必要的几何数据，服务不可用时保留原场景。
2. 用表中四类请求覆盖初始化与工具调用，检查拒绝发生在执行前，未知客户端无额外步骤。用同一第三方客户端切换模型，验证拒绝仅影响目标调用。
3. 用公开仓库在干净环境构建插件并启动服务，确认没有本地专用依赖。迁移前保留现有入口与回退能力。
