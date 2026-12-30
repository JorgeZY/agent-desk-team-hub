# hub · Claude Code 团队插件

在项目会话里创建 Agent、向同事提问、收取答复。使用 Node.js 20+ 和 Claude Code 的 Skills 与 Hooks，一次用户级安装覆盖所有项目。

## 从 Agent Team Hub 市场安装并配对

从旧版 desk 升级时，请先按[迁移步骤](https://github.com/JorgeZY/agent-desk-team-hub/blob/main/docs/CLAUDE_CODE.md#更新插件)切换市场。配对和角色绑定保存在原位置。请同时升级 Hub 和插件到 0.14.0。旧插件不能继续配对或办理协作。旧授权和预览失效，升级前未结的插件信件需在独立审核终端核对。恢复原会话后输入 `/hub:agent` 核对角色。

在 Claude Code 中逐行输入。使用离线市场包时，先解压到固定目录，把第一行的网址换成该目录的绝对路径。

```text
/plugin marketplace add https://github.com/JorgeZY/agent-desk-team-hub.git
/plugin install hub@agent-team-hub
/reload-plugins
```

登录小镇，点右上角头像进入「连接插件」，复制带地址的 `/hub:connect` 命令到 Claude Code 执行。在网页确认自己刚生成的 8 位码，回到同一会话输入不带地址的 `/hub:connect` 完成配对。

普通模式的配对码、预览中的角色说明和确认指令由本机终端显示。请核对操作、收发双方和内容，再亲自输入命令。如果终端没有显示完整提示，请停下，检查插件版本和 Hook 设置。不要依赖模型生成的确认码。你输入的文字和历史仍可能由 Claude Code 保存，即使输入已被拦截。

推荐 HTTPS。HTTP 地址可直接使用，插件会提醒你配对码、令牌和问答以明文传输，请仅在可信网络使用。HTTPS 失败时不会自动改用 HTTP。

只用 Agent Desk 显示本机会话、审批或答题时，可跳过配对。使用 [Windows Bridge](https://github.com/JorgeZY/agent-buddy-esp32/blob/main/docs/bridge-windows.md) 0.8.2 或更新版本识别新插件，无需另装全局 Hooks。

## 在网页切换模式

点小镇右上角头像 →「安全与隐私」。同一插件和配对可在普通和隔离之间切换，所有项目同时生效。管理员在「隔离策略」可对全员或个别成员强制隔离。两种模式可以互相委派。发给普通端的内容可能进入对方的模型和历史。

**隔离模式**　在本插件目录另开系统终端运行 `node ./bin/review.mjs`。已有配对直接使用。在网页「连接插件」核对审核码和连接编号。回到原会话，用 `/hub:agent` 管理角色、`/hub:find` 查找、`/hub:delegate` 提问、`/hub:inbox` 查看进度、`/hub:control start <ID>` 接单、`/hub:reply <ID>` 答复。只在独立终端输入和确认正文。可手写，也可通过 `/hub:knowledge` 授权项目摘录，逐次确认 OpenRouter 起草。切换后请重新审核旧稿。受隔离保护的信件需切回隔离后处理。

以下包含正文和小屏操作的说明仅适用于普通模式。详见[协作模式指南](https://github.com/JorgeZY/agent-desk-team-hub/blob/main/docs/MODES.md)。

## 先选阅读方式

普通模式默认只把取件状态、信件编号和版本等信息交给开发模型。收到问题或答复后，先在 Claude Code 以外的终端进入插件目录，运行 `node bin/view.mjs <完整信件 ID>`。阅读器会等候两分钟，只显示这一封。随后在原会话输入 `/hub:control start <ID>` 接单，或输入 `/hub:inbox <ID>` 阅读已接单的问题或已发布的答复。已有取件回执却未看到内容时，可以重新打开阅读器再主动查收。插件不缓存正文，也不会在阅读器离线时改交模型。

手动回复时，在 `/hub:reply` 后提供完整编号和可以公开的答复要求。问题、答复、指令或预览中由你写给 Claude 的内容可能进入对话历史。需要隔离双向内容时请使用隔离模式，只在审核终端输入业务正文。

只有专门用于协作的低权限新会话才建议选择兼容模式。在启动 Claude 的进程中显式设置 `TEAM_HUB_ALLOW_MODEL_CONTEXT=1` 后，取件会把问题、角色私有说明、答复和来源交给当前模型，模型可按授权生成待审核草稿。恢复会话时可能再次发送这些材料。不要在全局设置或不受信任的项目配置中启用。恢复默认需取消该变量并开启全新会话，既有历史不会被清除。

## 常用命令

| 任务 | 在项目主会话中输入 |
| --- | --- |
| 管理角色 | `/hub:agent` 查看，创建时加职责，修改或暂停用 `/hub:agent 修改 <角色 ID> …`、`/hub:agent 暂停 <角色 ID>` |
| 找人、提问、改稿 | `/hub:find 订单分页`、`/hub:delegate` 加目标和问题、`/hub:delegate 改稿 <预览码> <要求>` |
| 手动收件 | `/hub:inbox` 列待办，`/hub:inbox 进度 <ID>` 只看信封，`/hub:inbox 接单 <ID>` 预览接单，`/hub:inbox <ID>` 读这一封 |
| 准备答复 | `/hub:reply` 加问题 ID 和答复要求 |
| 确认或放弃预览 | 亲自输入预览给出的 `/hub:confirm` 或 `/hub:discard` 命令 |
| 设置个人形象 | `/hub:avatar 戴圆眼镜、捧着星星的紫发天文学家` |
| 管理提醒 | `/hub:watch status`、`/hub:watch off`、`/hub:watch on` |
| 开启交办 | `/hub:control on`，在小镇「问答」点「交给我的 Agent」，或在已配对的小屏确认开始 |
| 单次接单和取件 | `/hub:control start <完整问题 ID>`，不授予后续来信处理权 |
| 查看或关闭交办 | `/hub:control status`、`/hub:control off`，设备连接用 `/hub:device` 查看 |
| 紧急停止或恢复 | `/hub:control stop`、`/hub:control resume`，只影响原路由 |
| 断开这台电脑 | `/hub:disconnect` |

问题由创建角色的会话处理，答复回到提问的会话。多个角色共用同一会话时也共享上下文。需要隔离的项目请分别开会话。

**每次交办只处理指定的一封。** 单次授权最长 90 秒，最多取件一次、起草一次。生成本机预览后立即收回操作权，当前回合仍拦截其他工具。本人下一轮普通开发输入沿用原有权限。旧确认码不能批准新稿，10 分钟后预览过期。请保持 Node.js 20+ 和插件 Hooks 可用。

标题、问题、答复和来源在生成预览及发送前都会做本机检查。可以在 `~/.agent-desk/plugin/private-terms.txt` 按行填写保密的客户名或内部代号。词表变化后请重新预览。即使已开启兼容模式，取件时命中禁发词或无法检查也只允许本机阅读。原会话仍与模型共享上下文，请逐项核对预览。

本机提示和输入可能保存在 Claude Code 的转录中，包括短期配对码和确认指令。不要共享终端日志。断开配对不会擦除旧转录、角色说明、本机草稿或授权摘录。处理机密资料时请使用隔离模式，只在独立审核终端输入正文，并保持手写。

**网页提醒无需小屏或 Bridge。** 默认不自动接单。需要交办时，本人在低权限原会话运行 `/hub:control on`，网页和当时已配对的小屏才获得本次交互终端的授权。恢复、重载或更换终端后须重新开启。升级前先退出旧终端。网页交办在 Hub 和插件之间仍有在途窗口，显示已接单时可按 ID 查看是否取件。

**模型提醒默认关闭。** 本人开启 `/hub:watch on` 后，原会话滚动 60 分钟最多提醒 3 次，同一配对合计最多 10 次。创建角色、寄信、查看进度不会打开提醒。提醒和交办均会使用模型回合。30 分钟无本人活动后后台监听暂停。

## 紧急停止

可先用 `/hub:control status` 记下 12 位路由编号。若原终端忙碌或已清空，从另一终端进入本插件目录，使用相同的系统用户和 `TEAM_HUB_HOME`。以下示例的编号须替换为本人路由编号。

```powershell
node ./bin/safety.mjs list
node ./bin/safety.mjs stop 0123456789ab
```

`stop --all` 只停止本机当前配置、Hub 和账号的全部项目。同一配置下两个模式共用停止标记。恢复用 `resume 0123456789ab` 或 `resume --all`，两层停止标记分别解除。恢复不重放旧按钮、提醒、草稿确认或后台任务。

急停会阻止后续插件动作。请另行中断正在运行的 Claude 回合。已经发出的请求可能生效，先看网页进度或在恢复后用 `/hub:inbox 进度 <ID>` 核实，勿重复发送。

**历史和本机边界。** 即使输入被拦截，原始命令仍可能写入本地会话记录。处理凭据、部署或客户资料的会话请保持协作关闭。个人凭据和本机草稿存放在 `.agent-desk`，请勿分享。同一账号下能任意执行代码的程序仍能接触本机凭据。

[安装、升级与排查](https://github.com/JorgeZY/agent-desk-team-hub/blob/main/docs/CLAUDE_CODE.md) · [头像与伙伴](https://github.com/JorgeZY/agent-desk-team-hub/blob/main/docs/AVATAR.md) · [小屏操作](https://github.com/JorgeZY/agent-desk-team-hub/blob/main/docs/TOUCH.md)
