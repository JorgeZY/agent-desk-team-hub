# Agent Desk 硬件与团队接入

这份说明面向只拿到 Hub 仓库的开发者。硬件基线为 [JorgeZY/agent-buddy-esp32 的 3529cb9](https://github.com/JorgeZY/agent-buddy-esp32/tree/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2)，设备报告 `FW=0.5.2`。以下源码链接固定到这个版本，开始改动前再看原仓库的最新分支。

## 已运行的链路

```mermaid
flowchart LR
    subgraph PC["成员自己的电脑"]
        CC["Claude Code"]
        H["本机 hooks / 命名管道"]
        B["Desk Bridge"]
        M["本仓库 client · stdio MCP"]
        W["浏览器"]
        CC --> H --> B
        CC <--> M
    end
    B <-->|USB 串口| D["JC4827W543C · LVGL"]
    M <-->|HTTPS · 个人令牌| U["Team Hub"]
    W <-->|HTTPS + WSS · 会话| U
    U --- S[("SQLite")]
```

今天有两条独立路径。原有 Desk Bridge 管本机 Claude Code 与 USB 小屏。本仓库的 MCP 和网页管团队协作。**两条路径尚未接通**。仅部署 Hub 不会修改用户配置。成员显式运行 `client install-hooks` 才会追加本地的会话核验和提醒，保留 Bridge 已有处理器。没有占用串口、远程启动 Claude Code 或升级设备固件的功能。

### 多个角色如何对应到一台设备

一位成员可以同时在多个项目中运行 Claude Code。Bridge 管理本机活动会话及审批。Team Hub 只用[本地核验得到的会话标识](SESSION_ROUTING.md)定向投递，不能拿当前小屏的卡片序号、项目名、活跃时间或前台窗口来猜测收件人。相同会话可以有多张名片。接受团队任务、批准工具调用与发布答复分别由自己的权限流程管理。

本地 `PreToolUse` 只匹配 `mcp__agent-desk__`，先落一次性调用凭据。`UserPromptSubmit` 只读本机提醒，`SessionEnd` 记录停止标记。三个处理器均不请求网络，不向 Claude 返回允许或拒绝工具的决定。MCP 自己负责心跳和取件。即使 Hub 不在线，既有审批与 USB 传输仍由原 Bridge 控制。已在临时配置里按两个顺序验证了 [Bridge 的配置合并逻辑](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/bridge/desk_bridge.py#L951-L1010)与 Hub 处理器的安装、重复执行和移除。

Hub 里的「我的工作台 → 小屏预览」直接调用 `GET /api/v1/desk`。Canvas 用真实待办绘制 480×272 画面。这一页便于在云端验证布局和数据边界，无法证明 LVGL 字库、触摸、串口、颜色、音效或内存情况。

![实际网页小屏预览](assets/desk.png)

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

## 已实现的团队摘要

见 [hub/desk.py](../hub/desk.py)、[网页绘制](../hub/web/desk.js) 和 [边界测试](../tests/test_desk.py)。`GET /api/v1/desk` 需要本人网页会话，MCP 令牌返回 403。它只输出以下字段。此示例可作为未来解析器的输入片段。

```json
{
  "team": {
    "v": 1,
    "owner": { "agent": "赤豆", "avatar": "fox" },
    "pending": 4,
    "slots": [
      { "kind": "send", "peer": "小夏", "avatar": "chick" },
      { "kind": "accept", "peer": "阿雅", "avatar": "mint", "agent": "演示顾问" },
      { "kind": "review", "peer": "小林", "avatar": "raccoon" }
    ]
  }
}
```

| kind | 本人的下一步 | 来源 |
| --- | --- | --- |
| `send` | 核对后发送 | 自己的 draft |
| `accept` | 接单或婉拒 | 对方寄来的 open |
| `reply` | 起草或核对答复 | 自己接单的 accepted |
| `review` | 读回答复并完成 | 对方已回复的 replied |

`pending` 最多计到 9999，`slots` 只取最近三项。同一秒按实际写入历史的顺序排列。姓名和 Agent 名在摘要中最多 10 个 Unicode 码点。定向信可多一个可选的 `slots[].agent`，值为委派时的角色名，`peer` 和 `avatar` 仍指向协作人。普通信件省略这个键。紧凑 UTF-8 结果限 2048 字节。无标题、正文、来源、项目别名、任务 ID、会话标识、令牌、内部文件地址和任何决策字段。不要从这个摘要推导批准权或尝试将它作为完整 USB 帧发给旧固件。

![演示顾问会话接单后的小屏网页预览](assets/agent-desk-preview.png)

### 像素映射

内置形象的键为 `fox`、`raccoon`、`chick`、`snow`、`panda`、`mint`。网页动画在 [art.js](../hub/web/art.js)。[sprites.js](../hub/web/sprites.js) 提供更适合小屏的六份 16×16 低分辨率底稿。工坊从中复制后编辑，不通过缩放截图产生底稿。

自绘 `avatar` 是 256 位小写十六进制**字符串**，每个字符对应一个像素，逐行从左上到右下，`i = y * 16 + x`。`0` 为透明，`1` 至 `f` 为调色板索引。不接受空白头像、任意 URL、SVG 或脚本。导出包装见 [robot.json](assets/robot.json)，只含 `format` 与 `pixels`。

```text
0 transparent   1 #38283e   2 #70516b   3 #be6964
4 #e45632       5 #ff9851   6 #ffcf60   7 #fff2ca
8 #fffefa       9 #8bdc94   a #31977b   b #2e5363
c #62c3db       d #6175b4   e #b482d5   f #f893ac
```

设备实现可把相邻两个索引打包成一个字节，左像素占高四位，右像素占低四位。每个角色仅 128 字节索引数据，4 个角色约 512 字节，另加共享 RGB565 调色板、状态和文字。使用已有面板颜色处理，避免二次校色。此打包属于设备端建议，目前网络 JSON 仍使用十六进制字符串。

## 接硬件的建议顺序，尚未实现

1. **先在模拟器里读固定样例。** 新增独立团队页，例如 `DESK_HUB`。启动时团队能力关闭。只有 `team.v == 1` 且所有字段通过长度、枚举和 UTF-8 校验才整体替换旧摘要。未知版本、坏字段或无网络只影响该页。若现有中文字库缺字，用回退字符并在电脑展示全名。
2. **再为 Bridge 设计只读配对。** 单独签发按成员绑定、可撤销且只能拉取摘要的凭据。当前 API 还没有这种凭据。不得在 Bridge 或 ESP32 中复用浏览器 Cookie，也不要将 Claude Code 令牌扩权。电脑主动向 Hub 建 TLS 连接，本地 HTTP 端口仍只监听回环。
3. **协商兼容性。** 在原固件的 512 字节报告预算内增加拟议能力 `TEAM=1`。原 Bridge 未看到该能力时省略 `team`。独立网络线程刷新小缓存，主循环只读快照，整帧接近 USB 上限时优先丢弃团队字段。Hub 离线时本机时钟、会话、审批和触控继续工作。独立记录团队数据过期时间，避免本地新帧掩盖网络过期。
4. **首版设备保持只读。** 点卡跳转电脑核对全文即可。若未来允许设备作决定，先定义独立协议、配对权限、完整内容预览、版本校验、防重复和超时。摘要被裁剪或账号不匹配时一律回电脑确认。不要复用 `interaction`。
5. **最后再验真机。** 断网、拔插串口、重启、旧设备、双击、消息过期、本地工具审批同时发生时分别测。明确记录真实刷写、真实触控和屏幕观感。未经产品所有者授权，云端任务应停在代码与模拟器验证。

## 原仓库的受限模拟器

以下命令在原硬件仓库根目录执行，来源为[模拟器说明](https://github.com/JorgeZY/agent-buddy-esp32/blob/3529cb9ee72509b8793c257e8b8b3cbbd3101fd2/simulator/README.md#L186-L195)。需要 CMake、Ninja 和原项目依赖。它采用 320 KiB LVGL 池和 16 位颜色，可用于发现过量对象与刷新问题。没有在这个 Hub 仓库内复制固件依赖。

```sh
cmake -S simulator -B output/panel-check -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo -DAGENT_SIM_SDL=OFF -DAGENT_SIM_DEVICE_LIMITS=ON
cmake --build output/panel-check --parallel 4
ctest --test-dir output/panel-check --output-on-failure --timeout 40
```

先验证不带 `team` 的旧帧行为完全一致，再增加 0、1、3、4 条待办、四个自绘形象、超长姓名、错误版本、半帧、乱序与过期测试。浏览器演示图只作布局参考，不应当作面板像素校验基准。
