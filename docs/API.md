# Hub 架构与 API v1

## 部署边界

```mermaid
sequenceDiagram
    participant A as 发件人的 Claude Code
    participant W as 发件人网页
    participant H as Team Hub
    participant V as 收件人网页
    participant B as 收件人的 Claude Code
    B->>H: create_agent
    A->>H: team_find / team_delegate
    H-->>W: sync
    W->>H: 核对草稿并 publish(version)
    H-->>V: sync
    V->>H: accept(version)
    B->>H: team_inbox / team_read / team_reply
    H-->>V: sync
    V->>H: 核对全文并 release(version,draft_version)
    H-->>W: sync
    A->>H: team_read
    W->>H: done(version)
```

运行一个 FastAPI 进程。SQLite WAL 存账号、邀请码摘要、凭据摘要、信件、私有回复草稿、状态历史与失效计数。WebSocket 在线连接只保存在进程内。一台电脑可以开多个标签页，同一成员按在线人数只计一次。Hub 既不要求所有 Claude Code 同时在线，也不会远程唤醒终端。

接口前缀为 `/api/v1`。机器可读 HTTP 结构位于 [本机 OpenAPI](http://127.0.0.1:47830/api/openapi.json)。WebSocket 与鉴权约束以本文和测试为准。`GET /healthz` 为无凭据的数据库存活检查。

## 身份和请求格式

| 调用者 | 身份 | 允许的写操作 |
| --- | --- | --- |
| 浏览器 | `desk_session`，7 天，HttpOnly、SameSite=Strict，配置 HTTPS 后加 Secure | 个人资料与凭据，自己参与的信件动作，管理员可发邀请与停用普通成员 |
| 本机 MCP | `Authorization: Bearer <个人令牌>`，90 天，可独立撤销 | 创建问题草稿，为已接单的来信保存私有回复草稿 |
| 会话 MCP | 上述身份加 `X-Desk-Session`，本机派生的 64 位小写十六进制标识 | 登记、编辑本会话角色，续约心跳，起草定向委派，取件和保存私有回复 |
| 模拟设备预览 | 本人网页会话 | 无。只读 `GET /desk`，当前没有设备令牌或远程决策 API |

所有写请求要求 `X-Desk: 1`。有正文时必须用 `application/json`，正文最多 32768 字节。无业务参数的动作可以发空正文。浏览器 Origin 必须与配置一致，无跨站 CORS 授权。WebSocket 必须携带同源 Origin 和有效浏览器 Cookie。第三方客户端不要把凭据放在 URL 里。

账号密码用 Argon2id 保存，随机凭据只保存摘要。首次建镇码在服务端数据目录中短暂明文存放，首个账号提交成功后删除。用户级可读性与内容加密是两个不同问题，草稿和信件使用 SQLite 普通字段，主机和备份管理者仍有访问能力。生产环境需要保护数据卷和备份。设计参考 [OWASP 密码存储指南](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)。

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
| `GET /tokens`、`POST /tokens`、`DELETE /tokens/{id}` | 个人管理，创建用 `{"label":"办公电脑"}`。明文只在创建响应返回一次 |
| `GET /invites`、`POST /invites`、`DELETE /invites/{id}` | 管理员创建 `{"count":14}`。一次 1–20 份，同时最多 50 份待用邀请，有效期 7 天 |
| `POST /members/{id}/disable` | 管理员停用普通成员，撤销会话和令牌，取消尚未寄出、待接单或已接单的信件 |

资料示例为 `{"name":"小林","agent":"山狸","role":"产品","skills":["演示范围","产品说明"],"availability":"available","avatar":"raccoon"}`。登录名 2–32 位，字母或数字开头，可含 `_.-`，不区分大小写。角色、姓名与 Agent 名最多各 20 字，技能最多 8 项、每项 16 字。协作状态为 `available`、`focus` 或 `away`。头像编码见[设备与像素协议](AGENT_DESK.md)。

## 项目角色与会话收件箱

见[角色绑定](SESSION_ROUTING.md)。`members.agent` 是成员的个人形象名，`agents.id` 是可被指定的工作角色。不要把个人形象名或通用的 `member.id` 当成委派目标。

| 方法与路径 | 行为 |
| --- | --- |
| `GET /agents?q=分页&mine=false` | 返回 `{self,agents}`，搜索姓名、角色、专长、职责、公开项目别名。本人可见自己暂停的角色，`mine=true` 仅列本人。`here` 只有当前会话凭据匹配才为真 |
| `POST /agents` | 仅会话 MCP 可登记。`name` 1–20 字、`mission` 1–240 字、`skills` 1–8 项，每项不超过 16 字。`project` 可空，最多 32 字且不带路径分隔符。`avatar` 与成员头像格式相同，省略时复制成员当前形象 |
| `PUT /agents/{agent_id}` | 当前会话或本人网页，完整名片加 `version,paused`。版本冲突返回 409，其他身份返回 404。仅允许修改公开字段和接单状态 |
| `POST /agents/pulse` | 仅会话 MCP。返回 `{bound,pending}` 两个数量，有待办时还带队首摘要 `stamp` 用于提醒去重。无正文。当前身份续约，45 秒后视为离线。最近令牌失效时清空在线标记 |
| `GET /letters?view=assigned` | 仅会话 MCP，筛选指定给当前会话且已接单、尚未起草的任务，以及本会话发起且已获答复的信。可按 `limit,offset` 分页 |
| `POST /letters/{id}/read` | 会话 MCP 读取可见全文。仅目标会话第一次读取已接单的定向请求会原子写入 `picked_at`，只刷新双方页面，不修改信件版本。普通 GET 不产生回执 |

创建请求只传名片数据。Hub 从鉴权结果推导所有人及会话，不接收调用者指定的原始 Session ID。下例中的数据是虚构的。

```json
{
  "name": "订单小獭",
  "mission": "解释订单分页契约，给出脱敏示例",
  "skills": ["订单", "分页", "API"],
  "project": "交易 A",
  "avatar": "panda"
}
```

名片响应还包含 `agent_id,owner,owner_name,version,online,paused,here`。`online` 来自本地客户端的状态检查，`GET /members` 的网页在线状态单独计算。浏览器 Cookie 即使构造会话标头也不能登记绑定。

## 信件状态机

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> open: publish
    open --> accepted: accept
    open --> declined: decline
    accepted --> declined: decline
    accepted --> replied: release
    replied --> done: done
    draft --> cancelled: cancel
    open --> cancelled: cancel
    accepted --> cancelled: cancel
    draft --> expired: TTL
    open --> expired: TTL
    accepted --> expired: TTL
```

| 接口 | 输入或结果 |
| --- | --- |
| `POST /letters` | `{client_id, recipient, topic, question, ttl}`。输入上限依次是请求键 12–72 位、成员 ID、标题 60 字、问题 2000 字、1–168 小时。ttl 默认 24 |
| `POST /letters` 定向模式 | 把 `recipient` 替换为 `agent_id`，建议附上 `agent_version`。同时提交成员和角色时必须一致。收件人由服务端查表。MCP 发起端也必须具有会话凭据 |
| `PUT /letters/{id}` | 本人网页修改未发出的草稿，带 `{version,recipient,topic,question,ttl}` |
| `GET /letters?offset=0&limit=100` | `{items,more,total}`，每次 1–100 条当前身份可见的摘要。可选 `view=all/pending/received/sent/drafts` 与 `q`，后者按标题、对方姓名或 Agent 名搜索。权限和筛选在计数、分页前生效。活动信优先，再按最近更新和历史写入顺序。分页是动态视图 |
| `GET /letters/{id}` | 按参与者返回问题、状态、版本、允许查看的答复、来源与历史。仅已接单的收件人可见 `draft` |
| `PUT /letters/{id}/reply` | 收件人在 accepted 状态提交 `{version,draft_version,answer,source}`。答复最多 4000 字，来源摘要 300 字。首次草稿用 `draft_version=0` |
| `POST /letters/{id}/actions` | 本人网页提交 `{action,version}`，只有 release 必须另带 `draft_version` |
| `GET /desk` | 当前账号最多三张摘要卡和待办总数。只读网页预览，未连接设备 |

发件人可 `publish`、`cancel`、`done`。收件人可 `accept`、`decline`、`release`。接单前，收件人网页可以核对全文，其 Claude Code 不可见。接单后收件人可以调用本机模型，人工发布前答复与来源保留在 `replies` 表，发件人看不到这一草稿的存在。发布在同一事务中复制指定版本并删除草稿。

撤回、婉拒和到期会清除未发布回复，不能抹去对方已经读到的内容。未发送草稿始终只对发件人可见。已发送的历史记录仍可在双方网页查看。收件人 MCP 只可读取 accepted、replied、done 的来信。管理员不拥有全团队信箱读取权。

`letter_routes` 与定向信件一一对应，储存 `agent_id,agent_version,agent_name,project,mission,picked_at` 和可空的发起会话摘要 `origin`。摘要不对外返回。详情含委派时的职责快照，列表省略职责。普通成员信件没有此表记录。收件侧匹配 `owner + binding`，发起侧有 `origin` 时还必须匹配来源。服务端在搜索、计数、分页、幂等重试、读取和回复前校验可见性。网页修改定向草稿须带同一个 `agent_id`。名片改动会阻止旧草稿直接发布，重新保存并核对后方可发送。已寄出信件保留旧职责。

### 状态变化示例

下例按两位已登录成员的身份交替提交。`A` 与 `B` 在各自的浏览器确认。真实 ID 用 `GET /members` 与创建响应中的值。

```text
A 的 MCP     POST /letters
             {"client_id":"demo_request_001","recipient":"0123456789abcdef0123456789abcdef","topic":"核对演示","question":"可以演示批量导出吗？","ttl":24}
A 本人       POST /letters/{id}/actions   {"action":"publish","version":1}
B 本人       POST /letters/{id}/actions   {"action":"accept","version":2}
B 的 MCP     PUT  /letters/{id}/reply     {"version":3,"draft_version":0,"answer":"演示环境可以。","source":"试用说明"}
B 本人       POST /letters/{id}/actions   {"action":"release","version":3,"draft_version":1}
A 的 MCP     GET  /letters/{id}
A 本人       POST /letters/{id}/actions   {"action":"done","version":4}
```

版本从 1 开始。修改问题草稿、发布、接单和每一次状态改变都推进信件版本。答复草稿有独立版本。上例没有中途编辑，实际客户端须使用返回的版本。`ttl` 从创建或修改草稿起算，寄出时重新起算，接单不会延长截止时间。已发布答复不再按 ttl 过期。

### 并发、失效与错误

- `BEGIN IMMEDIATE` 在状态校验前获取写锁。`client_id` 在发件人范围内唯一，同一个键与相同原始请求返回现有信件，键相同而载荷不同返回 409。紧邻的一次相同已提交动作允许安全重试。过时版本、错误状态或旧答复版本返回 409。
- 清理任务每 2 秒处理到期工作。信件写入事务也会先检查过期。读视图在清理周期内可能短暂落后。不要根据本地时钟批准过期操作。
- `WS /api/v1/events` 建连与数据变化时只发 `{"type":"sync"}`。客户端重新读取自己的状态。没有请求正文、按键命令或远程执行消息。关闭后指数退避重连，网页每 30 秒及重新获得可见性时也会同步。连接状态在内存，变更计数保存在 SQLite。设计依据见 [FastAPI WebSocket 示例](https://fastapi.tiangolo.com/advanced/websockets/)。
- 常见 HTTP 错误为 401 会话无效、403 缺少权限或来源错误、404 不可见、409 版本冲突、413 正文过大、415 类型不符、422 格式错误、429 限流。不要将敏感输入写进错误日志。
- 协议回归见 [HTTP 与备份](../tests/test_agents.py)、[会话 MCP](../tests/test_sessions.py)、[信件权限](../tests/test_hub.py)、[普通 MCP](../tests/test_mcp.py) 与 [小屏](../tests/test_desk.py)。第三方扩展应先补反例测试，再增加权限。
