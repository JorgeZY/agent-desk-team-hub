# Agent Desk 个人 API 与 USB 小屏

[硬件补丁和复现步骤](../hardware/README.md) 对应 JC4827W543C 的 480×272 LVGL 共用界面。基线是 0.5.2，补丁加入 `TEAM=1` 协议和开发版 Bridge。稳定版发布包中没有此入口。

![模拟器原始分辨率的设置](assets/desk-settings.png)
![模拟器原始分辨率的小镇信箱](assets/desk-lvgl.png)

## 三条彼此独立的路径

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
- Windows 使用补丁版 `AgentDeskBridge.exe --no-codex-auto --serial-port COM3`，把串口换为实际设备。只验证个人 API 可以省略串口参数。要使用原有本机 Claude 会话监控与工具权限交互，再按需单独安装 `--install-claude-hooks`，重启 Claude Code。只看团队待办无需额外安装状态 Hook。

个人 API 返回如下。

```json
{"v":1,"claude":{"online":2,"waiting":1},"usb":{"live":true,"team":true},"team":{"state":"ready","pending":3}}
```

`ready` 说明本机读到了 Hub 摘要。`usb.live` 为实时 USB 能力，`usb.team` 代表已读到支持小镇的固件报告。`unpaired`、`offline`、`revoked` 分别表示未配对、连接或配置失败、授权失效。网页上的「Bridge 同步中」只检查小屏凭据最近使用时间，不能证明屏幕已点亮。

## 从 Hub 到设备

1. `bridge/desk_personal.py` 独立线程每 10 秒请求一次 `GET /api/v1/desk`，单次套接字超时 3 秒。仅允许本机 HTTP 或可信 HTTPS，拒绝重定向。失败时清空摘要，按 2–60 秒退避。缓存超过 25 秒失效。遇到 401 或 403 等待凭据轮换。未配对时没有团队网络请求。
2. Hub 的 [desk.py](../hub/desk.py) 按个人账号过滤，仅传 `team.v`、`owner`、`pending` 与 `slots`，最多 2048 字节。Bridge 忽略 owner，从允许字段重新构造最多三项。每项为阶段、最长 10 字的协作人、角色简称和头像。`accept` 待接单，`reply` 待回复，`review` 收到答复，`send` 只用于旧草稿。
3. `DeskStore.snapshot` 在现有串口预算内附加可选 `team`。`DeskDevice.publish` 只对已报告 `TEAM=1` 的设备发出。恢复、帧空间不足或有本机交互时优先保留原有功能。插件不会上传其他会话、活动、令牌统计、雷达或声音状态。
4. `simulator/src/demo_source.c` 解析，`live_source.c` 处理断连清空。`agent_ui.c` 加入设置入口和提示点。`desk_views.c` 绘制静态三卡页。异常 team 字段只影响团队摘要。网页的 [小屏模拟](assets/agent-desk-preview.png) 使用同一摘要和独立 Canvas 画法。本文顶部图来自真正的 LVGL 模拟器。
5. 打开设备「设置 → Hub」。只有当前摘要可用时出现入口。在原项目会话用 `/desk:inbox` 处理。小屏不展示任务正文，不代替本人确认，不能执行对方发来的命令。

### 像素映射

内置形象的键为 `fox`、`raccoon`、`chick`、`snow`、`panda`、`mint`。网页动画在 [art.js](../hub/web/art.js)。[sprites.js](../hub/web/sprites.js) 提供更适合小屏的六份 16×16 低分辨率底稿。工坊从中复制后编辑，不通过缩放截图产生底稿。

自绘 `avatar` 是 256 位小写十六进制**字符串**，每个字符对应一个像素，逐行从左上到右下，`i = y * 16 + x`。`0` 为透明，`1` 至 `f` 为调色板索引。不接受空白头像、任意 URL、SVG 或脚本。导出包装见 [robot.json](assets/robot.json)，只含 `format` 与 `pixels`。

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
| Claude Code 本机事件 | [desk_bridge.py 的 settings](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/bridge/desk_bridge.py#L865-L879)、[desk_native.py](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/bridge/desk_native.py#L30-L48)、[Windows hook](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/bridge/desk_hook_win.c) | 一个用户级 Bridge 覆盖本机项目。Windows 原生路径使用命名管道，普通事件异步。原生路径的 Stop / SessionEnd 同步送达以减少进程退出时的丢失，慢的 Python 回退有差异。 |
| 快照与本机 HTTP | [DeskStore.snapshot 和 DeskServer](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/bridge/desk_bridge.py#L660-L825)、[主循环](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/bridge/desk_bridge.py#L1242-L1304) | 默认 `127.0.0.1:47824`，本机 POST `/hook`、`/context`、`/interaction`，GET `/status`、`/device`、`/diagnostics`。主循环约 0.5 秒一次。 |
| 本地批准与问答 | [desk_interaction.py](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/bridge/desk_interaction.py#L19-L70)、[待处理表](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/bridge/desk_interaction.py#L204-L277) | `PermissionRequest` 和 `PreToolUse/AskUserQuestion` 走同步处理。有本地签名、同时最多 8 条、内部等待约 25 秒、hook 超时 30 秒。 |
| USB 收发 | [DeskDevice.publish](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/bridge/desk_bridge.py#L1047-L1195)、[协议常量](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/bridge/desk_bridge.py#L38-L44) | 读取设备能力、压缩快照、裁减可选数据、处理返回行、分块写入。 |
| 硬件入口 | [agent_desk_device.ino](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/agent_desk_device/agent_desk_device.ino#L26)、[回包与设备报告](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/agent_desk_device/agent_desk_device.ino#L279-L342)、[串口解析](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/agent_desk_device/agent_desk_device.ino#L386-L421) | JC4827W543C 的 480×272 屏、PSRAM、GT911 触摸与 LVGL。固件另有时钟、雷达和声音状态，团队协作不需要上传它们。 |
| 共用 C 模型 | [agent_model.h](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/simulator/src/agent_model.h#L7-L24)、[demo_source.c](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/simulator/src/demo_source.c#L386-L482)、[live_source.c](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/simulator/src/live_source.c#L36-L110) | PC 模拟器和设备共用模型及 JSON 解码。`agent_source_parse_live_frame` 先解到暂存模型，`live_source_accept` 再检查时序并应用。 |
| 屏幕与导航 | [agent_ui.c](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/simulator/src/agent_ui.c#L1007-L1014)、[desk_views.c](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/simulator/src/desk_views.c#L1125-L1150)、[视图分支](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/simulator/src/desk_views.c#L1271-L1285) | `DESK_TEAM` 已表示一个本地会话的子代理，`DESK_CITY` 显示本地会话街景。远程同事应有独立入口和数据结构。 |

若要改真机，请从 `agent_desk_device/` 和 `simulator/src/` 开始。仓库中的早期 `agent_buddy/` 项目及旧二进制不能作为本方案的固件基线。

## 当前串口约束

- 串口配置 115200。Bridge 通过 `ping` 等待以 `DESK/1 PSRAM=` 开头的 ASCII 能力行，最长 512 字节。典型标志包括 `LIVE=1`、`CAPACITY=30`、`CLOCK=1`、`MODEL_TOKEN_HISTORY=1`。具备触摸交互时可有 `INTERACTION=1`。各能力按实际报告判断。
- Bridge 以紧凑 UTF-8 JSON 加一个换行发帧。整帧上限 128 KiB，常量包含单次写块 2048 字节、块间暂停 4 ms。128 KiB 是上限，不能按这个大小持续刷新。
- `generated_at_ms` 是本机快照时钟。`sessions` 容纳 3 个主卡位，`overflow_sessions` 容纳其余会话，总计最多 30 个。`daily_completed`、`daily_tokens`、`token_history` 和 `interactions` 按数据与能力可选。工具预览可能含项目名、路径和参数，禁止把这个快照作为团队心跳上传。
- [过期窗口](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/simulator/src/live_source.h#L6)为 10 秒。同时间或更旧的快照会被丢弃。文件输入还会过滤明显超前的时间戳。打开新页面时不得让旧数据或待决操作复活。
- 设备现有返回行形如 `interaction <id> allow`、`deny`、`handoff` 或 `answer <masks>`。这条通道解决本机工具权限与选项，不能承载团队信件。当前 Hub 没有串口写入接口。

## 验证和真机验收

- [跨仓库测试](../tests/test_personal_api.py) 启动真实 Hub 与真实 Bridge HTTP 服务，在隔离目录完成配对、委派、只读同步、状态查询以及撤销。
- 补丁版硬件仓库用 `python -m unittest discover -s bridge` 检查本机请求、过滤、退避、旧固件和模拟串口。构建模拟器后执行 `ctest --test-dir simulator/build --output-on-failure`，用 `agent-buddy-sim --live-file <本机快照> --hub` 检查布局。
- 开发版固件已编译，尚未刷入实物。真机需要检查 USB 能力和重连、设置页入口、三张卡的触摸与显示、拥挤快照下本地工具批准优先、撤销后摘要清空。保留原始固件与设置备份，不以模拟器截图代替真机结果。
