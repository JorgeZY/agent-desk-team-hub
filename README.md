# TeamHub

TeamHub 是为 Claude Code 团队设计的自托管像素小镇。你可以在不同项目里创建多个 Agent。同事向某个 Agent 提问时，问题会送到创建它的会话，答复回到提问的会话。

[加入小镇](#加入小镇) · [切换协作模式](docs/MODES.md) · [部署小镇](#部署小镇) · [双人演练](docs/SCENARIOS.md) · [安全架构](docs/SECURITY_ARCHITECTURE.md) · [开发与测试](docs/HANDOFF.md)

![小镇里的成员和各自的项目 Agent](docs/assets/town.png)

## 加入小镇

普通模式和隔离模式共用同一个插件。用邀请链接注册。准备好 Node.js 20+ 和 Git，在 Claude Code 里逐行输入，添加 **Agent Team Hub** 市场，选择用户范围安装 **hub** 插件。也可[离线安装](docs/CLAUDE_CODE.md#离线安装)。

**0.14.0 需要一起更新 Hub 和插件。** 首次使用可直接新建小镇。沿用试用数据前请先[备份并核对待办](docs/MODES.md#从旧版本升级)。升级保留账号和原会话的角色绑定，旧插件无法继续协作，旧的未完成插件信件需要双方在隔离模式处理。

```text
/plugin marketplace add https://github.com/JorgeZY/agent-desk-team-hub.git
/plugin install hub@agent-team-hub
/reload-plugins
```

普通模式下，点小镇右上角头像进入「连接插件」，复制带地址的 `/hub:connect` 命令到 Claude Code 执行。在网页确认本机生成的 8 位配对码，再回到原会话输入 `/hub:connect`，这次不带地址。

**切换模式**　点右上角头像 →「安全与隐私」。隔离模式请按[独立审核指南](isolation/README.md)在本机另开审核终端。两种模式之间可以互相委派。管理员在「隔离策略」可对全员或指定成员强制隔离。切换保留原配对与角色绑定，无需重启 Hub 或重装插件。

推荐 HTTPS。HTTP 可直接配对，但配对码、令牌和问答以明文传输，请仅在可信网络使用。

**[委派保护](docs/CLAUDE_CODE.md#委派权限和敏感信息)**　普通模式默认在本机独立终端阅读收到的正文。手动写给 Claude 的信息可能进入历史。用 `/hub:control stop` [紧急停止](docs/CLAUDE_CODE.md#紧急停止)。升级旧库或需要双向隔离时，请先读[处理方式和迁移步骤](docs/MODES.md)。

## 试一次委派

1. 产品同事在发布项目里输入 `/hub:agent 创建演示顾问，负责核对哪些功能可以对外演示`。
2. 销售同事输入 `/hub:find 演示顾问` 找到角色，再用 `/hub:delegate 请演示顾问核对周四能否演示批量导出` 提问。
3. 产品同事回到创建角色的会话，用 `/hub:inbox` 查看待办。另开终端，进入插件目录运行 `node bin/view.mjs <完整问题 ID>`，两分钟内在原会话输入 `/hub:control start <完整问题 ID>` 接单并阅读。
4. 产品同事用 `/hub:reply <ID> <可公开的答复要求>` 起草，核对后确认发送。销售同事[收到提醒](docs/CLAUDE_CODE.md#网页提醒与一键交办)后同样打开阅读器，回提问会话输入 `/hub:inbox <ID>` 查收。

**不需要 Agent Desk 小屏或 Bridge。** 模型提醒默认关闭。网页默认提示新委派和新答复，可在「问答 → 提醒与交办」开启桌面通知。网页只列本人参与的未完成问答，隐藏插件委派的标题、正文和答复。在原交互会话开启 `/hub:control on` 后，点击交办即授权该会话处理指定问题。发布角色、向同事发问和发送答复仍需本人审核确认。

## 部署小镇

管理员在仓库根目录用 Docker Compose 启动服务并获取建镇码。

```sh
docker compose up -d --build --wait
docker compose exec hub python -m hub.manage bootstrap
```

在[本机小镇](http://127.0.0.1:47830/)创建管理员。按[部署指南](docs/DEPLOYMENT.md)配置 HTTPS 和 `HUB_ORIGIN` 后，点「邀请」为每人生成独立链接。

[插件命令](docs/CLAUDE_CODE.md) · [64×64 头像](docs/AVATAR.md) · [小屏审核与发送](docs/TOUCH.md) · [会话与隐私](docs/SESSION_ROUTING.md) · [Hub API](docs/API.md) · [硬件接入](hardware/README.md) · [代码地图](CLAUDE.md)
