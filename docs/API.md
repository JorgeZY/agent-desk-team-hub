# TeamHub HTTP API

接口前缀为 `/api/v1`。运行中的 Hub 提供 `GET /api/openapi.json` 查看请求结构，`GET /healthz` 探活。以下路径均省略接口前缀，除非另有说明。Hub 负责账号、名片、任务路由和投递，模型在成员自己的 Claude Code 中运行。

## 身份与请求

| 身份 | 凭据 | 范围 |
| --- | --- | --- |
| 浏览器 | `desk_session` Cookie，7 天，HttpOnly、SameSite=Strict，固定 HTTPS 源加 Secure | 资料、目录、邀请、设备授权、本人进度提醒和单条交办 |
| 插件 | `Authorization: Bearer plug_…`，90 天 | 管理项目角色、委派和查收。项目操作还需 `X-Desk-Session` |
| 小屏 Bridge | `Authorization: Bearer screen_…`，90 天，隶属于一份插件连接 | 只读 `GET /desk`，详情须单独授权 |
| 兼容客户端 | `Authorization: Bearer desk_…` | 旧协作流程，不能使用插件或小屏的专属接口 |

- 0.14.0 的插件配对发起、领取及插件令牌请求需要 `X-Desk-Protocol: 2`。旧协议返回 426，撤销自身连接仍可用。该字段用于版本检查，不能代替身份认证。浏览器、小屏令牌和原有个人客户端使用各自的权限。
- `X-Desk-Session` 为 64 个小写十六进制字符，见[会话路由](SESSION_ROUTING.md#插件如何绑定)。指定 Authorization 后不会退回浏览器 Cookie。
- 除 GET、HEAD 外的请求须带 `X-Desk: 1`。有正文时使用 `application/json`，上限 32768 字节。网页验证同源。请勿将凭据放进 URL、日志、模型参数或 Hook 输出。
- 成员、角色、问题和凭据 ID 为 32 个小写十六进制字符。时间使用 UTC Unix 秒。版本和 ID 取自实际响应。

## 账号、成员与邀请

| 方法与路径 | 说明 |
| --- | --- |
| `GET /setup` | 返回 `{first,me}`，未登录时 `me=null`。建镇码只可在服务器本地获取 |
| `POST /join` | 提交 `code,handle,password,name,avatar`。首个账号使用建镇码，其他账号使用一次性邀请码。成功后写入 Cookie |
| `POST /login`、`POST /logout` | 用 `handle,password` 登录，或注销当前浏览器 |
| `POST /password` | 提交 `current,password`。撤销原有会话与个人令牌，当前浏览器获得新会话 |
| `GET /me`、`PUT /me` | 读取本人资料，网页更新时提交 `version,name,avatar` |
| `GET /members?q=小林` | 按显示名查找，返回 `{self,members}`。网页保留停用成员以解释历史记录 |
| `GET /invites`、`POST /invites`、`DELETE /invites/{invite_id}` | 管理员一次创建 1–20 份邀请，如 `{"count":2}`。最多 50 份待用，7 天有效 |
| `POST /members/{member}/disable` | 管理员停用普通成员，撤销登录和令牌，取消未寄出、待确认或处理中的问题 |

登录名 2–32 位，英文字母或数字开头，可含 `_.-`，不区分大小写。密码 10–128 字符。显示名最多 20 字。成员公开字段为 `id,name,avatar,active,version`。项目别名、职责和专长属于 Agent。

## 配对与连接

| 方法与路径 | 说明 |
| --- | --- |
| `GET /plugin/marketplace.zip` | 所有已登录成员下载同一个[统一市场包](../hub/marketplace.py)。响应使用 `private, no-store` |
| `POST /pair/start` | 无需登录，返回 `{code,claim,expires,protocol}`。8 位配对码交本人，`claim` 留在插件，5 分钟有效 |
| `POST /pair/approve` | 登录网页提交 `{"code":"ABCD2345","with_desk":true,"with_topics":true}`。两个开关默认关闭，详情要求已连接设备 |
| `POST /pair/claim` | 插件提交 `{"claim":"…"}`。未确认时返回 `{"pending":true,"protocol":"2"}`。复核登录、成员、模式代次和小屏授权后一次性返回 `token,member,connection,protocol`，按授权附加 `screen` |
| `GET /tokens`、`DELETE /tokens/{token_id}` | 本人查看或撤销连接。可单独撤销小屏，撤销插件时关联小屏一同失效 |
| `PUT /tokens/{token_id}/topics` | 本人网页提交 `{"enabled":true}` 或 `{"enabled":false}`，切换指定小屏的详情授权 |
| `DELETE /plugin/connection` | 已配对插件带会话凭证断开自身 |

领取前注销批准配对的浏览器会撤销待配对记录。单个账号最多保留 8 份有效插件连接。

## 协作模式

[实时策略](../hub/modes.py)由 Hub 在每次业务操作的数据库事务内校验。个人模式只接受网页登录，策略管理还需管理员身份。浏览器的 `/me` 提供只读的 `isolated`、`mode_forced` 和 `mode_epoch`。所有写请求照常携带 `X-Desk: 1`。

| 方法与路径 | 说明 |
| --- | --- |
| `GET /security/mode` | 本人的 `member,mode,preference,forced,member_forced,team_forced,deployment_forced,revision,team_revision,epoch,mixed,pending` |
| `PUT /security/mode` | 提交本人 `{member,mode,revision,team_revision}`，模式为 `ordinary` 或 `isolated`。强制期间拒绝更改 |
| `GET /security/policies` | 管理员查询全员策略和在用成员列表 |
| `PUT /security/policies` | 管理员提交 `{forced,revision}`，使用 `team.revision`，对现有和后续成员生效 |
| `PUT /security/policies/{member}` | 管理员提交 `{forced,revision,team_revision}`，使用目标成员及全员策略版本 |
| `GET /plugin/mode` | 已配对插件查询 `{member,connection,isolated,epoch,protocol}`，不含角色或正文 |

写入时版本不一致返回 409。重复写入当前选择不增加代次。有效模式变化会递增成员的 `epoch` 和插件角色版本。统一插件将当前代次写入 `X-Desk-Mode`，服务端拒绝旧代次的操作。代次为 0 也必须携带。查询 `/me`、`/plugin/mode` 和撤销自身连接无需提供代次。网页问答摘要与插件信封可返回 `delivery_hold`，分别用 `isolation_required`、`peer_suspended`、`mode_changed` 提示本人恢复隔离、等待对方或重新核对策略。暂停信件不提供接单操作和小屏详情。受保护的旧信不会交给普通取件入口。

## 独立审核授权

统一入口包含以下接口。受保护成员不走普通插件的目录、交办或取件入口。原配对码只能批准新连接，审核码只允许为指定连接申请审核权限。接口详见[授权实现](../isolation/authorization.py)和[签名操作](../isolation/server.py)。

| 请求 | 身份与结果 |
| --- | --- |
| `GET /isolation/transition` | 本人网页查看模式、停收、未完问答数、已授权小屏数与本人角色。无信件正文、凭据或路由 |
| `POST /isolation/request` | 受保护成员的插件连接申请一次审核码和领取凭据，限时 5 分钟 |
| `POST /isolation/inspect` | 本人网页提交 `code`，核对 `purpose=review`、连接编号、名称、创建时间与审核期限 |
| `POST /isolation/approve` | 本人网页明确提交 `code,connection,purpose=review`，绑定当前登录。退出该登录即撤销 |
| `POST /isolation/authorize` | 原连接凭 `claim` 领取一次内存密钥，最长 8 小时。新授权替换本连接旧授权 |
| `POST /isolation/action` | 审核终端提交 `payload,signature`。复核身份、登录、原路由、任务、版本、时限并核销单次操作。同一成员、路由和信件跨连接只认最新起草许可 |

审核载荷协议为 `teamhub-review-v2`。`authorize_model` 只提交本次起草类型、输入摘要和关联版本等元数据。Hub 复查当前参与者、任务和最新起草许可，返回与签名绑定的单次票据。`redeem_model` 携同一组元数据和票据，在新事务中再次检查，成功才提交本次外发决定。票据最长 5 秒，兑换不延长有效期。终端要求兑换与本机复核在 1 秒内完成，检查证明、实际输入、词表、摘录和急停后才可请求供应商。对外发布仍要另行确认。

## 名片与头像

| 方法与路径 | 说明 |
| --- | --- |
| `GET /agents` | 返回 `{self,agents}`，支持 `q` 和 `mine=true`。插件在本机匹配名片。`here` 表示属于当前路由，`plugin_ready` 表示已接入插件，`paused` 表示暂停接收 |
| `POST /agents` | 在当前会话创建。必填 `name,mission,skills`，可选 `project,avatar`。同一成员名下名称唯一，最多 32 个角色 |
| `PUT /agents/{agent_id}` | 完整名片加 `version,paused`。插件角色只能在原会话更新 |
| `PUT /plugin/avatar` | 提交 `avatar,version`，仅更新本人头像，返回 `name,avatar,version` |

角色名 1–20 字，职责 1–240 字，专长 1–8 项且每项最多 16 字。项目别名最多 32 字，不接受路径分隔符。插件默认生成独立的随机伙伴。

`avatar` 接受预设键、256 位十六进制图案、`look1-` 加 9 位造型索引，或 1024、4096 字符的像素网格。自由像素可附加 `~` 和 1–63 组六位小写 RGB。整个字段最多 4475 字符。PNG 和造型 JSON 在本机转换后再提交，见[格式说明](AVATAR.md)。网页另从站点根路径读取 `/assets/companions.js`、`/assets/avatar.mjs` 和 `/assets/looks.mjs`。

## 委派与答复

插件预览和确认码留在个人电脑。Hub 信任插件已完成人工确认，并在写事务中独立核验身份、绑定、版本和截止时间。下表版本号为同一问题的示例。

Hub 在写入及发布前检查 `topic`、`question`、`answer` 和 `source`，公开角色名片也检查文字字段。命中[敏感信息规则](SESSION_ROUTING.md#敏感信息检查)时返回 HTTP 422，仅提示字段与类别，事务回滚。请修改后重新预览，客户端不得原样重试。普通身份验证、邀请和配对请求不走问答检查。

| 阶段 | 请求 | 结果 |
| --- | --- | --- |
| 发出 | `POST /plugin/send`，提交 `agent_id,agent_version,topic,question,client_id`，可选 `ttl` | 一次创建并发布，`open`，版本 2 |
| 单独接单 | `POST /plugin/{letter}/decide`，提交 `action=accept,version,role_version` | 变为 `accepted`，返回实际版本。只接单不取件。直接启动走[交接流程](#网页交办) |
| 取件 | `POST /letters/{letter}/read`，收件方提交 `operation,pickup` | 首次成功写入 `picked_at`，版本不变。仅交付这条任务和公开职责，不附带历史、草稿或答复 |
| 登记答复预览 | `POST /plugin/{letter}/draft`，提交 `version,role_version` | 须已取件。只登记修订，返回 `draft`，不上传预览文字。相同成员、路由和问题的旧修订立即失效，最长有效 600 秒 |
| 发送答复 | `POST /plugin/{letter}/reply`，提交 `answer,source,version,draft_version=0,role_version,draft` | 复查登记连接和最新修订，发布后变为 `replied`。原发起会话以空请求体 `POST /letters/{letter}/read` 查收答复和来源 |
| 完成 | 发起方调用 `POST /plugin/{letter}/decide`，`{"action":"done","version":4}` | `done`，从网页列表移除 |

- `topic` 最多 60 字，`question` 最多 2000 字，`ttl` 为 1–168 小时，默认 24 小时。确认处理不延长时限。答复最多 4000 字，来源最多 300 字。已发布答复不随原问题过期。
- `client_id` 为 12–72 个英文字母、数字、下划线或连字符。发件人重复提交同一键和相同请求可取回原记录，内容不同返回 409。
- 只能向角色委派。指定本人 Agent 送信时，`from_agent_id` 与 `from_agent_version` 须成对提交，且属于本会话未暂停的插件角色。Hub 在发布时保存送信形象、可选代送名和目标角色形象。代送不会改变答复路由。
- `open` 或 `accepted` 阶段可由接收方选择 `decline`，发起方选择 `cancel`。触屏启动通过 `reserve` 预留，触屏预留和发送另带 `stream,listener,generation`。旧触屏 `decide` 不再接受。

## 查询与隐私

| 方法与路径 | 可见范围 |
| --- | --- |
| `GET /letters/pending-count` | 只返回浏览器用户的 `self,total`，角标无需预取列表 |
| `POST /letters/alerts` | 仅浏览器。首次传 `{}` 建立基线，后续传 `cursor`。返回 `self,total,cursor,notices`，只统计本人新收到的插件委派 `received` 和新收到的答复 `answered`。不含标题、正文或已结束记录列表 |
| `GET /letters` | 网页先限制为本人参与的未结束记录，再搜索、计数与分页。UI 默认 `view=pending`，另有 `received` 与 `sent`。API 默认 `all` 也遵守此限制 |
| `GET /letters/{letter}` | 参与者浏览器可按 ID 查看进度、当时的公开职责和关键时间，含已结束记录。管理员无额外阅读权。普通插件的通用列表和详情仅含元数据，均隐藏标题。插件不能用通用列表搜索正文 |
| `GET /plugin/inbox` | 仅当前路由。`view=pending` 列待办，`view=progress` 含收发历史。`offset` 默认 0，每页 25 条，返回 `items,more`，方向为 `sent` 或 `received` |
| `GET /plugin/{letter}/envelope` | 原会话查询状态、版本、对方和允许的操作。接收方还可见当前角色版本 `role_version`。信封和插件收件箱在收件方取件前隐藏标题，始终不返回正文 |
| `POST /plugin/watch` | 带原会话凭证的进度增量查询，每账号每分钟 240 次，单独限流 |

网页上的插件委派隐藏标题、问题正文、草稿、答复和来源。搜索不能通过隐藏的标题命中。数据保存在 SQLite 和备份中，有权直接读取这些文件的运维人员能读到已发布的内容。详见[会话与本地数据](SESSION_ROUTING.md)。

### 提醒检查点

首次发送 `{}`，后续带上次返回的 `cursor`。响应示例为 `{"active":true,"cursor":"…","notices":{"received":1,"answered":2}}`。`active` 表示仍有可接收问题的角色、待办或等待对方完成的答复。即使为 `false`，也要处理本次返回的通知。

| 方向 | `notices` 计数字段 |
| --- | --- |
| 我问的 | `answered` 收到答复、`declined` 被婉拒、`outgoing_expired` 过期、`closed` 因成员停用而关闭 |
| 问我的 | `received` 新问题、`completed` 对方标记完成、`withdrawn` 撤回或成员停用、`incoming_expired` 过期 |

无通知时 `notices` 为 `{}`。首次或检查点失效后仅统计仍需查收的问题和答复。后续按历史顺序统计变化，每封信只取最新状态，跳过自己的操作。查询不返回内容，不写取件回执，也不受小屏条数限制。

## 网页交办

普通插件在原会话输入 `/hub:control on` 后，按 `handoff-v2` 登记网页及已配对的小屏。手动操作不需要开启监听。以下临时凭据由插件管理，不进入模型参数、通知、网页进度或设备摘要。隔离终端使用独立的审核流程。

| 请求 | 说明 |
| --- | --- |
| `POST /plugin/control/prepare` | 原会话插件提交 `listener,protocol=handoff-v2`，取得 10 秒有效的登记挑战 `challenge`。要求原路由有插件角色 |
| `POST /plugin/control/register` | 提交 `listener,challenge,web,device`，消耗挑战，取得服务端代次 `generation`。替换监听会使原按钮、排队、旧挑战和自动交接凭据失效 |
| `POST /plugin/control` | 提交 `listener,generation,busy`，仅续租仍有效的原监听，租期 20 秒。忙碌或无任务时 `start` 为空。空闲时最多发出一个预留，含 `id,agent,version,role_version,operation,reservation,until`。此时信件仍为 `open`。控制接口合计每账号每分钟 600 次 |
| `GET /letters`、`GET /letters/{letter}` | 仅收件人浏览器的可交办记录带有 `handoff.offer` 和 `handoff.queued_until`。后者为空表示尚未排队。按钮与本人登录、监听、问题及角色版本绑定 |
| `POST /letters/{letter}/start` | 仅收件人浏览器，提交 `offer,version`，返回 202 和 `queued_until`。表示交办已排队，尚未产生取件回执。重复请求不延长等待期限。每账号每分钟 60 次 |
| `POST /plugin/{letter}/reserve` | 手动或小屏提交 `operation,intent,version,role_version,stage`，小屏另带监听和设备凭据。启动用 `intent=start`，阶段为 `open` 或已接单未取件的 `accepted`。手动重读用 `intent=read`，已取件未答复的阶段记为 `working` |
| `POST /plugin/{letter}/confirm` | 插件先在本机确认仍可启动，再提交 `operation,reservation`。Hub 在写事务内核对来源、成员、原路由、角色版本、信件版本和时限。返回新状态、实际版本和一次性取件许可 `pickup`。有效期内重复确认仅返回已知结果和 `duplicate=true`，不补发许可 |
| `POST /plugin/{letter}/ready` | 网页或小屏唤醒前用 `operation,pickup` 复核来源、代次和任务是否仍有效。仅返回 `ready=true`，不读取正文、不写回执。实际取件再次校验 |
| `POST /plugin/control/off` | 原会话插件提交 `listener,generation`，撤销该代监听及其自动交办。登记尚未返回时可按原监听号清除待登记请求 |

网页仅可交办 `open` 问题。最长排队 120 秒，预留最长 10 秒，并受当前租约、排队和任务截止时间限制。预留后网页显示 `handoff.reserved=true`。网页、小屏和手动操作按同一版本竞争，只有首次确认会接单。插件不会在交接失败后自动重试。失联时先核对进度，已接单且未取件可在旧许可撤销或到期后用 `/hub:control start <ID>` 手动继续，许可最长有效 90 秒。已有取件回执时先核实是否已有草稿，必要时用 `/hub:reply <ID>` 重新处理。

Hub 单进程在内存中管理授权。重启后须重新授权，已提交的接单与取件回执仍可查询。手动 `decide` 接单也必须带 `role_version`，只改变接单状态。之后必须执行 `reserve`、`confirm` 再用一次性凭据取件。收件方不能用空请求体取件或省略 `draft` 答复。

## 小屏协议

`GET /desk` 返回 `{"team":{"v":1,"owner":{…},"pending":3,"slots":[…]}}`。浏览器只能读取基础摘要。Bridge 使用 `screen_` 凭据，每次成功读取更新连接的 `seen`。下表上限为整个响应的字节数。

| 请求及授权 | 内容 | 上限 |
| --- | --- | --- |
| 基础摘要 | 最多 3 项待办 | 2048 |
| 摘要加 `X-Desk-Portraits: 1` | 可附来访形象和代送角色名 | 4096 |
| 已授权详情并发送 `X-Desk-Feed: 2` | `team.feed.in` 与 `out` 各取最近变更的 6 条已发问题，含终态，排除草稿 | 12288 |
| 列表加 `X-Desk-Details: 1` | 可附提问时的公开职责 `mission`，最多 240 字 | 24576 |
| 列表加 `X-Desk-Portraits: 1` | 可含双头像、代送名和已协商的职责 | 32768 |

每行含 `key,peer,agent,avatar,topic,stage`。`stage` 可为 `open,accepted,working,replied,done,declined,cancelled,expired`。`working` 由 `accepted` 且存在 `picked_at` 推导。`stream,notice,key` 供匹配和去重，不能用于读取问题。摘要中的人名和角色名最多 10 字，列表最多 20 字。

### 来访者形象

| 字段 | 收到的问题 | 发出的问题 |
| --- | --- | --- |
| `peer` | 发起人当前显示名 | 目标角色所属成员当前显示名 |
| `peer_avatar` | 发出时的个人形象或代送角色 | 目标角色所属成员的当前个人形象 |
| `peer_agent` | 仅指定代送时出现，取发出时的名字 | 省略 |
| `agent`、`avatar` | 被问的角色名和形象 | 被问的角色名和形象 |

高精度头像只在生成设备数据时转换为预设键或 256 位小写十六进制图案。未协商双头像或缺少历史快照时沿用现有名片。单独请求头像不会开启标题权限。

### 触屏操作

`POST /plugin/desk` 仅接受插件凭据与原会话证明。提交 16 位小写十六进制 `stream` 及 `listener,generation`，返回同一配对、已授权详情的最近 6 条来信中当前会话可处理的记录。`items[]` 只含 `id,agent,key,version,role_version,stage,expires`。预留、确认、取件和发送时再次检查设备权限、可见范围、角色、版本和时限。关闭小屏详情会撤销旧代触屏操作，重新开启后须在原会话先 `/hub:control off` 再 `/hub:control on`。

`screen_` 无写权限，不能读取问题正文或答复。小屏审核的草稿由本机插件经 Bridge 临时提供。`GET /api/v1/personal` 也属于本机 Bridge，见[硬件协议](AGENT_DESK.md)。

## 兼容接口

`POST /tokens`、`POST /letters`、`PUT /letters/{letter}`、`PUT /letters/{letter}/reply` 和 `POST /letters/{letter}/actions` 保留给旧客户端或旧信件。网页保留原作者查找未寄出旧草稿、参与者处理旧信件的能力。`POST /agents/pulse` 为当前路由续约 45 秒，返回 `bound,pending` 和可选的 `stamp`。插件进度提醒使用 `/plugin/watch`。

## 并发、失效与错误

- 写事务先执行 `BEGIN IMMEDIATE`，再校验版本和状态。提交时先处理过期问题，后台每 2 秒清理一次，读视图可能短暂滞后。
- `WS /api/v1/events` 校验 Origin 和浏览器 Cookie。建连与数据变化时只发 `{"type":"sync"}`，客户端按自己的权限重新读取。断开后退避重连，网页在恢复可见时和可见期间每 30 秒同步一次。
- 常见错误有 401 凭据失效、403 权限或来源不符、404 记录不存在或不可见、409 版本或状态冲突、413 正文过大、415 类型错误、422 格式错误、429 限流。

[请求模型](../hub/models.py) · [插件接口](../hub/plugin.py) · [问答状态机](../hub/letters.py) · [权限测试](../tests/test_plugin.py) · [进度测试](../tests/test_watch.py)
