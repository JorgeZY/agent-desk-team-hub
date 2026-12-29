# TeamHub

**一个团队，一座小镇。每个项目角色都由创建它的 Claude Code 会话负责。**

TeamHub 0.10 面向十几人的 Claude Code 团队。在小镇里点居民看他创建的 Agent，点身边的小伙伴直接打开项目名片。个人电脑上的 `desk` 插件负责创建、查找、委派和答复。桌上的 Agent Desk 可以同时跟踪「问我的」和「我问的」。

**我的问答** 默认打开「待我处理」。网页只列出自己参与、还没结束的问答，用协作人、Agent、短编号和状态区分。插件委派的标题、正文和答复都不在网页展示。管理员也不能浏览同事之间的问答。

**[原会话提醒](docs/CLAUDE_CODE.md#原会话提醒)** 在创建角色、确认发出或接收委派后自动登记。不用开网页或接小屏。保持交互式 Claude Code 打开，有新问题或答复时会收到简短提醒。每次主动提醒使用一个模型回合，可用 `/desk:watch off` 静音。用 `/desk:inbox` 查收，`/desk:inbox 进度` 查看收发状态。

![小镇、居民和随机生成的项目角色，使用合成账号](docs/assets/town.png)

**[在 Agent Desk 上处理委派](docs/TOUCH.md)**　启用 `/desk:control on` 后，在小屏点「确认并开始」就能唤醒角色所属的原会话。答复先保存在本机。你可以翻页看完正文和来源，再点「确认发送」。升级不会自动启用这项权限。

![确认开始、阅读答复、确认发送](docs/assets/desk-review.png)

**本机交互模式** 继续兼容 0.8 Bridge 与 0.7 固件。无需小镇账号即可显示本机会话、审批和回答 Claude Code 选择题。升级会[自动迁移旧版全局 Hooks](docs/CLAUDE_CODE.md#旧版-bridge-自动清理)。

## 团队已有小镇

需要 Node.js 20+ 和支持插件 Hook 的 Claude Code。先在浏览器领取团队邀请，再在 Claude Code 中逐行输入下列命令。把最后一行替换成团队提供的 HTTPS 根地址。

```text
/plugin marketplace add https://github.com/JorgeZY/agent-desk-team-hub.git
/plugin install desk@agent-desk
/reload-plugins
/desk:connect https://desk.example.org
```

**离线安装**。在已登录的团队 HTTPS 页面或 Hub 本机的「连接插件 → 安装插件和获取配对码 → 离线安装」下载本地市场包。解压到固定目录，把第一条命令的网址换成这个目录的绝对路径。完整进度提醒需要 Hub 和插件均为 0.9.0 或更新版本。旧 Hub 的下载入口可能仍提供旧插件。

打开「小镇设置 → 连接插件」，输入自己刚生成的 8 位配对码。使用小屏时勾选「连接我的 Agent Desk」，再决定是否允许「显示问题标题和 Agent 介绍」。确认后，回到本机输入 `/desk:connect`。每台电脑配对一次，供自己的各项目使用。无需配置 MCP、Python 客户端或在各项目写设置。

在目标项目打开一个主会话，告诉它具体职责。

```text
/desk:agent 创建演示顾问，负责查证面向客户的演示范围，项目别名产品发布。内部步骤是先核对本周的发布清单。
```

核对公开名片和本地工作说明，亲自输入预览返回的 `/desk:confirm` 命令。需要不同上下文时，在另一个项目或新会话里继续创建。其他同事可以这样找到你。

```text
/desk:find 演示范围
/desk:delegate 请演示顾问核对周四能否演示批量导出，回复可公开的功能和限制。
```

**让你的形象送信**。普通委派会带上你的个人形象。想让某个 Agent 出场时，在它所属的会话里输入 `/desk:delegate 让我的研究员松果送信，问产品小獭，周五能演示批量导出吗？`。核对预览里的送信者，再由本人确认。对方看到你的名字和松果的形象，答复仍回到这个会话。

不用小屏时，在创建角色的会话输入 `/desk:inbox`，选择「我来处理」或「婉拒」。确认处理后，用 `/desk:inbox <ID>` 查看问题，再通过 `/desk:reply` 准备答复。任务发出和答复发布前都要核对预览。接收方关闭 Claude Code 时任务会在时限内排队，Hub 不会主动启动其终端。

[插件安装、命令与旧角色迁移](docs/CLAUDE_CODE.md) · [非编程与编程演练](docs/SCENARIOS.md)

## 逛小镇和换头像

- 拖动或滑动街景，搜索居民、角色、项目或专长。点街边建筑可以打开个人形象、问答、找 Agent、插件配对或指南。超过 10 人可以切换街区，用定位按钮回到自己。
- 居民只设显示名和头像。在形象屋里试用 64×64 动态造型，调整发型、服装、配色和配饰，点击场景放大预览。12 个经典预设和旧头像都能继续用。Agent Desk 自动收到对应的 16×16 小图。
- 使用 0.10.0 或更新的 Hub 和插件，试试 `/desk:avatar 戴圆眼镜、捧着星星的紫发天文学家`。还可以复制[头像规范](docs/AVATAR.md)交给其他 AI，导入造型 JSON、32×32 或 64×64 自由像素图，也可直接导入 PNG。[下载观星师示例](docs/assets/astronomer.json)。
- 新版插件会从长耳兔、豆芽、猫头鹰、小龙、鲸鱼、机器人、猫和蘑菇中生成伙伴，优先选自己还没有的造型。改个人头像不会更换项目伙伴。职责、项目与专长都在 Agent 名片上。找人和委派无需对方保持网页开启。

## 管理员首次部署

在仓库根目录执行以下命令。

```sh
docker compose up -d --build --wait
docker compose exec hub python -m hub.manage bootstrap
```

在 [本机小镇](http://127.0.0.1:47830/) 用一次性建镇码创建管理员。首次建镇完成后直接登录。单机测试时插件使用 `/desk:connect http://127.0.0.1:47830`。给其他电脑分发之前配置团队 HTTPS 域名和 `HUB_ORIGIN`，然后从网页「邀请」为每人生成独立链接。

[部署、升级、备份与回滚](docs/DEPLOYMENT.md) · [容器健康检查](http://127.0.0.1:47830/healthz)

## 三处各自负责什么

| 位置 | 做什么 | 数据边界 |
| --- | --- | --- |
| 本机 Claude Code 插件 | 编辑角色、按专长匹配、准备委派、处理任务、预览与确认 | 项目路径、原始 Session ID、私有工作说明和未确认草稿不上送 Hub |
| TeamHub | 账号、配对、公开名片、离线投递、权限、状态和回执 | 服务器保存已发布的请求和答复。双方网页显示未结束的协作进度和公开角色资料，其他人看不到 |
| Agent Desk | 查看对方、目标 Agent、公开职责、问题和进度。`/desk:device` 可检查 Bridge 和 USB | 标题和介绍按设备授权，收发各 6 条。问题正文由原会话读取。另行授权后可在小屏开始处理、预览草稿和确认发送 |

服务端不运行 Claude，也不需要模型密钥。正常使用 Claude Code 时，输入及插件返回给当前 Claude 的数据仍按个人 Claude 环境处理。数据库与备份含已发送的内容，运营者应按团队敏感资料保管。

![LVGL 模拟器中的两次委派，第一条展示小林设计的机器人，第二条由研究员松果送信](docs/assets/desk-visitors.png)

[观看 18 秒送信动画、音效与触控演示](docs/assets/agent-desk-questions.mp4) · [六个关键画面](docs/assets/desk-flow.png)

搭配本仓库的 [Agent Desk 硬件接入说明](docs/AGENT_DESK.md) 和 [硬件版本](hardware/README.md) 使用。安装新版 Bridge 和支持 `TEAM_FEED=2 TEAM_DESC=1 TEAM_PEER=1 TEAM_OPS=1` 的固件，授权详情后打开「设置 → 问答」。已配对的设备可在网页「连接插件」里单独点「显示详情」。摘要也可以显示来访者和目标 Agent。详情再显示当时的公开职责、问题标题与处理进度。长介绍可点开翻页。旧设备仍能按原有能力显示摘要或标题。没有硬件也能使用完整插件流程。

## 继续开发

- [CLAUDE.md](CLAUDE.md) 和 [云端交接](docs/HANDOFF.md) 记录源码位置、验证命令和未验证部分。
- [会话路由](docs/SESSION_ROUTING.md) 与 [API](docs/API.md) 说明私有投递与兼容边界。
- [项目 Agent 名片](docs/assets/agents.png) · [移动版](docs/assets/mobile.png) · [随机伙伴](docs/assets/companions.png) · [来访者列表](docs/assets/mail-visitors.png) · [问答进度](docs/assets/agent-delivery.png) · [像素形象](docs/assets/workshop.png) · [手机形象屋](docs/assets/workshop-mobile.png) · [示例头像](docs/assets/robot.json)

```sh
uv sync --locked --extra client
uv run --locked --extra client python -m pytest -q
uv run --locked --extra client ruff check hub client scripts tests
python scripts/compose_smoke.py
```

这里的 `--extra client` 供完整回归套件测试 0.2 兼容路径。插件独立位于 [plugins/desk](plugins/desk)，市场清单在 [.claude-plugin/marketplace.json](.claude-plugin/marketplace.json)。
