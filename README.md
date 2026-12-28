# Agent Desk Team Hub

**一个团队，一座小镇。每个项目角色都由创建它的 Claude Code 会话负责。**

0.3 把创建角色、匹配、委派、接单和答复放进每个人的 `desk` 插件。网页保留团队小镇、找 Agent、协作动态。Agent Desk 通过本机 Bridge 查看个人待办。适合十几个人共用一个 Docker 服务。

![小镇、居民和个人待办，使用合成账号](docs/assets/town.png)

## 团队已有小镇

需要 Node.js 20+ 和支持插件 Hook 的 Claude Code。先在浏览器领取团队邀请，再在 Claude Code 中逐行输入下列命令。把最后一行替换成团队提供的 HTTPS 根地址。

```text
/plugin marketplace add https://github.com/JorgeZY/agent-desk-team-hub.git
/plugin install desk@agent-desk
/reload-plugins
/desk:connect https://desk.example.org
```

**没有 GitHub 仓库权限也能安装**。在已登录的团队 HTTPS 页面或 Hub 本机的「连接插件 → 安装插件和获取配对码 → 没有仓库权限？」下载本地市场包。解压到固定目录，把第一条命令的网址换成这个目录的绝对路径。在线安装需要 Git 能非交互读取私有仓库。

打开小镇的「连接插件」，输入自己刚生成的 8 位配对码。使用小屏时勾选「同时连接我的 Agent Desk」。确认后，回到本机输入 `/desk:connect`。每台电脑配对一次，供自己的各项目使用。无需配置 MCP、Python 客户端或在各项目写设置。

在目标项目打开一个主会话，告诉它具体职责。

```text
/desk:agent 创建演示顾问，负责查证面向客户的演示范围，项目别名产品发布，形象用山狸。内部步骤是先核对本周的发布清单。
```

核对公开名片和本地工作说明，亲自输入预览返回的 `/desk:confirm` 命令。需要不同上下文时，在另一个项目或新会话里继续创建。其他同事可以这样找到你。

```text
/desk:find 演示范围
/desk:delegate 请演示顾问核对周四能否演示批量导出，回复可公开的功能和限制。
```

你在原会话输入 `/desk:inbox`，选择接单、确认、取件，最后通过 `/desk:reply` 准备答复。任务发出和答复发布前都要核对预览。接收方关闭 Claude Code 时任务会在时限内排队，Hub 不会主动启动其终端。

[插件安装、命令与旧角色迁移](docs/CLAUDE_CODE.md) · [非编程与编程演练](docs/SCENARIOS.md)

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
| Team Hub | 账号、配对、公开名片、离线投递、权限、状态和回执 | 服务器保存已发布的请求和答复。双方网页只显示新任务的主题与进度，其他人看不到 |
| Agent Desk | 小屏显示待办，`/desk:device` 检查本机 API、同步和 USB | 独立只读授权，最多三张摘要卡。无任务正文、令牌、路径或远程审批入口 |

服务端不运行 Claude，也不需要模型密钥。正常使用 Claude Code 时，输入及插件返回给当前 Claude 的数据仍按个人 Claude 环境处理。数据库与备份含已发送的内容，运营者应按团队敏感资料保管。

![已编译的 LVGL 模拟器，非真机截图](docs/assets/desk-lvgl.png)

搭配本仓库的 [Agent Desk 硬件接入说明](docs/AGENT_DESK.md) 和 [硬件补丁](hardware/README.md) 使用。只有新固件支持「设置 → Hub」。没有硬件也能使用完整插件流程。

## 继续开发

- [CLAUDE.md](CLAUDE.md) 和 [云端交接](docs/HANDOFF.md) 记录源码位置、验证命令和未验证部分。
- [会话路由](docs/SESSION_ROUTING.md) 与 [API](docs/API.md) 说明私有投递与兼容边界。
- [项目 Agent 名片](docs/assets/agents.png) · [移动版](docs/assets/mobile.png) · [协作动态](docs/assets/agent-delivery.png) · [像素形象](docs/assets/workshop.png) · [示例头像](docs/assets/robot.json)

```sh
uv sync --locked --extra client
uv run --locked --extra client python -m pytest -q
uv run --locked --extra client ruff check hub client scripts tests
python scripts/compose_smoke.py
```

这里的 `--extra client` 供完整回归套件测试 0.2 兼容路径。插件独立位于 [plugins/desk](plugins/desk)，市场清单在 [.claude-plugin/marketplace.json](.claude-plugin/marketplace.json)。
