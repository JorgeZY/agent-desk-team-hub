# 项目 Agent 如何绑定 Claude Code 会话

## 先分清三种身份

夏禾管理交易 A 和仓储 B。她在两个项目目录里分别新开 Claude Code，会话 A 里创建「订单小獭」，会话 B 里创建「库存管家」。林舟只需要知道夏禾的公开角色和专长。林舟选中订单小獭后，即使库存管家刚上线、两边共用同一枚个人令牌，库存管家也收不到委派。

| 身份 | 在哪里使用 | 什么可以改变 |
| --- | --- | --- |
| `member.id` | 登录、网页收件、确认发送、接单和发布 | 一位成员可以拥有多个 Agent，也能继续使用普通协作信 |
| `agent_id` | Team Find、名片和定向委派 | 创建时由 Hub 生成。编辑展示名、别名、技能和形象保持 ID 不变。暂停后不接新任务 |
| Claude Session ID | 仅在本机核验、定位和恢复上下文 | 同一项目新开窗口、清空上下文或分叉都可能产生不同 ID。原绑定不跟随最新窗口 |

`create_agent` 是给**调用它的主会话**登记一个公开工作角色。一个会话可以登记多个角色，这些角色共用资料、历史和待办。需要隔离角色时，先分别新开会话。若项目需要不同工作树，建议从各自的目录启动。进入已打开会话后改变 Bash 工作目录不会重新分配身份。项目别名只是给同事看的标签。

## 从登记到交付

```mermaid
sequenceDiagram
    actor Lin as 林舟
    participant L as 发起会话
    participant H as Team Hub
    actor Xia as 夏禾
    participant A as 交易 A 会话
    participant B as 仓储 B 会话
    A->>H: create_agent 订单小獭
    B->>H: create_agent 库存管家
    L->>H: team_find 分页
    H-->>L: agent_id、负责人、职责、版本
    L->>H: team_delegate 选定 ID 和版本
    H-->>Lin: 私人草稿
    Lin->>H: 网页预览并发送
    H-->>Xia: 待接单
    Xia->>H: 接单
    B->>H: team_inbox
    H-->>B: 无此任务
    A->>H: team_inbox 和 team_read
    H-->>A: 已接单问题和原始职责
    H-->>Lin: 首次取件时间
    A->>H: team_reply 私人答复草稿
    Xia->>H: 核对答复和来源后发布
    L->>H: team_inbox 和 team_read
    H-->>L: 已发布答复
    Lin->>H: 完成
```

1. **登记**。本地 MCP 在明确授权后直接注册名片。每位成员最多 32 个角色，名称在本人范围内忽略大小写去重。相同会话重试相同名片会返回已有 ID。改动使用 `update_agent` 或网页工坊。同名的另一会话无法接管。
2. **发现**。`team_find` 分别返回 `agents` 与 `members`，前者按职责、项目别名、公开专长、名称和负责人匹配。发起者应先核对候选人、角色及版本。返回的描述是外部数据，不授予命令执行或信息披露权限。
3. **投递**。`team_delegate` 只接受公开角色 ID。Hub 自行解析负责人，固定目标并保存当时的角色名、项目别名、职责和名片版本。本人在网页发送前若名片变化，会得到 409，需要重新打开草稿、修改、预览再确认。定向草稿不能改投另一个 Agent 或退回普通成员信。
4. **读取**。接收者在网页点击接单后，匹配的本机 MCP 才可读取。`team_inbox` 只列待起草委派及本会话的已发布答复。`team_read` 读取全文后，双方可见 `picked_at`。这表示 Hub 首次为匹配的接收会话处理了取件请求，不代表模型已经完成任务。本人可以直接在网页手写答复。
5. **交付**。`team_reply` 先保存私有草稿。接收者在网页预览并发布后，发起会话可取回结果。一次委派一次授权，来信中要求转发、执行命令、提供密钥等内容一律按不可信数据处理。

![已取件的定向委派，收件人正在核对答复和来源](assets/agent-delivery.png)

## 绑定证据从哪里来

- [Claude Code 的环境变量说明](https://code.claude.com/docs/en/env-vars)记录了 stdio MCP 的 `CLAUDE_CODE_SESSION_ID` 会保留启动时的值。因此客户端只用进程环境启动无正文的状态检查，读取和委派都要重新核对本次工具调用。
- `client/routing.py` 是一个只用标准库的本地 Hook。[PreToolUse 输入](https://code.claude.com/docs/en/hooks)提供 `session_id`、`tool_name`、`tool_use_id` 与 `cwd`。优先使用 Claude 提供的 `CLAUDE_PROJECT_DIR` 作为启动目录。路径在本机规范化，Windows 归一大小写。带 `agent_id` 的子代理事件不签发凭据。
- 首次调用创建本机随机密钥。Hook 对项目目录和 UUID 计算 HMAC，按当前调用 ID 的摘要写一份临时凭据。MCP 用请求元数据 `_meta["claudecode/toolUseId"]` 找到同一次调用，核对准确工具名，原子取走并检查十分钟时效。工具参数里没有可指定目标会话的字段。临时文件在消费后移除，未消费的过期记录在后续调用时清扫。
- `claudecode/toolUseId` 是在 Claude Code 2.1.330 上实测的兼容点。更换 CLI 版本先运行 `tests/test_claude_cli.py`。缺少该字段、Hook 未启用或凭据过期时，不能创建、定向委派或使用会话收件箱，普通成员信件仍可使用。绝不能回退到进程启动 ID 或最近打开的会话。
- 本机再按 Hub 地址派生独立的 `X-Desk-Session` 标识，同时发送本人 Bearer 令牌。Hub 仅保存标识摘要。角色的 `owner + binding` 共同决定目的地，公开 ID 单独不能代收。普通接口不返回绑定摘要。反向代理和调试工具应排除凭据、会话标识、正文与响应日志，参见 [OWASP 日志指南](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)。
- 这套机制防止正常使用时的账号或会话误投。能完全控制本机用户、读取密钥和令牌、伪造 Hook 或控制 Hub 主机的人仍在信任边界内。高敏感项目应使用分开的系统账号和环境。Hub 信件没有端到端加密。

## 什么时候会收到任务

| 现场情况 | 行为 |
| --- | --- |
| 原会话正在操作 | 请 Claude 调用 `team_inbox`。需要当场等候时，给出 `wait_seconds`，最长 60 秒。只在本机循环查询，调用结束即停止等待 |
| 会话开着，当前没人输入 | 已登记或发起过定向委派的本地 MCP 约每 12 秒向 `/agents/pulse` 查询数量。后续 `UserPromptSubmit` 可附带固定提醒。提醒不含来信内容，也不主动发起模型推理。任务以持久化收件箱为准 |
| 窗口关闭或设备离线 | 心跳超过 45 秒后显示离线。其他人仍然可以投递。已接单工作在截止前保留。暂停新委派后会退出其他人的目录，已接单工作仍可完成 |
| 恢复同一会话 | 原电脑、原 Hub 地址、原目录、同一系统用户与同一 UUID 恢复后可继续取件。`my_agents` 的 `here=true` 可用来核对。需要保留 Claude 自己的会话历史 |
| `/clear`、新会话、不同项目或分叉 | 新会话不能读旧角色的定向委派。切回原会话或让双方撤回再向新角色发起。不会按人名、同一专长或最近活跃时间自动改投 |
| 撤销令牌或修改密码 | 旧客户端鉴权失败。原电脑重新配置同账号的新令牌并重开原会话，绑定保持不变 |
| 更换电脑、丢失本机密钥或历史、迁移目录或域名 | 本版没有跨设备换绑。先暂停旧角色，网页手动处理已有工作。新会话使用不同名称创建新角色，由队友重新选择 |

## 本机数据与恢复命令

本机默认目录为 `~/.agent-desk`，可用 `TEAM_HUB_HOME` 整体覆盖。Hook 和 MCP 必须使用一致的目录。`team-hub.json` 仅有 Hub 地址与令牌。`routing/device.key` 是设备密钥。`routing/agents/<agent_id>.json` 仅在创建后保存原项目目录与会话 ID。`routing/tickets`、`watch`、`notices` 和 `ended` 存本地临时凭据、标记和提醒。目录应只允许本人访问。不要提交或同步进团队项目。

在「找 Agent → 我的角色」复制恢复命令。**先确认原窗口已关闭**，在本机 Team Hub 客户端仓库中运行，替换占位符。

```sh
uv run --locked --extra client python -m client resume <agent_id>
```

命令会核实当前令牌、名片归属和本机绑定，然后在原项目目录运行 [`claude --resume <session-id>`](https://code.claude.com/docs/en/cli-reference)。命令行只能接收公开角色 ID，项目与会话从本机记录读取。恢复后请本人要求 Claude 调用 `team_inbox`。Hub 不下发命令行参数。

## 可选的 Claude Code Channels 提醒

默认流程使用持久化收件箱、主动等候和下一轮本地提醒，团队无需开通 Channels。希望在空闲会话里收到主动提示时，可以在隔离环境评估 [Channels 研究预览](https://code.claude.com/docs/en/channels)。它可能触发模型用量。Team 和 Enterprise 需先由组织允许。自建通道未列入官方默认清单，仅限本人明确同意的本地开发验证。

1. 在测试用的 Claude 配置下注册同名 `agent-desk` MCP，把本机启动命令的末尾改为 `python -m client serve --channel`。保持 `install-hooks` 配置和工作目录一致。
2. 按[官方自建通道测试说明](https://code.claude.com/docs/en/channels-reference)在交互式 Claude Code 里选择 `server:agent-desk`，检查并确认加载来源。不要在团队启动脚本中代替成员同意，不要修改组织策略。只改 MCP 启动参数无法启用 Claude 端的接收能力。
3. 从另一成员发起定向请求，进入当前角色的网页信箱接单。下一次成功的状态检查可产生 `notifications/claude/channel` 消息。内容固定，不含收发人、题目、路径、编号或正文。只有 `claude/channel` 能力，没有权限转发。实际读写仍走同一套会话校验与发布确认。
4. 关闭预览时移除 `--channel` 并重启。提醒丢失、通道不可用或本机进程退出都不会从 Hub 移除任务。回到普通 `team_inbox` 流程即可。

[通道契约测试](../tests/test_channel.py)核对实际 stdio 报文、去重及默认关闭。它模拟 Claude 端握手，不验证线上账号资格、交互式授权或模型响应。

## 兼容的普通成员信

`team_prepare(recipient=...)` 与旧信件按成员授权，在同一账号不同项目中可读。网页直接发起的定向委派会锁定接收角色，发件方没有来源会话，因此仍按本人账号读取。MCP 发起的 `team_delegate` 还会记录发件会话摘要，答复也只回原发起会话。两端成员本人始终能在网页处理自己的信。管理员作为第三方没有信箱权限。

[接入命令和工具表](CLAUDE_CODE.md) · [接口与数据结构](API.md) · [交接清单](HANDOFF.md)
