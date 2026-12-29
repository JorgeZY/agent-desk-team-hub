# TeamHub 0.10 的 HTTP 与数据边界

API 前缀为 `/api/v1`，机器可读定义见 `/api/openapi.json`，探活使用 `GET /healthz`。Hub 是单 worker 的 FastAPI 服务。一个团队使用一个本地 SQLite WAL 卷。API 负责账号、路由、投递与版本一致性，不调用模型、不访问个人文件和串口。WebSocket 只是刷新通知。

## 身份

| 调用方 | 如何识别 | 能力 |
| --- | --- | --- |
| 网页 | `desk_session` Cookie，7 天、HttpOnly、SameSite=Strict，固定 HTTPS 源加 Secure | 账号、成员、邀请、设备授权。仅本人参与的插件任务进度和公开角色资料。旧信件沿用旧流程 |
| Claude Code 插件 | `Authorization: Bearer plug_…`，90 天，项目请求另带 `X-Desk-Session` | 浏览目录、管理当前会话角色、查收信封、按路由投递已确认的操作 |
| 小屏 Bridge | `Authorization: Bearer screen_…`，独立 90 天授权，关联同一份插件连接 | 仅 `GET /desk`。只能查看本人的待办和另行授权的标题、进度、对方姓名、角色与公开介绍。无法查看问题正文、答复、完整名片或做决定 |
| 兼容客户端 | `Authorization: Bearer desk_…`，部分旧操作另带会话凭证 | 仅旧协作流程。不能作为插件或小屏使用 |

会话凭证为 64 个小写十六进制字符，派生规则见[会话路由](SESSION_ROUTING.md)。有 Authorization 时不回退到网页 Cookie。写请求要求 `X-Desk: 1`，有正文时使用 `application/json`，上限 32768 字节。网页同源，WebSocket 使用 Origin 与浏览器 Cookie。禁止把凭据放在 URL、日志、模型参数或 Hook 输出中。

## 账户、成员与邀请

下表路径均省略 `/api/v1`。成员 ID、信件 ID、凭据 ID 均为 32 个小写十六进制字符。时间使用 UTC Unix 秒。

| 方法与路径 | 说明 |
| --- | --- |
| `GET /setup` | `{first,me}`。未登录时 `me=null`，不会返回建镇码 |
| `POST /join` | 提交 `code,handle,password` 和完整资料。第一个账号需要建镇码，之后必须使用单次邀请。成功写浏览器会话 |
| `POST /login`、`POST /logout` | 登录名和密码换取 Cookie，或注销当前会话 |
| `POST /password` | `current,password`，成功后旧会话和个人令牌全部失效，当前浏览器获得新会话 |
| `GET /me`、`PUT /me` | 读取本人资料，更新需要 `version,name,avatar`。个人令牌只能读取公开字段 |
| `GET /members?q=小林` | `{self,members}`。按显示名搜索。浏览器可看到停用成员以解释旧记录。找项目、Agent 或专长用 `/agents` |
| `GET /tokens`、`POST /tokens`、`DELETE /tokens/{id}` | 列出个人连接及 scope、parent、seen。仅旧版创建用 `{"label":"办公电脑"}`。明文只在创建响应返回一次 |
| `GET /invites`、`POST /invites`、`DELETE /invites/{id}` | 管理员创建 `{"count":14}`。一次 1–20 份，同时最多 50 份待用邀请，有效期 7 天 |
| `POST /members/{id}/disable` | 管理员停用普通成员，撤销会话和令牌，取消尚未寄出、待确认或已确认处理的信件 |

`GET /assets/companions.js`、`/assets/avatar.mjs` 和 `/assets/looks.mjs` 分别提供公开伙伴模板、头像编解码器与造型目录。目录使用市场包内的 `plugins/desk/lib/looks.json`，Hub 只输出这些公开数据。不会开放插件本地文件加载器、个人配置或其他插件脚本。

资料示例为 `{"name":"小林","avatar":"raccoon"}`。登录名 2–32 位，字母或数字开头，可含 `_.-`，不区分大小写。显示名最多 20 字。浏览器和原生插件看到的成员公开字段只含 `id,name,avatar,active,version`。旧账号中的个人标签留给兼容客户端。项目、职责和专长归 Agent。参见[像素规范](AVATAR.md)。

资料与 Agent 的 `avatar` 都是字符串。0.10.0 兼容 6 个动物名和 256 位小写十六进制图案，新增 `look1-` 加 9 位造型索引，以及 1024 或 4096 位的像素网格。自选调色板追加 `~` 和 1 至 63 组六位小写 RGB。整个字段最多 4475 字符。下标越界、尺寸错误或空白图会返回 422。文件、嵌套的造型 JSON 和外部图片地址不属于 HTTP 请求格式。

## 配对、凭据与硬件

| 方法与路径 | 行为 |
| --- | --- |
| `GET /plugin/marketplace.zip` | 仅已登录浏览器，返回由 [文件白名单](../hub/marketplace.py) 生成的个人插件市场包，内容相同且不含账号、密钥、服务端源码和数据库 |
| `POST /pair/start` | 无需登录，返回 `{code,claim,expires}`。8 位码交本人，随机 claim 留在插件，5 分钟有效。Hub 只存两者摘要 |
| `POST /pair/approve` | 登录网页用 `{"code":"ABCD2345","with_desk":true,"with_topics":true}` 确认。两项授权默认关闭，显示问题详情要求先连接设备。只能认领一次，领取前注销浏览器会撤销待配对记录 |
| `POST /pair/claim` | 插件提交 `{"claim":"…"}`，未确认返回 `{"pending":true}`。确认后一次性返回 `token,member,connection`，勾选才含 `screen` |
| `DELETE /plugin/connection` | 由本机带路由插件凭据撤销自身。网页也可在 `DELETE /tokens/{id}` 断开。撤销父连接同时撤销小屏，可单独撤销小屏 |
| `PUT /tokens/{id}/topics` | 仅本人网页可对自己的只读设备凭据提交 `{"enabled":true}` 或 `{"enabled":false}`。撤销凭据会级联移除授权 |
| `GET /desk` | 基础摘要 `{"team":{"v":1,"owner":{…},"pending":3,"slots":[…]}}`。旧设备和兼容网页最多 2048 字节、三项待办。只读凭据读取时更新 `seen` |
| `POST /plugin/desk` | 仅带原会话证明的插件可提交 `{"stream":"16位小写十六进制"}`。校验本人同一连接下的有效小屏、详情开关和投影。仅返回最近 6 条来信中的可操作子集 `items[]`，字段 `id,agent,key,version,stage,expires`。不返回标题、正文、姓名或草稿 |
| `PUT /plugin/avatar` | 本人插件确认后提交 `avatar,version`，只修改自己的头像并递增资料版本，返回 `name,avatar,version`。不会修改 Agent |

已单独授权的 `screen_` 凭据发送 `X-Desk-Feed: 2` 才获得 `team.feed`。默认整个响应不超过 12288 字节。`in` 和 `out` 各取最近变更的 6 条已发问题，保留终态，排除草稿。行字段为 `key,peer,agent,avatar,topic,stage`。`peer` 对收到的问题是提问人，对发出的问题是接收人。`agent` 保留提问当时的角色名。同时带 `X-Desk-Details: 1` 时，每行可带 `mission`，取自提问时的公开职责，最多 240 字，此时整个响应不超过 24576 字节。缺少介绍时省略。两个请求头都不授予权限。`stage` 为 `open,accepted,working,replied,done,declined,cancelled,expired` 之一，`working` 由 `accepted` 加 `picked_at` 推导。`stream,notice,key` 为只用于显示和去重的标记，不可用于查询信件。字段验证、降级和通知逻辑见[硬件协议](AGENT_DESK.md)。

### 来访者形象

只读 `screen_` 凭据另带 `X-Desk-Portraits: 1` 后，指定了 Agent 的摘要和问题行可带以下字段。单独发送这个请求头不会开启标题、介绍或提醒。未协商时沿用原字段与字节上限。

| 字段 | 收到的问题 | 发出的问题 |
| --- | --- | --- |
| `peer` | 发起账号的当前显示名 | 目标 Agent 所属账号的当前显示名 |
| `peer_avatar` | 发出时的个人形象或本人指定的送信 Agent 形象 | 目标 Agent 所属成员的当前个人形象 |
| `peer_agent` | 仅指定 Agent 送信时出现，取发出时的名字 | 不返回 |
| `agent`、`avatar` | 被问的 Agent 名字和形象 | 被问的 Agent 名字和形象 |

仅在 `/desk` 投影时，Hub 将高精度头像转换为小屏图案。`owner`、`slots` 和 `feed` 中的形象值始终为预设键或 256 位小写十六进制网格。`slots` 中的人名和角色名最多 10 字，`feed` 最多 20 字。无快照的旧问题沿用现有个人和目标名片。未指定 Agent 的历史信件仍为单头像。协商形象时响应上限为摘要 4096 字节，含列表 32768 字节。

`GET /api/v1/personal` 属于个人电脑上的 **Bridge**，与 Hub 分开监听。详见[硬件接入](AGENT_DESK.md)。

## 名片与路由

| 方法与路径 | 行为 |
| --- | --- |
| `GET /agents` | `{self,agents}`。兼容 `q` 与 `mine=true`。插件先读公开名片，在本机按名称、专长、项目、职责和 ID 匹配，不上传查找词。`here` 表示本人当前路由，`plugin_ready` 表示可以接插件委派 |
| `POST /agents` | 需要会话。`name` 长度 1–20，`mission` 长度 1–240，`skills` 1–8 项，每项最多 16 字。`project` 为可选公开别名，最多 32 字。原生插件默认生成独立的随机像素形象，其他客户端省略 `avatar` 时由 Hub 随机选择预设。每人最多 32 个角色 |
| `PUT /agents/{id}` | 完整公开字段加 `version,paused`。插件角色仅限原会话的插件管理。旧角色从原会话用插件确认更新后保留绑定并升级 |
| `POST /agents/pulse` | 续约当前路由对应的角色 45 秒，返回 `bound,pending`，有待办时含去重用 `stamp`。不会上传本机快照 |
| `GET /plugin/inbox?offset=0&view=pending` | 默认列出当前路由的待确认、已确认处理和已收到回复的任务。可用 `view=progress` 查本会话收发进度和已结束记录。每页最多 25，返回 `items,more`，每条有 `direction=sent/received`。列表无正文，接收方从未确认的信封无标题 |
| `POST /plugin/watch` | 交互式主会话的只读增量查询。使用独立的每账号每分钟 240 次限额，不消耗写操作额度。需要插件令牌和原会话凭证 |
| `GET /plugin/{id}/envelope` | 查看版本、对方、角色、状态和允许的动作，无正文。发起人可查进度 |

`agents.binding` 和 `letter_routes.origin` 分别绑定角色和发起方。`plugin_agents`、`plugin_mail` 将两个版本的路由分开。`members.agent` 是历史字段，无法作为委派目标。

### 提醒检查点

首次发送 `{}`，后续提交 `{"cursor":"上次返回值"}`。返回 `{"active":true,"cursor":"…","notices":{"received":1,"answered":2}}`。空通知为 `{}`。`active` 表示仍有可接收新问题的角色、等待处理的问题或等待对方完成的答复。即使 `active=false` 也应先处理最后一批通知。客户端仅处理固定枚举及正整数计数。

| 方向 | 计数字段 |
| --- | --- |
| 我问的 | `answered` 收到答复，`declined` 被婉拒，`outgoing_expired` 已过期，`closed` 因成员停用而关闭 |
| 问我的 | `received` 新问题，`completed` 对方已标记完成，`withdrawn` 已撤回或成员停用，`incoming_expired` 已过期 |

检查点只引用本路由已发出的信件 ID 和版本，不返回全团队顺序号。空信箱从 `"0"` 开始。首次无检查点或备份还原后检查点失效，仅统计仍需查收的新问题与答复。后续查询只统计检查点之后每封信的最新状态，跳过自己刚执行的动作。历史表顺序解决同一秒内的多次变化。没有标题、姓名、项目、内容、来源、真实 Session ID 或会话证明，不写 `picked_at`、不续约、不改变问答版本。权限与手动查询进度相同，既不依赖设备授权，也不受小屏最近 6 条的限制。

## 确认后的投递

预览和 10 位确认码只存在于个人电脑。Hub 验证范围、版本和状态。它信任配对客户端已经完成本地确认。一个操作对应一个数据库写事务。以下正文中的 ID 应使用完整 32 位值，版本须以实际响应为准。

| 阶段 | 方法与正文 | 结果 |
| --- | --- | --- |
| 发出 | `POST /plugin/send`，`{"agent_id":"…","agent_version":1,"topic":"分页规则","question":"如何判断最后一页？","ttl":24,"client_id":"…"}` | 同一事务创建、发布，`open`，通常版本 2。禁止改投普通成员 |
| 我来处理 | `POST /plugin/{id}/decide`，`{"action":"accept","version":2}` | `accepted`，版本 3。目标角色的原会话才可读正文 |
| 取件 | `POST /letters/{id}/read` | 返回完整任务。首次接收会话取件写入 `picked_at`，不改变版本。重复读取保持同一回执 |
| 回复 | `POST /plugin/{id}/reply`，`{"answer":"…","source":"…","version":3,"draft_version":0}` | 要求已取件。在同一事务发布并清理中间记录，`replied`，版本 4 |
| 完成 | 发起会话使用 `POST /plugin/{id}/decide`，`{"action":"done","version":4}` | `done`。`decline` 供接收方婉拒，`cancel` 供发起方撤回，两者限 open 或 accepted |

从触屏发起的 `accept` 与 `reply` 请求另带 `stream`，在写事务内复核当前投影、角色、版本、暂停和过期状态。其他带 `stream` 的决定一律拒绝。旧客户端原会话操作可省略该字段。`screen_` 凭据没有写权限。发起、审核、排队和关闭本机预览不产生公开草稿。设备只向 Bridge 发送短期凭证，协议见 [Agent Desk](AGENT_DESK.md)。

`POST /plugin/send` 默认用本人头像。若用 Agent 送信，在同一请求中同时给出 `from_agent_id` 和 `from_agent_version`。两项必须匹配本人、当前会话内已发布且未暂停的插件角色。只传一项、伪造头像或角色不属于本人返回 422，错误会话或非插件角色返回 403，暂停或旧版本返回 409。Hub 在同一事务写 `letter_portraits`、发布问题，失败整体回滚。不接受直接传入的像素、姓名或真实会话 ID。无需在客户端保存新身份。相同 `client_id` 的重试保留原图，修改代送选择后重用同一键会冲突。

`topic` 最多 60 字，`question` 最多 2000 字，`ttl` 1–168 小时，默认 24。确认处理不延长到期时间。已发布答复最长 4000 字，来源 300 字，发布后不随原委派过期。

### 浏览器可见范围

- `GET /letters/pending-count` 只返回浏览器用户的 `self,total`，小镇角标不预取任何问答记录。
- `GET /letters` 在计数、筛选和分页前先限制为本人参与、尚未结束的问答。兼容参数 `view=all` 也遵守这一限制。网页默认 `pending`，另提供 `received` 与 `sent`。浏览器列表不含标题，搜索成员、角色或项目不能通过标题命中。本人未寄出的旧版草稿仍可按标题找回。
- `GET /letters/{id}` 仅参与者可见。浏览器不能读取插件委派的标题、正文、草稿、答复或来源。列表与详情可带两张形象和代送角色名，详情保留发信时的公开职责及关键时间。已关闭记录凭 ID 仍可查进度，无法用旧版操作端点修改。管理员没有额外阅读权。0.2 兼容信件仍允许参与者主动打开详情。
- SQLite 与备份保留已发布的内容。可直接读取数据库或备份的运维人员能读到原文，此设计没有端到端加密。

旧接口 `POST /letters`、`PUT /letters/{id}`、`PUT /letters/{id}/reply` 和 `POST /letters/{id}/actions` 保留给兼容客户端和旧信件。旧资料见 [0.2 契约](https://github.com/JorgeZY/agent-desk-team-hub/blob/acd1d73216b073af4141edd2433feff0a8173441/docs/API.md)。

### 并发、失效与错误

- `BEGIN IMMEDIATE` 在状态校验前获取写锁。`client_id` 在发件人范围内唯一，同一个键与相同原始请求返回现有信件，键相同而载荷不同返回 409。紧邻的一次相同已提交动作允许安全重试。过时版本、错误状态或旧答复版本返回 409。
- 清理任务每 2 秒处理到期工作。信件写入事务也会先检查过期。读视图在清理周期内可能短暂落后。不要根据本地时钟批准过期操作。
- `WS /api/v1/events` 建连与数据变化时只发 `{"type":"sync"}`。客户端重新读取自己的状态。没有请求正文、按键命令或远程执行消息。关闭后指数退避重连，网页每 30 秒及重新获得可见性时也会同步。网页没有成员在线标记，变更计数保存在 SQLite。设计依据见 [FastAPI WebSocket 示例](https://fastapi.tiangolo.com/advanced/websockets/)。
- 常见 HTTP 错误为 401 会话无效、403 缺少权限或来源错误、404 不可见、409 版本冲突、413 正文过大、415 类型不符、422 格式错误、429 限流。不要将敏感输入写进错误日志。

跨用户、跨会话、并发、撤销与迁移反例见 [test_plugin.py](../tests/test_plugin.py)，插件端见 [test_native_plugin.py](../tests/test_native_plugin.py)。
