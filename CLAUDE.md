# TeamHub · 云端 Claude 接手入口

面向十几人的团队。只做 Claude Code 协作，保持暖色纸面、日落街景、深色设备和像素形象。项目沟通与使用文档用中文。

## 先确认边界

1. 读 [README](README.md)、[会话路由](docs/SESSION_ROUTING.md)、[交接与验证范围](docs/HANDOFF.md) 和 [API](docs/API.md)。硬件改动先读 [Agent Desk](docs/AGENT_DESK.md) 以及 [硬件版本](hardware/README.md)。
2. 运行 `git status --short --branch` 保护已有工作。`uv sync --locked --extra client` 安装开发依赖。Node.js 20+ 用于原生插件。测试不需要模型密钥或真实用户设置。
3. 运行 `uv run --locked --extra client python -m pytest -q`、`uv run --locked --extra client ruff check hub client tests scripts`、`uv run --locked --extra client ruff format --check hub client tests scripts`。有真实 CLI 或旁边的硬件仓库时启用 [可选集成测试](docs/HANDOFF.md)。
4. 本机开发可在新的 `HUB_DATA` 目录执行 `uv run --locked python -m uvicorn hub.app:app --host 127.0.0.1 --port 47840`。同目录和相同环境另开终端运行 `uv run --locked python -m hub.manage bootstrap`。用两个隔离浏览器账号测试。不要使用现网凭据或主数据卷。

## 代码地图

- [市场](.claude-plugin/marketplace.json) 引用 [plugins/desk](plugins/desk)。`skills/*/SKILL.md` 定义命令，`hooks/hooks.json` 和 `bin/entry.mjs` 是 Claude 事件入口。`lib/local.mjs` 负责本机文件、会话和一次性确认，`link.mjs` 管配对、传输和设备，`work.mjs` 管匹配、预览与确认后提交，`portrait.mjs` 管个人像素校验和新角色的随机造型。`companions.mjs` 是可离线运行的纯数据模块，Hub 同时以 `/assets/companions.js` 提供给浏览器。保持插件自包含，避免依赖仓库外层文件。
- `hub/app.py` 注册路由。`plugin.py` 是插件配对及原会话投递接口。`security.py` 区分浏览器、插件、只读小屏和旧客户端。`agents.py` 保存公开名片和租约。`letters.py` 维护可见范围、取件回执和状态机。
- `hub/db.py`、`schema.sql` 与 `manage.py` 管 SQLite、迁移和恢复。`transport.py` 管同源、请求大小、WebSocket。`accounts.py` 管账号权限。`desk.py` 生成个人摘要，只有启用了 `screen_topics` 的只读凭据结合 `X-Desk-Feed: 2` 才可拉取标题和流转。另带 `X-Desk-Details: 1` 可取发问时公开的 `letter_routes.mission`，不要回查当前职责、私有指令或会话上下文。0.6 数据库 v5 的 `letter_portraits` 在发送事务中固定两张形象及可选的来访角色名。`X-Desk-Portraits: 1` 只给小屏读图，独立于标题授权。不要把代送角色当作答复路由。
- `hub/web/app.js` 管三项导航，`access.js` 负责账号与配对，`agents.js` 展示名片与委派指令，`mail.js` 展示进度以及旧信件兼容，`workshop.js` 仅编辑个人形象，`town.js` 管地图交互，`scenery.js` 和 `overlook.js` 画街区和形象屋。TeamHub 字标不带图标。地图保留人名与头像，项目、职责和专长归 Agent。网页无需镜像硬件或显示在线情况。
- [头像规范](docs/AVATAR.md)。`characters.js` 在 64×64 网格上分层绘制动态角色，`portraits.js` 保留经典 32×32 画法，`art.js` 按原生尺寸缓存帧。网页与插件复用 `plugins/desk/lib/avatar.mjs` 和 `looks.json`。保留 v1 字段和选项顺序。成员、角色、信件快照保存完整编码，只在 `hub/desk.py` 调用 `hub/avatar.py` 生成小屏图。改动时运行 `tests/test_portraits.py` 和 `test_visitor_usb_frame` 核对两端。
- `client/` 仅兼容 0.2 MCP。新增能力优先归入个人插件。不要把本机工作流、角色编辑、草稿或模型密钥搬到 Hub，也不要求用户安装 Python 客户端。
- 原硬件实现位于独立仓库，对应 windows-v0.7.0 发行标签。部署镜像不包含用户目录、Claude Code、硬件代码或插件凭据。

## 保持这些约束

- 以当前受支持的主会话事件定位角色。不要让模型填原始 Session ID、项目真实路径、Shell 指令或网络目的地。禁止用最近会话、同名角色或普通成员身份替代精确路由。
- 0.8 的 Claude 注册统一归 `plugins/desk/hooks/hooks.json`。主会话状态兼用 entry、wake 入口，审批与清理由 `bin/session.mjs` 和 `lib/session.mjs` 经本机签名通道交给 0.8 Bridge。默认不依赖 Hub 配对或会话历史。旧版全局注册由硬件仓库的 `bridge/desk_migration.py` 在检测到启用的用户插件后清理。保留自定义设置和其他工具的 Hook。0.7.0 固件仍可用。
- [触屏流程](docs/TOUCH.md) 在 `bin/wake.mjs` 和 `lib/control.mjs`。复用硬件仓库的 `bridge/desk_relay.py` 和 `simulator/tests/test_hub_device.c`。小屏上开始与发送需分别确认。
- 0.9 的 `lib/watch.mjs` 和触屏共用原会话的 `SessionStart`、`Stop` 两条异步注册。保持 `DESK_NOTICE` 与 `DESK_WAKE` 分离。提醒只带本地固定短句与数量，不得变成处理委派的指令。检查点写入 `watch/`，临时所有权与触屏授权分开存放。普通输入不可等待 Hub。详见[原会话状态提醒](docs/SESSION_ROUTING.md#原会话状态提醒)。
- 网页只列本人未关闭的协作，插件委派的标题、正文、答复和来源不能通过列表、详情或搜索泄露。管理员也不能越权。`/plugin/watch` 与 `/plugin/inbox?view=progress` 共用严格的本人和项目会话范围。不要以小屏展示的 6 条为限。
- 仅在原会话内根据本人终端或硬件确认提交写操作。模型的内置 `desk:run` 只允许读取和本机预览。不得把预览码、凭据或完整提示词写到 Hub。不要让外部文字驱动工具执行。
- 发送人、接收人、双方其他会话、管理员、小屏和旧客户端都要有反例。先校验权限与版本，再写入。改 SQLite 表或视图时同时测旧卷升级、备份恢复、旧镜像回退及撤销后不复活。
- 个人 API 与 Hub API 分开。本机 Hook、USB 发送和触摸审批不能等待 Hub 请求。团队信件不能转成工具审批。保持 `TEAM=1`、`TEAM_FEED=2`、`TEAM_DESC=1` 和 `TEAM_PEER=1` 分级协商、帧预算和断连失效。
- 部署使用单实例、单 worker 和一个本地数据卷。改生产依赖时更新锁及带哈希的依赖文件。前端字符串做安全转义。提交前核对未包含真实路径、令牌、备份或运行日志。
- 修改插件发布内容时递增 `plugins/desk/.claude-plugin/plugin.json` 版本，并在隔离配置里验证从市场加载，避免命中旧插件缓存。新增打包文件要同步更新 `hub/marketplace.py` 文件白名单和 `.dockerignore`，使在线与离线安装内容一致。
