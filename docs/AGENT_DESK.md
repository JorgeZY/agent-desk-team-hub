# Agent Desk 个人 API 与 USB 小屏

[硬件源码和构建步骤](../hardware/README.md) 对应 JC4827W543C 的 480×272 LVGL 共用界面。硬件仓库版本为 `windows-v0.7.0`。旧版摘要、角色及来访头像的协议保留，触屏处理另行协商 `TEAM_OPS=1`。

![模拟器原始分辨率的设置](assets/desk-settings.png)
![模拟器原始分辨率的 Agent 代送详情](assets/desk-lvgl.png)

[带声音效与触控演示，约 18 秒](assets/agent-desk-questions.mp4) · [静态六帧](assets/desk-flow.png)

## 在原会话生成答复

[完整配置和操作](TOUCH.md) · [触屏流程截图](assets/desk-review.png)

打开 `/desk:control on` 后，`SessionStart` 和 `Stop` 让当前交互式进程保持一个异步监听。`UserPromptSubmit` 标记忙碌。Bridge 只在有问答能力、授权详情、当前 USB 在线且没有本机审批时启用操作。`/desk:control off` 随时关闭。原会话和 Bridge 均离线时，Hub 继续按原时限保留委派。

1. 插件在本机 `POST /api/v1/personal/relay` 登记临时按钮。Bridge 返回设备投影标记和来信阶段。`POST /api/v1/plugin/desk` 只接受插件凭据与原会话证明。按 `stream` 限定同一插件配对的授权屏幕，再用最近六条来信匹配身份、角色、时限和版本。
2. USB `team.feed.in[].op` 仅含 `action` 和可选的 `ticket`。`start`、`queue`、`review` 是可按的操作。其余为排队、唤醒、读取、发送和失败提示。ESP32 回传 `team <32位十六进制凭证> start`。忙碌时，仅在内存保留最多两分钟。同一会话、同一设备连接、同一问题和版本才可在本轮结束后继续。
3. 插件复核状态，首次确认时提交 `accept`。`asyncRewake` 以退出码 2 和固定指令唤醒所属进程。模型通过 `desk:run` 执行 `read` 和 `reply`。后者只写入本机草稿，确认码不会传到 Bridge。
4. 点击 `review` 才会附加 `team.feed.review`，包含匹配题目的 `ticket`、独立的 `send` 凭证、`answer` 和 `source`。正文和来源在一个共享 PSRAM 缓冲中，按 UTF-8 字宽分页。`close` 只退出阅读。完整读到最后才能点击 `send`。USB 回包只带动作和短期凭证，无法指定收件人、附加文字或执行任意操作。
5. 插件核对最新摘要并原子领取该草稿，发往原目标。Hub 在同一写事务中复核小屏授权、当前行、角色、过期和版本。网络不明时不自动重试。收件人最终收到的正文和来源与预览一致。草稿修改、解绑或断线会使旧按钮失效。

`desk_relay.py` 使用与审批通道隔离的 `team-request` 和 `team-result` HMAC 范围、随机数、时戳、设备连接代次及活动租约。仅应用于同一可信本机，不能防御掌握本地用户权限或能伪造 USB 收发的进程。Bridge 的 GET 接口、诊断与落盘快照都不包含私有预览。插件预览和 Claude 历史受本机账号保护。

## 使用方法

1. 按[插件说明](CLAUDE_CODE.md)在「小镇设置 → 连接插件」配对，勾选「连接我的 Agent Desk」与「显示问题标题和 Agent 介绍」。已有设备可在同页点「显示详情」。共用工位可随时「隐藏详情」，下一次同步生效。
2. 安装这版 Bridge 并接入对应固件。设备打开「设置 → 问答」。未开启详情时保留最多三张待办摘要。设置上的数字表示需要本人处理的总数，两个列表的数字表示本次可见的记录数。
3. 每个方向按变更时间保留最近 6 条已发问题，每页 3 条。点箭头或滑动切页。历史记录在网页「问答」中查找。

| 入口 | 详情顶部 | Agent 名片 | 问题与进度 |
| --- | --- | --- | --- |
| 问我的 | 来自 小林 | 我的「产品小獭」和它负责的工作 | 周五能演示批量导出吗？ |
| 问我的，指定 Agent 送信 | 来自 阿哲 · 研究员松果 | 我的「数据团子」和它负责的工作 | 新用户留存怎么计算？ |
| 我问的 | 发给 小林 | 小林的「法务小麦」和它负责的工作 | 活动海报可以对外发布吗？ |

默认显示个人头像。使用 `/desk:delegate 让我的研究员松果送信，问数据团子，新用户留存怎么计算？` 时，收件人看到阿哲的名字和松果的形象。点开详情时，左上角是对方，名片是被问的 Agent。对方随后换装不会替换已发问题的送信形象。发件人的屏幕始终显示接收成员及其 Agent。

![两次委派通过 Bridge 串口替身送入 LVGL，第一条为小林的自定义机器人，第二条由研究员松果送信](assets/desk-visitors.png)

名片保留提问时的角色名与公开职责。出现箭头时，点名片可翻页查看完整介绍。「返回」回到刚才的问题。网页示例见[问我的](assets/question-in.png)和[我问的](assets/question.png)。问题区显示最长 60 字的标题，下面标明进度。让插件在标题中写清实际问题，敏感材料与详细背景留在正文中。
4. 「待确认 → 已确认 → 处理中 → 已答复 → 已完成」分别对应发出、接受处理、在绑定会话首次读取、发布答复、发起方确认。已婉拒、已撤回与已过期单独显示。不用触屏时回原项目会话用 `/desk:inbox` 选择「我来处理」或「婉拒」。触屏开始与发送独立于 Claude 工具审批。

## 默认只读路径

```text
个人 Claude Code 的 desk 插件 ── 已确认的操作 ──▶ 团队 Hub
          │                                        ▲
          └─ /desk:device ─▶ 本机个人 API           │ 只读拉取
                             同一个 Bridge ─────────┘
                                  └─ USB ─▶ 个人小屏
```

- 一台电脑共用一个用户级 Bridge。每个项目会话拥有自己的角色和委派权限。一个人的角色可共享一台小屏，待办按账号聚合。
- 插件配对时本人可选小屏。插件把独立授权写到 `~/.agent-desk/desk-link.json`，Bridge 在后台读取。配置了 `TEAM_HUB_HOME` 时双方应使用同一目录。设备没有 Wi-Fi 凭据或团队令牌。
- 在插件中输入 `/desk:device`，只查询 `http://127.0.0.1:47824/api/v1/personal`。自定义端口使用 `AGENT_DESK_PORT`。Bridge 沿用 Host 和浏览器来源检查，信任本机进程。不要把此端口、`/status` 或原始快照暴露到网络。
- Windows 使用 v0.7.0 `AgentDeskBridge.exe --no-codex-auto --serial-port COM3`，把串口换为实际设备。只验证个人 API 可以省略串口参数。要使用原有本机 Claude 会话监控与工具权限交互，再按需单独安装 `--install-claude-hooks`，重启 Claude Code。只看团队待办无需额外安装状态 Hook。

个人 API 返回如下。

```json
{"v":1,"claude":{"online":2,"waiting":1},"usb":{"live":true,"team":true,"feed":true,"descriptions":true,"portraits":true,"control":true},"team":{"state":"ready","pending":3,"topics":true}}
```

`usb.control` 对应插件的 `desk_control`。设备不支持触屏时可省略。`ready` 说明本机读到了 Hub 摘要。`usb.live` 为实时 USB 能力，`usb.team` 代表已读到支持小镇的固件报告。`unpaired`、`offline`、`revoked` 分别表示未配对、连接或配置失败、授权失效。`usb.feed` 和 `team.topics` 分别表示固件支持问答和本机已收到标题，在 `/desk:device` 中显示为 `question_display` 和 `question_titles`。`usb.descriptions` 对应 `agent_descriptions`，仅表明当前 Bridge 和设备都能显示公开介绍。旧版字段缺失时视为不支持。这个 API 只返回计数和状态。设备联机情况只供本人在本机排查。

`usb.portraits` 对应 `/desk:device` 的 `visitor_portraits`。它表示 Bridge 收到设备的双头像能力，实际来访形象还需要 Hub 提供。未授权标题时仍可在三个待办卡位看到来访者。

## 从 Hub 到设备

1. `bridge/desk_personal.py` 独立线程每 10 秒请求一次 `GET /api/v1/desk`，单次套接字超时 3 秒。仅允许本机 HTTP 或可信 HTTPS，拒绝重定向。失败时清空摘要，按 2–60 秒退避。缓存超过 25 秒失效。遇到 401 或 403 等待凭据轮换。未配对时没有团队网络请求。
2. [desk.py](../hub/desk.py) 输出兼容摘要 `team.v,owner,pending,slots`。原版最多 2048 字节和三项待办，`accept` 待确认、`reply` 待回复、`review` 收到答复、`send` 为旧草稿。标题权限按设备独立保存。只有已授权的只读凭据加 `X-Desk-Feed: 2` 才返回 `team.feed`。旧版列表响应上限 12288 字节。另带 `X-Desk-Details: 1` 时可附带公开介绍 `mission`，最长 240 字，响应上限 24576 字节。旧记录缺少介绍时该字段省略。只读凭据协商 `X-Desk-Portraits: 1` 可增加 `peer_avatar` 和可选的 `peer_agent`，预算相应为摘要 4096 字节、含列表 32768 字节。具体字段见 [API](API.md)。标题不超过 60 字。问题正文、答复、路径、会话和真实信件 ID 都不会下发。
3. Bridge 按允许字段重建内容并去掉 `owner`。`desk-live.json`、`/status` 和个人 API 不提供 `feed`、`peer_avatar`、`peer_agent`。只有设备同时报告 `TEAM=1` 和 `TEAM_FEED=2` 时才会经 USB 送出标题。另外报告 `TEAM_DESC=1` 才会接收介绍。`TEAM_PEER=1` 独立协商来访形象。空间紧张时依次省略来访图案与代送名字、介绍、问答列表、待办摘要。恢复或有本机触摸交互时，原有会话和本地审批优先。Web 端不模拟设备。
4. `simulator/src/demo_source.c` 检查数组上限、重复标记、阶段、UTF-8、标题和介绍长度与像素。来访形象缺失或损坏时丢弃这张图和相应代送名字，其他数据继续显示。其余问答字段验证失败仅清空问答部分。`live_source.c` 负责过期。`agent_ui.c` 管设置入口，`desk_views.c` 管收发列表、翻页、按标记保持选中项和详情。列表在新快照中重排时不会把详情切换成另一条。视图状态使用外部内存，受限配置按 LVGL 320 KiB 堆验收。

### 一个代送问题的两张图

```text
阿哲在项目会话选择「研究员松果」送信
    → /plugin/send 传入目标数据团子和送信角色各自的 ID、版本
    → Hub 校验身份及绑定，保存两张图、代送名和目标角色快照
    → 收件人 Bridge 只读取本人已授权的 /desk 投影
    → team.feed.in[]   peer=阿哲        peer_agent=研究员松果
                       peer_avatar=松果  agent=数据团子   avatar=团子
    → USB 按设备能力投递，另行开启触屏后可操作
```

当前协议沿用 `team.v=1`，在旧字段 `avatar` 之外新增第二组可选字段。旧 Bridge 只请求旧投影，旧固件只收到已声明支持的字段。无需传图床地址、图片文件或新的会话标识。列表和桌面通知复用三块 32×32 的 ARGB8888 缓冲区，共 12 KiB，分配在 PSRAM。问答页复用现有的三张主精灵绘图缓冲区，悬浮通知不改写本机会话图像。

### 新问题和答复的提醒

- Hub 使用最后一次收到的发布或答复事件生成稳定的 `notice`，不直接把第一行当作新消息。`stream` 绑定当前授权。首次连接、断线重连、授权变化和重复同步只建立基准。关闭已读的问题不会让旧问题重新响起。
- `desk_sound.c` 检测同一数据流的标记变化。新问题沿用等待提醒开关，新答复沿用完成提醒开关。各自使用不同的合成音色节奏，遵循音量、静音和离席静音。本机审批优先。主屏和时钟有持续约 5 秒、可点开的信封动画。新问题由来访者送到 Agent 身边，答复时反向飞回。音频按每次同步最多一次合并，批量到达时请看列表。
- 标题关闭、授权失效或设备未协商问答能力时，不会以标题形式提醒。显示层沿用会话标题的 GB2312 字库，额外覆盖 6763 个汉字。未收录的生僻字或 emoji 会以占位符显示。

### 像素映射

内置形象的键为 `fox`、`raccoon`、`chick`、`snow`、`panda`、`mint`。[网页画像](../hub/web/portraits.js)为 32×32，导出与硬件使用 [sprites.js](../hub/web/sprites.js) 的 12 份 16×16 图案。动物名称由新版 Bridge 展开，其余头像直接传像素。[个人形象](AVATAR.md)可以导出标准 JSON，也可在 Claude Code 用 `/desk:avatar` 生成。

自定义 `avatar` 是 256 位小写十六进制**字符串**，每个字符对应一个像素，逐行从左上到右下，`i = y * 16 + x`。`0` 为透明，`1` 至 `f` 为调色板索引。不接受空白头像、任意 URL、SVG 或脚本。导出包装见 [robot.json](assets/robot.json)，只含 `format` 与 `pixels`。

```text
0 transparent   1 #38283e   2 #70516b   3 #be6964
4 #e45632       5 #ff9851   6 #ffcf60   7 #fff2ca
8 #fffefa       9 #8bdc94   a #31977b   b #2e5363
c #62c3db       d #6175b4   e #b482d5   f #f893ac
```

设备每两像素压入一个字节，左侧占高四位，每个角色的像素数据为 128 字节。使用现有面板颜色处理。

## 从原仓库的哪里读起

| 层次 | 原仓库固定版本 | 阅读要点 |
| --- | --- | --- |
| Claude Code 本机事件 | [desk_bridge.py 的 settings](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/bridge/desk_bridge.py)、[desk_native.py](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/bridge/desk_native.py)、[Windows hook](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/bridge/desk_hook_win.c) | 一个用户级 Bridge 覆盖本机项目。Windows 原生路径使用命名管道，普通事件异步。原生路径的 Stop / SessionEnd 同步送达以减少进程退出时的丢失，慢的 Python 回退有差异。 |
| 快照与本机 HTTP | [DeskStore.snapshot 和 DeskServer](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/bridge/desk_bridge.py)、[主循环](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/bridge/desk_bridge.py) | 默认 `127.0.0.1:47824`，本机 POST `/hook`、`/context`、`/interaction`，GET `/status`、`/device`、`/diagnostics`。主循环约 0.5 秒一次。 |
| 本地批准与问答 | [desk_interaction.py](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/bridge/desk_interaction.py)、[待处理表](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/bridge/desk_interaction.py) | `PermissionRequest` 和 `PreToolUse/AskUserQuestion` 走同步处理。有本地签名、同时最多 8 条、内部等待约 25 秒、hook 超时 30 秒。 |
| USB 收发 | [DeskDevice.publish](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/bridge/desk_bridge.py)、[协议常量](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/bridge/desk_bridge.py) | 读取设备能力、压缩快照、裁减可选数据、处理返回行、分块写入。 |
| 硬件入口 | [agent_desk_device.ino](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/agent_desk_device/agent_desk_device.ino)、[回包与设备报告](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/agent_desk_device/agent_desk_device.ino)、[串口解析](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/agent_desk_device/agent_desk_device.ino) | JC4827W543C 的 480×272 屏、PSRAM、GT911 触摸与 LVGL。固件另有时钟、雷达和声音状态，团队协作不需要上传它们。 |
| 共用 C 模型 | [agent_model.h](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/simulator/src/agent_model.h)、[demo_source.c](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/simulator/src/demo_source.c)、[live_source.c](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/simulator/src/live_source.c) | PC 模拟器和设备共用模型及 JSON 解码。`agent_source_parse_live_frame` 先解到暂存模型，`live_source_accept` 再检查时序并应用。 |
| 屏幕与导航 | [agent_ui.c](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/simulator/src/agent_ui.c)、[desk_views.c](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/simulator/src/desk_views.c)、[视图分支](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/simulator/src/desk_views.c) | `DESK_TEAM` 已表示一个本地会话的子代理，`DESK_CITY` 显示本地会话街景。`DESK_HUB` 单独负责团队问答。 |

若要改真机，请从 `agent_desk_device/` 和 `simulator/src/` 开始。仓库中的早期 `agent_buddy/` 项目及旧二进制不能作为本方案的固件基线。

## 当前串口约束

- 串口配置 115200。Bridge 通过 `ping` 等待以 `DESK/1 PSRAM=` 开头的 ASCII 能力行，最长 512 字节。典型标志包括 `LIVE=1`、`CAPACITY=30`、`CLOCK=1`、`MODEL_TOKEN_HISTORY=1`。具备触摸交互时可有 `INTERACTION=1`。各能力按实际报告判断。触摸统计与坐标移至 `TOUCH/1` 行，避免计数增长导致旧 Bridge 丢弃主报告。
- Bridge 以紧凑 UTF-8 JSON 加一个换行发帧。整帧上限 128 KiB，常量包含单次写块 2048 字节、块间暂停 4 ms。128 KiB 是上限，不能按这个大小持续刷新。
- `generated_at_ms` 是本机快照时钟。`sessions` 容纳 3 个主卡位，`overflow_sessions` 容纳其余会话，总计最多 30 个。`daily_completed`、`daily_tokens`、`token_history` 和 `interactions` 按数据与能力可选。工具预览可能含项目名、路径和参数，禁止把这个快照作为团队心跳上传。
- [过期窗口](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/simulator/src/live_source.h)为 10 秒。同时间或更旧的快照会被丢弃。文件输入还会过滤明显超前的时间戳。打开新页面时不得让旧数据或待决操作复活。
- 设备现有返回行形如 `interaction <id> allow`、`deny`、`handoff` 或 `answer <masks>`。这条通道解决本机工具权限与选项，不能承载团队信件。当前 Hub 没有串口写入接口。

## 验证和真机验收

- [跨仓库触屏测试](../tests/test_desk_control.py) 将 `TEAM_HUB_DESK_TOUCH` 指向硬件仓库构建出的 `hub-device-tests`。实际的 LVGL 触摸事件生成 USB 回包，使用临时端口和测试账号，覆盖查看来源、旧按钮、重复投递及确认发送。

- [跨仓库测试](../tests/test_personal_api.py) 启动真实 Hub 与真实 Bridge HTTP 服务，在隔离目录完成配对、委派、只读同步、状态查询以及撤销。
- 硬件仓库用 `python -m unittest discover -s bridge` 检查本机请求、过滤、退避、旧固件和模拟串口。构建模拟器后执行 `ctest --test-dir simulator/build --output-on-failure`，本机快照仅包含摘要。完整测试使用 `simulator/tests/hub-questions.json`。将 `AGENT_HUB_CAPTURES` 设为已存在的空目录后执行 `ctest --test-dir simulator/build -R simulator-behavior --output-on-failure`，会在该目录输出 10 帧/秒的 PPM 图像和单声道 16000 Hz 的 `desk.s16le`。文档演示来自这套触摸回放与 PCM。为方便在手机上分辨两声提示，视频音轨提高了 18 dB，固件音量保持原值。未采集实体扬声器。
- v0.7.0 固件已编译，尚未刷入实物。真机需要检查 USB 能力和重连、设置页入口、收发切换、长介绍翻页、详情返回和刷新、信封、实机音量和离席静音、拥挤快照下本地工具批准优先、撤销后摘要清空。保留原始固件与设置备份，不以模拟器截图代替真机结果。
