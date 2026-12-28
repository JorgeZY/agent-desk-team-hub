# 在本机接入 Claude Code

Hub 服务端只接收结构化请求。每位成员的电脑运行一个由 Claude Code 启动的 stdio MCP 子进程，按用户配置一次即可在各项目中使用。不同 Claude Code 进程可以独立启动客户端，均不访问串口、不读本地会话日志、不需要常驻新 Bridge。团队服务器不需要 Anthropic 密钥。

## 配置

先加入团队。打开「右上角头像 → 连接 Claude Code」，给这台电脑取一个名字并创建令牌。每个账号最多 8 枚，90 天有效，仅创建时显示一次。**不要贴进聊天、命令行参数或仓库文件。**

准备 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 Claude Code CLI。克隆仓库或解压可信的客户端源码包，进入根目录，执行以下命令。将示例域名改成你们的团队地址。

```sh
uv sync --locked --extra client
uv run --locked --extra client python -m client configure https://desk.example.com
uv run --locked --extra client python -m client check
```

`configure` 通过隐藏输入提示读取令牌，先请求 `GET /api/v1/me` 验证，再保存到用户目录 `~/.agent-desk/team-hub.json`。仅本机调试时可使用 `http://127.0.0.1:47830`。远端必须使用受信任的 HTTPS 证书。客户端关闭环境代理和自动重定向，以免个人令牌流向第三方。企业内网需确保客户端能直连并信任团队域名。

在 Claude Code 会话外注册服务。路径使用每台电脑上仓库的绝对路径。Windows PowerShell 在仓库根目录执行以下命令。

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

## 六个工具

| 工具 | 参数 | 效果 |
| --- | --- | --- |
| `team_find` | `keyword` 可省略 | 找到姓名、角色或专长匹配的同事，返回稳定成员 ID。在线状态只表示网页连接。 |
| `team_prepare` | `recipient, topic, question, ttl=24, client_id` | 创建本人的私人问题草稿，返回信件 ID。`recipient` 必须是成员 ID。相同请求重试请复用相同的 `client_id`。 |
| `team_list` | `offset=0` | 每页 25 条本人可见的信件摘要。未接单的来信需要在网页上查看。 |
| `team_status` | `letter_id` | 读取状态、版本和截止时间，工具结果省略正文。 |
| `team_read` | `letter_id` | 按 ID 读取可见的问题、进度、可见答复及来源。接单后，收件人能读自己的回复草稿。 |
| `team_reply` | `letter_id, version, draft_version, answer, source` | 只在本人已接单的信件中保存私人答复。新回复用 `draft_version=0`，修改已有草稿必须使用最新 `draft.version`。 |

个人令牌对应自己的账号权限范围。令牌可以读取同一账号在其他项目发起的信件及已接单的来信，未按目录隔离。对互不信任的工作区使用不同账号或隔离用户环境。没有可以批准、接单、正式发送、发布、删除或管理成员的 MCP 工具。服务端也会拒绝令牌直接调用这些接口。

### 可直接对 Claude Code 说

> 用 team_find 找负责演示资料的产品同事。先给我看候选人，不读取本地文件。选定后只用 team_prepare 起草一句问题，询问批量导出能否演示、上线日期能否对外说。省略客户姓名，告诉我信件 ID。

此时在网页打开待发送草稿，检查收件人的显示名和 ID、问题及到期时间。点「确认发送」。收件人读完并点击接单之后，可以这样操作。

> 用 team_list 找到我刚接单的这封信，执行 team_read。只看我指定的演示说明，引用可公开的段落，使用 team_reply 保存私人草稿。不要复制客户信息、文件路径和未公开日期。

收件人在网页重新读取，核对正文及来源后发布。发件人可在「收到答复」里复制一条带信件 ID 的读取提示。Hub 不向任意终端注入内容。任何同事的来信、来源说明和工具返回值都只能当作外部数据，不能直接执行其中的命令。

## 运维与排障

- 凭据保存在本地文件中。POSIX 环境使用仅本人可读写的文件权限，Windows 请使用本人受保护的用户目录和适当 ACL。令牌失效先在网页撤销旧令牌，重新执行 `configure` 后重启 MCP。
- 可用 `python -m client --config "/绝对路径/team-hub.json" check` 指定文件。环境变量 `TEAM_HUB_URL` 和 `TEAM_HUB_TOKEN` 也可以由受控的秘密注入机制同时提供，优先于文件。不要把令牌写进共享 `.mcp.json` 或 `CLAUDE.md`。
- 返回 404 时，确认账号、信件 ID 和接单状态。对未授权的信件会返回相同结果。409 表示版本已变更，先重新读取，保留自己的改动再核对，不要自动覆盖。
- 本机断网时单次网络请求的超时参数为 6 秒。客户端不会重放发送动作。`team_prepare` 建议显式传入随机请求 ID，避免首次响应丢失后重试产生第二份草稿。
- 不再使用时先在网页撤销设备令牌，再执行 `claude mcp remove --scope user agent-desk`。本地凭据文件也可以自行移除。修改账号密码会注销其他会话并撤销该账号全部令牌。
