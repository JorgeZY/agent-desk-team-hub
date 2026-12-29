# Claude Code 插件接入

每位成员使用自己的 Claude Code 和小镇账号。插件用 Node.js 20+ 内置模块运行，无需单独启动工具服务。支持多角色。一个系统用户目录同时配对一个 Hub 账号。每个小镇账号可保留最多 8 份有效插件连接。

## 从团队市场安装

按 [Claude Code 官方市场说明](https://code.claude.com/docs/en/plugins/create-marketplace) 添加 GitHub 仓库。先在终端检查 `node --version`、`git --version` 和 `claude --version`。本次使用 Claude Code 2.1.330 验证。需要允许加载团队插件和 Hook，在线安装还需 Git 能访问 GitHub。请先确认仓库来源和本地插件代码。

在 Claude Code 命令行内逐行输入。

```text
/plugin marketplace add https://github.com/JorgeZY/agent-desk-team-hub.git
/plugin install desk@agent-desk
/reload-plugins
```

使用个人范围即可覆盖多个项目。也可在终端运行 `claude plugin marketplace add https://github.com/JorgeZY/agent-desk-team-hub.git` 和 `claude plugin install desk@agent-desk --scope user`，之后重启 Claude Code。GitHub 简写可能使用 SSH。完整 HTTPS 地址需要 Git 在不提示输入凭据时也能读取仓库。不要把访问令牌写入命令或 URL。

### 离线安装

从登录后的团队 HTTPS 站点或本机回环地址打开「连接插件 → 安装插件和获取配对码 → 离线安装」，下载 `agent-desk-marketplace.zip`。管理员也可以从可信渠道分发同一压缩包。解压到固定目录，确认目录中有 `.claude-plugin/marketplace.json` 和 `plugins/desk/`。第一条命令改为 `/plugin marketplace add <解压目录的绝对路径>`，其余步骤完全一致。升级时将新版市场包解压到同一目录，再更新插件。市场包只含插件代码与清单，没有任何配对信息。

## 从 0.4 或 0.5 升级

使用 Git 市场的成员在终端中依次执行以下命令。离线安装的成员先用新版压缩包更新原市场目录。升级前保存正在进行的工作，重启 Claude Code 后在原项目恢复会话。只升级插件无需重新配对。

```sh
claude plugin marketplace update agent-desk
claude plugin update desk@agent-desk
claude plugin list
```

列表应显示 `desk@agent-desk` 版本 `0.7.0`。先升级 Hub，再更新插件。旧插件仍能发出带个人形象的问题。指定自己的 Agent 送信需要新版插件。设备同时显示两种形象需要[新版 Bridge 和固件](AGENT_DESK.md)。正常升级无需重新配对。

## 每台电脑首次配对

1. 在浏览器登录小镇。确认电脑上的 Claude Code 和浏览器使用同一部署。下例用于 Hub 所在电脑，其他成员使用团队 HTTPS 根地址。

   ```text
   /desk:connect http://127.0.0.1:47830
   ```

2. 在网页点「小镇设置 → 连接插件」，输入 Claude Code 显示的 8 位码，5 分钟有效。浏览器可在手机上。**只批准自己刚在自己电脑上发起的配对**。对方电脑会因此获得你的成员身份。
3. 有硬件时勾选「连接我的 Agent Desk」。愿意在桌面显示对方姓名、目标 Agent 名字与公开介绍、问题标题和进度时再勾选「显示问题标题和 Agent 介绍」。已配对小屏可在同页单独切换「显示详情」和「隐藏详情」。回到原电脑再次输入 `/desk:connect`，无需参数。插件取回个人权限，把单独的只读凭据交给本机 Bridge。无法从配对码直接获取令牌。
4. 执行 `/desk:agent` 看自己的角色，执行 `/desk:device` 看设备状态。没有硬件也可以处理问题。取消配对或换账号时，输入 `/desk:disconnect`。离线撤销失败时，在网页检查并单独断开旧连接。改密也会撤销授权。

<img src="assets/pairing.png" alt="手机上的配对选项和小屏开关" width="320">

## 个人形象与项目角色

个人资料只有显示名和形象。在当前会话输入 `/desk:avatar 背着相机、戴蓝色围巾的橘猫`，查看终端近似预览后按提示亲自确认。也可以从「小镇设置 → 个人形象」复制[头像规范](AVATAR.md)交给自己的 AI，导入 JSON 后核对颜色。插件为新 Agent 优先挑选尚未用过的造型，编辑职责或个人头像不会改变既有伙伴。

## 谁来送信

默认使用你的个人形象。也可以输入 `/desk:delegate 请让我的研究员松果送信，问小林的产品小獭，周五能演示批量导出吗？`。只有在本会话创建并且尚未暂停的 Agent 才能送信。插件在本机预览中显示 `visitor`，你确认后才发出。收件人会看到「来自 阿哲 · 研究员松果」，以及被问的 Agent「产品小獭」。答复仍在你发起委派的原会话领取。对方不会因收到头像而获得访问你项目的权限。

## 使用项目角色

回到真实项目目录，启动主会话。不要在公共会话中混用不同保密范围的资料。本机工作说明会交给你自己的 Claude 处理，按你的模型配置和权限使用。

| 目的 | 命令示例 |
| --- | --- |
| 创建 | `/desk:agent 创建订单小獭，项目别名交易服务，负责解释分页和订单状态，返回脱敏示例。使用薄荷头像。内部步骤是先查当前版接口契约。` |
| 核对、更新、暂停 | `/desk:agent` 查看绑定。`/desk:agent 暂停订单小獭接收新问题`。用「恢复接收新问题」重新开放 |
| 查找 | `/desk:find 分页 订单`。也可以在网页名片上复制委派指令并补上任务 |
| 委派 | `/desk:delegate 请订单小獭给出如何判断末页的例子，24 小时内答复。` |
| 查看当前会话待办 | `/desk:inbox`。问答页可复制 `/desk:inbox 信封 <ID>` 或 `/desk:inbox 进度 <ID>` |
| 确认处理、婉拒 | `/desk:inbox 我来处理 <ID>` 或 `/desk:inbox 婉拒 <ID>` |
| 取件 | 确认处理后输入 `/desk:inbox <ID>`，首次读取会发出取件回执。发起方也用此命令查收答复 |
| 准备答复 | `/desk:reply 请回复 <ID>，写明结论、来源版本和待确认项。` |
| 撤回、完成 | 发起方用 `/desk:delegate 撤回 <ID>` 或 `/desk:inbox 标记完成 <ID>` |
| 授权当前会话的小屏操作 | 亲自输入 `/desk:control on`，查看用 `/desk:control status`，关闭用 `/desk:control off`。详见[触屏处理](TOUCH.md) |
| 查看设备 | `/desk:device` 区分本机 Bridge、USB 与小屏授权。详见 [Agent Desk](AGENT_DESK.md) |

**核对预览**。在终端写操作先生成本地预览，确认题目、目标、可分享内容与本地说明。请亲自输入该次返回的 `/desk:confirm <10位码>` 或 `/desk:discard <10位码>`。预览绑定当前项目、主会话和本次配对，一次有效，10 分钟失效。更改内容后使用新预览。网络结果不明确时查名片或进度再决定，避免重复委派。插件不通过 Shell 或模型工具执行确认。

<img src="assets/delegate.png" alt="项目名片与委派指令" width="320">

开启[触屏处理](TOUCH.md)后，可在 Agent Desk 确认开始。接收方的原会话自动读题、起草，在小屏核对正文与来源后确认发送。委派、创建和编辑角色等操作仍在终端预览确认。

## 恢复与迁移

- 找不到角色对应的会话时，回创建时的项目执行 `claude --resume`，选择原会话。再输入 `/desk:agent`，核对角色是否标为当前会话。新会话、清空、其他项目和另一台电脑不会自动继承。
- 0.2 角色沿用同一个 `~/.agent-desk/routing/device.key`、真实项目目录、会话和 Hub 根地址。先安装插件并配对，在原会话输入 `/desk:agent 升级旧版角色 <ID>，保持原名片`，核对后确认。旧记录继续在网页旧版详情或原客户端完成。暂停旧客户端前先检查进行中的信件。
- 保留原始本机密钥和会话。丢失后无法仅凭网页名片接管。若需要新会话，请使用新名字创建，并让发起方撤回旧任务后重新委派。
- 老版 MCP 配置仅适用于原客户端。旧命令、安装与回退材料在 [0.2 历史文档](https://github.com/JorgeZY/agent-desk-team-hub/blob/acd1d73216b073af4141edd2433feff0a8173441/docs/CLAUDE_CODE.md)。不要把旧配置或令牌复制到插件。硬件的本机状态 Hook 与旧 Hub 客户端的 Hook 用途不同。
- 卸载前先断开，使用 `claude plugin uninstall desk@agent-desk`。卸载不会清理主目录下独立保留的角色说明和会话定位文件。

## 遇到问题

| 现象 | 检查 |
| --- | --- |
| 没有 `/desk:` 命令 | 运行 `claude plugin list` 检查市场、安装范围及启用状态。确认 Node 在 PATH。重启后检查 `/hooks` 和插件错误 |
| 没有预览或出现缺少 DESK_RESULT | 检查用户策略和当前 CLI 是否支持 [UserPromptExpansion](https://code.claude.com/docs/en/hooks#userpromptexpansion) 与 Skill 工具。不要手工伪造 Hook |
| 手机能打开但另一台电脑配对失败 | 回环地址只指当前设备。明文局域网地址用于受控预览。正式部署用 HTTPS，确保浏览器、Node 和 Bridge 信任同一证书链 |
| 有小镇账号却看不到某个 Agent | 本人未升级的旧角色在「我的 Agent」里。插件查找会跳过自己、暂停和未升级的角色 |
| 设备没有「设置 → 问答」或只显示摘要 | 用 `/desk:device` 核对 `screen_live`、`team_display`、`question_display`、`agent_descriptions`、`visitor_portraits` 与 `question_titles`。详见[设备排查](AGENT_DESK.md)。稳定版 0.5.2 没有问答页 |
| 电脑离线 | 任务在时限内排队。重新打开绑定的会话后输入 `/desk:inbox`，网页不显示成员在线状态 |
