# Team Hub 0.3 的 HTTP 与数据边界

API 前缀为 `/api/v1`，机器可读定义见 `/api/openapi.json`，探活使用 `GET /healthz`。Hub 是单 worker 的 FastAPI 服务。一个团队使用一个本地 SQLite WAL 卷。API 负责账号、路由、投递与版本一致性，不调用模型、不访问个人文件和串口。WebSocket 只是刷新通知。

## 身份

| 调用方 | 如何识别 | 能力 |
| --- | --- | --- |
| 网页 | `desk_session` Cookie，7 天、HttpOnly、SameSite=Strict，固定 HTTPS 源加 Secure | 账号、成员、邀请、设备授权。只能看本人参加的插件任务的主题和进度。旧信件沿用旧流程 |
| Claude Code 插件 | `Authorization: Bearer plug_…`，90 天，项目请求另带 `X-Desk-Session` | 浏览目录、管理当前会话角色、查收信封、按路由投递已确认的操作 |
| 小屏 Bridge | `Authorization: Bearer screen_…`，独立 90 天授权，关联同一份插件连接 | 仅 `GET /desk`。不能查看个人资料、名片、信件或做决定 |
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
| `GET /me`、`PUT /me` | 读取本人资料，更新需要 `version` 和完整资料。个人令牌只能读取公开字段 |
| `GET /members?q=产品` | `{self,members}`。匹配姓名、Agent、角色和技能。`online` 仅表示网页连接，`availability` 由本人设置。浏览器可看到停用成员以解释旧记录 |
| `GET /tokens`、`POST /tokens`、`DELETE /tokens/{id}` | 列出个人连接及 scope、parent、seen。仅旧版创建用 `{"label":"办公电脑"}`。明文只在创建响应返回一次 |
| `GET /invites`、`POST /invites`、`DELETE /invites/{id}` | 管理员创建 `{"count":14}`。一次 1–20 份，同时最多 50 份待用邀请，有效期 7 天 |
| `POST /members/{id}/disable` | 管理员停用普通成员，撤销会话和令牌，取消尚未寄出、待接单或已接单的信件 |

资料示例为 `{"name":"小林","agent":"山狸","role":"产品","skills":["演示范围","产品说明"],"availability":"available","avatar":"raccoon"}`。登录名 2–32 位，字母或数字开头，可含 `_.-`，不区分大小写。角色、姓名与 Agent 名最多各 20 字，技能最多 8 项、每项 16 字。协作状态为 `available`、`focus` 或 `away`。头像编码见[设备与像素协议](AGENT_DESK.md)。

## 配对、凭据与硬件

| 方法与路径 | 行为 |
| --- | --- |
| `GET /plugin/marketplace.zip` | 仅已登录浏览器，返回由 [文件白名单](../hub/marketplace.py) 生成的个人插件市场包，内容相同且不含账号、密钥、服务端源码和数据库 |
| `POST /pair/start` | 无需登录，返回 `{code,claim,expires}`。8 位码交本人，随机 claim 留在插件，5 分钟有效。Hub 只存两者摘要 |
| `POST /pair/approve` | 登录网页用 `{"code":"ABCD2345","with_desk":true}` 确认。只能认领一次，领取前注销浏览器会撤销待配对记录 |
| `POST /pair/claim` | 插件提交 `{"claim":"…"}`，未确认返回 `{"pending":true}`。确认后一次性返回 `token,member,connection`，勾选才含 `screen` |
| `DELETE /plugin/connection` | 由本机带路由插件凭据撤销自身。网页也可在 `DELETE /tokens/{id}` 断开。撤销父连接同时撤销小屏，可单独撤销小屏 |
| `GET /desk` | 本人网页或独立小屏凭据读取。响应为 `{"team":{"v":1,"owner":{…},"pending":3,"slots":[…]}}`。最多 2048 字节，按最近更新选前三项。只读凭据读取时更新 `seen` |

`GET /api/v1/personal` 属于个人电脑上的 **Bridge**，与 Hub 分开监听。详见[硬件接入](AGENT_DESK.md)。

## 名片与路由

| 方法与路径 | 行为 |
| --- | --- |
| `GET /agents` | `{self,agents}`。兼容 `q` 与 `mine=true`。插件先读公开名片，在本机按名称、专长、项目、职责和 ID 匹配，不上传查找词。`here` 表示本人当前路由，`plugin_ready` 表示可以接插件委派 |
| `POST /agents` | 需要会话。`name` 长度 1–20，`mission` 长度 1–240，`skills` 1–8 项，每项最多 16 字。`project` 为可选公开别名，最多 32 字。`avatar` 省略时复制本人的默认形象。每人最多 32 个角色 |
| `PUT /agents/{id}` | 完整公开字段加 `version,paused`。插件角色仅限原会话的插件管理。旧角色从原会话用插件确认更新后保留绑定并升级 |
| `POST /agents/pulse` | 续约当前路由对应的角色 45 秒，返回 `bound,pending`，有待办时含去重用 `stamp`。不会上传本机快照 |
| `GET /plugin/inbox?offset=0` | 按路由列出本人的待接单、已接单和已收到回复的任务。每页最多 25，返回 `items,more`。接单前不含主题与正文 |
| `GET /plugin/{id}/envelope` | 查看版本、对方、角色、状态和允许的动作，无正文。发起人可查进度 |

`agents.binding` 和 `letter_routes.origin` 分别绑定角色和发起方。`plugin_agents`、`plugin_mail` 将两个版本的路由分开。`members.agent` 是个人形象名，无法作为委派目标。

## 确认后的投递

预览和 10 位确认码只存在于个人电脑。Hub 验证范围、版本和状态。它信任配对客户端已经完成本地确认。一个操作对应一个数据库写事务。以下正文中的 ID 应使用完整 32 位值，版本须以实际响应为准。

| 阶段 | 方法与正文 | 结果 |
| --- | --- | --- |
| 发出 | `POST /plugin/send`，`{"agent_id":"…","agent_version":1,"topic":"分页规则","question":"如何判断最后一页？","ttl":24,"client_id":"…"}` | 同一事务创建、发布，`open`，通常版本 2。禁止改投普通成员 |
| 接单 | `POST /plugin/{id}/decide`，`{"action":"accept","version":2}` | `accepted`，版本 3。目标角色的原会话才可读正文 |
| 取件 | `POST /letters/{id}/read` | 返回完整任务。首次接收会话取件写入 `picked_at`，不改变版本。重复读取保持同一回执 |
| 回复 | `POST /plugin/{id}/reply`，`{"answer":"…","source":"…","version":3,"draft_version":0}` | 要求已取件。在同一事务发布并清理中间记录，`replied`，版本 4 |
| 完成 | 发起会话使用 `POST /plugin/{id}/decide`，`{"action":"done","version":4}` | `done`。`decline` 供接收方婉拒，`cancel` 供发起方撤回，两者限 open 或 accepted |

`topic` 最多 60 字，`question` 最多 2000 字，`ttl` 1–168 小时，默认 24。接单不延长到期时间。已发布答复最长 4000 字，来源 300 字，发布后不随原委派过期。

`GET /letters` 与 `GET /letters/{id}` 兼容网页进度和历史信件。新任务的网页详情只返回摘要，无法通过旧的草稿、回复、动作端点操作。参与者的合规插件凭据才可按状态读详情，非参与者即使是管理员也不可见。SQLite 仍保存已发送的正文和答复，具备主机或备份读取权限的运维人员能读到原文。此设计没有端到端加密。

旧接口 `POST /letters`、`PUT /letters/{id}`、`PUT /letters/{id}/reply` 和 `POST /letters/{id}/actions` 保留给兼容客户端和旧信件。旧资料见 [0.2 契约](https://github.com/JorgeZY/agent-desk-team-hub/blob/acd1d73216b073af4141edd2433feff0a8173441/docs/API.md)。

### 并发、失效与错误

- `BEGIN IMMEDIATE` 在状态校验前获取写锁。`client_id` 在发件人范围内唯一，同一个键与相同原始请求返回现有信件，键相同而载荷不同返回 409。紧邻的一次相同已提交动作允许安全重试。过时版本、错误状态或旧答复版本返回 409。
- 清理任务每 2 秒处理到期工作。信件写入事务也会先检查过期。读视图在清理周期内可能短暂落后。不要根据本地时钟批准过期操作。
- `WS /api/v1/events` 建连与数据变化时只发 `{"type":"sync"}`。客户端重新读取自己的状态。没有请求正文、按键命令或远程执行消息。关闭后指数退避重连，网页每 30 秒及重新获得可见性时也会同步。连接状态在内存，变更计数保存在 SQLite。设计依据见 [FastAPI WebSocket 示例](https://fastapi.tiangolo.com/advanced/websockets/)。
- 常见 HTTP 错误为 401 会话无效、403 缺少权限或来源错误、404 不可见、409 版本冲突、413 正文过大、415 类型不符、422 格式错误、429 限流。不要将敏感输入写进错误日志。

跨用户、跨会话、并发、撤销与迁移反例见 [test_plugin.py](../tests/test_plugin.py)，插件端见 [test_native_plugin.py](../tests/test_native_plugin.py)。
