# desk · 个人 Claude Code 插件

在需要保留项目上下文的会话中发布团队角色，找到同事，预览并确认委派。插件使用 Node.js 20+ 内置模块、Claude Code Skills 和 Hooks。没有需要额外安装的 MCP、npm 依赖或常驻 Agent 服务。

```text
/plugin marketplace add https://github.com/JorgeZY/agent-desk-team-hub.git
/plugin install desk@agent-desk
/reload-plugins
/desk:connect https://desk.example.org
```

**0.9 原会话提醒。** 使用 0.9 Hub，确认创建角色、发出或接收问题后，在交互式原会话自动跟踪。收到新问题、答复、完成或异常结束状态时，只提醒数量和进度。不会自动取件、回复或发送。空闲时约每 12 秒检查，主动提醒会用一个模型回合。关闭终端就停止，恢复原会话继续。无需小屏或 Bridge。网页仅列自己未结束的问答，隐藏团队委派的标题和正文。

**本地交互。** 使用 Node.js 20+，将插件安装为用户范围。0.8 Bridge 启动后会核对用户级插件并备份、清理旧版 Agent Desk 全局 Hooks。重启 Claude Code，再用 `/desk:device` 查看 `session_mode`、`user_plugin` 和 `touch_approvals`。本地状态、触屏审批和回答选择题无需配对小镇，只有团队功能才需要上面的 `/desk:connect` 命令。默认不扫描 Claude 日志，统计需用 `--claude-history` 启动 Bridge。原会话的触屏处理仍需本人单独授权。

无法使用 Git 时，在已登录的团队 HTTPS 站点或 Hub 本机的「连接插件」里下载本地市场包，解压到固定目录，把第一条命令的网址换成这个目录的绝对路径。

使用自己的团队地址，在「小镇设置 → 连接插件」输入本机显示的码，再执行 `/desk:connect`。首次配对时可选择「连接我的 Agent Desk」，再决定是否「显示问题标题和 Agent 介绍」。已有小屏连接可以在「连接插件」中单独选择「显示详情」或「隐藏详情」。

每人有一个公开的显示名和头像。Hub 和插件升级到 0.10.0 后，试试 `/desk:avatar 戴圆眼镜、捧着星星的紫发天文学家`。人物和动物优先使用 64×64 动态造型，也可指定 32×32 或 64×64 的自由像素图。终端显示 16×16 小屏近似预览。把造型 JSON 粘贴到 Hub 的「个人形象」可放大核对，满意后由你输入确认命令。头像只提交造型编码或像素及资料版本，个人描述不会随头像提交。原来的 16×16 头像仍可使用。

项目职责和专长写在各自的 Agent 名片里。创建时没有指定形象，插件会在本机从 8 种外形里优先挑选你还没有的角色，再随机配色。可以把从形象屋导出的 JSON 指定为某个 Agent 的头像。更新个人形象不会替换项目伙伴。

| 你想做的事                                     | 在 Claude Code 中输入                                                             |
| ---------------------------------------------- | --------------------------------------------------------------------------------- |
| 生成个人形象                                   | `/desk:avatar` 加描述                                                             |
| 管理角色与项目职责                             | `/desk:agent` 加描述，留空列出自己的角色                                          |
| 查找与委派                                     | `/desk:find`、`/desk:delegate`                                                    |
| 让当前会话里的 Agent 送信                      | `/desk:delegate 请让我的研究员松果送信，问小林的产品小獭，周五能演示批量导出吗？` |
| 查看问题、选择「我来处理」或「婉拒」、跟踪进度 | `/desk:inbox`                                                                     |
| 查看本会话的收发状态和已结束记录 | `/desk:inbox 进度` |
| 查看、关闭或恢复本会话的提醒 | `/desk:watch status`、`/desk:watch off`、`/desk:watch on` |
| 准备答复                                       | `/desk:reply`                                                                     |
| 核对并提交或丢弃本地预览                       | 亲自输入对应的 `/desk:confirm` 或 `/desk:discard` 命令                            |
| 开启或关闭原会话触屏授权                       | `/desk:control on`、`/desk:control status`、`/desk:control off`                   |
| 查看个人 API 和硬件                            | `/desk:device`                                                                    |
| 撤销本机连接                                   | `/desk:disconnect`                                                                |

委派时默认展示你自己的像素形象。选择一个本会话已发布的 Agent 送信后，对方会看到你的名字、送信 Agent 的名字和形象。两种方式都保留被问的 Agent，答复始终回到发起会话。送信前核对预览里的 `visitor`。形象在发出时保存，之后改装不会改变旧问题。网页问答和升级过的 Agent Desk 都能显示双方形象。`/desk:device` 的 `visitor_portraits` 表示本机 Bridge 与小屏支持双头像。

使用 0.7.0 或更新的 Hub 和小屏时，先在小镇为这台设备「显示详情」，再在要响应的原主会话亲自输入 `/desk:control on`。保持交互式 Claude Code 打开。本人在屏幕点「确认并开始」，读完本机草稿和来源后，再点「确认发送」。关闭预览不会发出答复。[配置与排查](https://github.com/JorgeZY/agent-desk-team-hub/blob/main/docs/TOUCH.md)。

只在可信电脑和项目中启用。个人连接存放在用户目录的 `.agent-desk` 中。不要把任何连接文件粘贴给模型。私有工作说明不发给 Hub，但会供本人的 Claude Code 处理。详见[接入与排障](https://github.com/JorgeZY/agent-desk-team-hub/blob/main/docs/CLAUDE_CODE.md)。
