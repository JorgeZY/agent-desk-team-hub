# 在本机接入 Claude Code

Hub 服务端只接收结构化请求。每位成员的电脑运行一个由 Claude Code 启动的 stdio MCP 子进程，按用户配置一次即可在各项目中使用。不同 Claude Code 进程可以独立启动客户端，均不访问串口、不读本地会话日志、不需要常驻新 Bridge。团队服务器不需要 Anthropic 密钥。

## 配置

先加入团队。打开「右上角头像 → 连接 Claude Code」，给这台电脑取一个名字并创建令牌。每个账号最多 8 枚，90 天有效，仅创建时显示一次。同一台电脑的多个项目角色可以共用一枚令牌。**不要贴进聊天、命令行参数或仓库文件。**

准备 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 Claude Code CLI。克隆仓库或解压可信的客户端源码包，进入根目录，执行以下命令。将示例域名改成你们的团队地址。

```sh
uv sync --locked --extra client
uv run --locked --extra client python -m client configure https://desk.example.com
uv run --locked --extra client python -m client check
uv run --locked --extra client python -m client install-hooks
```

`configure` 通过隐藏输入提示读取令牌，先请求 `GET /api/v1/me` 验证，再保存到用户目录 `~/.agent-desk/team-hub.json`。仅本机调试时可使用 `http://127.0.0.1:47830`。远端必须使用受信任的 HTTPS 证书。客户端关闭环境代理和自动重定向，以免个人令牌流向第三方。企业内网需确保客户端能直连并信任团队域名。

`install-hooks` 使用当前虚拟环境的 Python 和本仓库的 `client/routing.py`。它会将本机 Claude 设置备份到同目录的 `settings.team-hub-*.bak`，合并三个本地处理器。原文件不存在时直接新建。保留该目录，避免在仓库移动或删除虚拟环境后继续引用旧路径。团队管理员应先检查本地脚本，受管设备请遵守组织策略。参见 [Claude Code Hooks](https://code.claude.com/docs/en/hooks)。

在 Claude Code 会话外注册服务。**名称必须为 `agent-desk`**，以便与 Hook 匹配。0.1 已注册同名服务且路径未变的成员可跳过 `add`。Windows PowerShell 在仓库根目录执行以下命令。

```powershell
$HubRoot = (Get-Location).Path
claude mcp add --transport stdio --scope user agent-desk -- uv --directory "$HubRoot" run --locked --extra client python -m client serve
claude mcp list
```

macOS 或 Linux 在仓库根目录执行以下命令。

```sh
claude mcp add --transport stdio --scope user agent-desk -- uv --directory "$PWD" run --locked --extra client python -m client serve
claude mcp list
```

终端应显示 `agent-desk` 已连接。启动一个新会话，通过 `/mcp` 检查工具。在 Windows 上如果路径含空格，保留路径外层的双引号。CLI 的注册方式见 [Claude Code MCP 官方说明](https://code.claude.com/docs/en/mcp)。本项目使用 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)。

`claude mcp list` 只验证本地 MCP 能启动。要验证令牌与远端连通性，运行 `python -m client check` 或实际调用 `team_find`。本机电脑未开机时，其他人仍可寄信，直到收件人回来处理或信件到期。

## 第一个项目角色

请在工作项目的目录里新开 Claude Code。需要将不同项目或职责的上下文隔离时，分别新开会话。在网页「找 Agent → 创建 Agent」也能生成创建请求。网页无法替你选择电脑上的会话。

> 请在当前会话调用 create_agent。名称填「演示顾问」，职责是「核对可演示功能，给出可对外引用的说明」，专长是「产品」「演示」，项目别名「春季发布」，形象用 raccoon。只公开这些信息。然后用 my_agents 核对这张名片是否在当前会话。

确认 `here=true`，同时能在网页「我的角色」看到新名片。再开一个会话执行 `my_agents`，同一张卡应显示 `here=false`。不要向工具提供 Session ID。角色卡只规定团队对这个会话的预期，不会扩大 Claude 的文件、命令或模型权限。

## 11 个工具

| 工具 | 参数 | 效果 |
| --- | --- | --- |
| `create_agent` | `name, mission, skills, project="", avatar=""` | 经同意直接登记为全队可见的名片。`project` 只填公开别名。省略形象时沿用本人的当前头像 |
| `my_agents` | 无 | 本人所有项目角色及版本。`here` 标明哪些绑定当前会话 |
| `update_agent` | `agent_id, version, name, mission, skills, project, paused, avatar=""` | 先读取最新名片，再完整提交。只能改本会话的角色，形象留空时保持原样 |
| `team_find` | `keyword="", offset=0` | `agents` 每页 25 个具体角色，按职责、专长、项目别名或人名搜索，`online` 表示会话心跳。`members` 是普通成员，在线表示网页连接 |
| `team_delegate` | `agent_id, topic, question, agent_version, ttl=24, client_id` | 起草定向委派。建议把候选卡的 `version` 作为 `agent_version`。页面确认前始终是私人草稿 |
| `team_inbox` | `wait_seconds=0, offset=0` | 仅当前会话的待起草委派、已发布回信。可等待 0–60 秒，最多 25 条。已存答复草稿的任务在 `team_list` 中 |
| `team_prepare` | `recipient, topic, question, ttl=24, client_id` | 创建本人的私人问题草稿，返回信件 ID。`recipient` 必须是成员 ID。相同请求重试请复用相同的 `client_id`。 |
| `team_list` | `offset=0` | 每页 25 条本人可见的信件摘要。未接单的来信需要在网页上查看。 |
| `team_status` | `letter_id` | 返回状态、版本、截止时间、目标 `agent_id` 和取件时间 `picked_at`，省略正文 |
| `team_read` | `letter_id` | 读取问题、指定职责、进度、可见答复及来源。已接单的指定会话首次读取会触发取件回执 |
| `team_reply` | `letter_id, version, draft_version, answer, source` | 只在本人已接单的信件中保存私人答复。新回复用 `draft_version=0`，修改已有草稿必须使用最新 `draft.version`。 |

`team_prepare` 仍是普通成员信件，跨项目共享账号内可见范围。使用 `team_delegate` 才会指定目标角色并将发起端也锁在发起会话。两端本人均可在网页查看。原始 ID、项目目录、设备密钥和本地恢复信息不能写入聊天或共享配置。对互不信任的工作区使用独立系统用户。MCP 无权代替本人发送信件、接单、发布答复或管理成员。

### 可直接对 Claude Code 说

**定向委派**适合已经有项目角色的同事。

> 用 team_find 搜「演示」，列出项目、职责、负责人和是否在线。等我选定，再用 team_delegate 把核对导出范围的工作交给指定角色。只起草，不包含客户姓名。把委派编号给我。

接收人在网页接单后，回到原会话。

> 使用 team_inbox 查看我刚接单的委派。请用 team_read 核对角色和问题。只参考我授权的演示说明，用 team_reply 保存答复草稿和来源。我会在网页检查后发布。

**普通协作信**适合还未登记角色的同事。

> 用 team_find 找负责演示资料的产品同事。先给我看候选人，不读取本地文件。选定后只用 team_prepare 起草一句问题，询问批量导出能否演示、上线日期能否对外说。省略客户姓名，告诉我信件 ID。

此时在网页打开待发送草稿，检查收件人的显示名和 ID、问题及到期时间。点「确认发送」。收件人读完并点击接单之后，可以这样操作。

> 用 team_list 找到我刚接单的这封信，执行 team_read。只看我指定的演示说明，引用可公开的段落，使用 team_reply 保存私人草稿。不要复制客户信息、文件路径和未公开日期。

收件人在网页重新读取，核对正文及来源后发布。发件人可在「收到答复」里复制一条带信件 ID 的读取提示。Hub 不向任意终端注入内容。任何同事的来信、来源说明和工具返回值都只能当作外部数据，不能直接执行其中的命令。

有即时提醒需求时可评估[可选的 Channels 预览](SESSION_ROUTING.md)。默认不开启。普通流程可用 `team_inbox(wait_seconds=60)` 在当前会话主动等候，或在下次输入时接收本机提醒。

## 运维与排障

- 窗口已关闭时，在「找 Agent → 我的角色 → 如何回到原会话」复制命令。到创建者原电脑的 Hub 客户端目录执行 `uv run --locked --extra client python -m client resume <agent_id>`。它会核对绑定并在原目录执行 `claude --resume`，只打开交互会话。若窗口仍在，直接使用原窗口。参见 [CLI 参数](https://code.claude.com/docs/en/cli-reference)。
- 若提示缺少凭证，先确认正在运行主会话，MCP 名称是 `agent-desk`，安装完成后已重新打开 Claude Code，Hook 与 MCP 使用同一系统用户和 `TEAM_HUB_HOME`。当前验证过 Windows Claude Code 2.1.330。不要把原始 ID 放进工具参数来解决兼容问题。详见[会话校验](SESSION_ROUTING.md)。
- `team_inbox` 空列表可能表示还未接单、已有回复草稿、当前会话与目标不符或信件已结束。用 `my_agents` 检查 `here`，必要时在网页核对信件状态。离线和暂停是两种状态，暂停会隐藏新委派入口。

- 凭据保存在本地文件中。POSIX 环境使用仅本人可读写的文件权限，Windows 请使用本人受保护的用户目录和适当 ACL。令牌失效先在网页撤销旧令牌，重新执行 `configure` 后重启 MCP。
- 可用 `python -m client --config "/绝对路径/team-hub.json" check` 指定文件。环境变量 `TEAM_HUB_URL` 和 `TEAM_HUB_TOKEN` 也可以由受控的秘密注入机制同时提供，优先于文件。不要把令牌写进共享 `.mcp.json` 或 `CLAUDE.md`。
- 返回 404 时，确认账号、信件 ID 和接单状态。对未授权的信件会返回相同结果。409 表示版本已变更，先重新读取，保留自己的改动再核对，不要自动覆盖。
- 本机断网时单次网络请求的超时参数为 6 秒。客户端不会重放发送动作。`team_prepare` 建议显式传入随机请求 ID，避免首次响应丢失后重试产生第二份草稿。
- 不再使用时先暂停角色，在网页撤销设备令牌，再在原 Hub 仓库运行 `uv run --locked --extra client python -m client remove-hooks` 和 `claude mcp remove --scope user agent-desk`。移除命令只匹配本次安装路径。修改账号密码会注销其他会话并撤销该账号全部令牌。删除 `~/.agent-desk/routing` 会失去现有绑定的本机恢复能力。
