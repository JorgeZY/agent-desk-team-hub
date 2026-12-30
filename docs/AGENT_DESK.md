# Agent Desk 个人 API 与 USB 协议

JC4827W543C 使用 480×272 的 LVGL 界面。每台电脑共用一个 Bridge，按账号汇总待办。每个项目主会话独立控制自己的角色。设备通过 USB 工作，不保存小镇令牌。

[下载与构建](../hardware/README.md) · [配对与触屏审核](TOUCH.md) · [模拟器演示](assets/agent-desk-questions.mp4) · [六帧分解](assets/desk-flow.png)

![收件列表中的个人送信和 Agent 代送](assets/desk-visitors.png)

## 数据流

```text
Claude Code 插件 ── 本人确认的操作 ──▶ TeamHub
      │                                  ▲
      │ 本机会话事件、临时操作和草稿       │ 只读同步
      ▼                                  │
个人电脑上的 Bridge ──────────────────────┘
      │ USB 快照与触摸回包
      ▼
Agent Desk
```

- 插件配对时选择小屏，插件将 Hub 地址与独立的只读凭据写入 `~/.agent-desk/desk-link.json`。自定义目录时，插件和 Bridge 使用相同的 `TEAM_HUB_HOME`。
- Bridge 在独立线程中每 10 秒请求 `GET /api/v1/desk`，套接字超时 3 秒。沿用配对时的 HTTP 或 HTTPS 地址，拒绝重定向和自动降级。HTTP 会明文传输小屏令牌和授权摘要，仅在可信网络使用。请求失败清空摘要，间隔从 2 秒退避至 60 秒。缓存超过 25 秒失效。401 或 403 后等待凭据更换。未配对时不请求 Hub。
- 在原会话执行 `/hub:control on`，网页和已配对的小屏可同时交办。仅开启「显示详情」才能在小屏操作。隐藏小屏详情或断开小屏不会关闭网页交办。`/hub:watch off` 只静音[原会话提醒](CLAUDE_CODE.md#原会话提醒)。

## 检查本机连接

Windows 可运行 `.\AgentDeskBridge.exe --serial-port COM3`，串口替换为实际端口。用户级插件维护 Claude Hooks，Bridge 负责[迁移旧注册](CLAUDE_CODE.md#旧版-bridge-自动清理)。自定义端口时保持 `AGENT_DESK_PORT` 与 Bridge 的 `--port` 一致。

在 Claude Code 中输入 `/hub:device`。插件只读本机 `GET http://127.0.0.1:47824/api/v1/personal`，示例响应如下。

```json
{
  "v": 1,
  "claude": {"online": 2, "waiting": 1, "mode": "interaction", "history": false, "user_plugin": true},
  "usb": {"live": true, "team": true, "feed": true, "descriptions": true, "portraits": true, "control": true, "interaction": true},
  "team": {"state": "ready", "pending": 3, "topics": true}
}
```

| 插件结果 | 个人 API 字段 | 如何判断 |
| --- | --- | --- |
| `session_mode`、`user_plugin`、`claude_history` | `claude.mode`、`claude.user_plugin`、`claude.history` | 查看交互模式、插件是否启用、是否读取历史。`AGENT_DESK_SESSION=off` 会关闭本机上报 |
| `touch_approvals` | `usb.interaction` | 本机工具审批和选择题可用，与团队委派分开 |
| `screen_live`、`team_display` | `usb.live`、`usb.team` | USB 实时连接，固件已报告团队能力 |
| `question_display`、`question_titles` | `usb.feed`、`team.topics` | 前者表示设备支持问答，后者表示 Bridge 收到授权列表 |
| `agent_descriptions`、`visitor_portraits` | `usb.descriptions`、`usb.portraits` | 支持公开介绍、双头像。旧固件缺少对应能力时省略相关内容 |
| `desk_control` | `usb.control` | 硬件支持触屏处理。还要用 `/hub:control status` 核对会话授权 |
| `team`、`pending` | `team.state`、`team.pending` | `ready` 已同步、`unpaired` 未配对、`offline` 连接或配置失败、`revoked` 授权失效。待办数按账号汇总 |

`GET /api/v1/personal` 只返回状态和计数。`desk-live.json`、`/status` 和个人 API 都不提供问答列表、来访图案、代送名或草稿。完整快照可能含项目和工具信息，请勿把本机端口、串口或快照暴露到网络。

## 从 Hub 到设备

Hub 的[小屏接口](API.md#小屏协议)控制可读内容，Bridge 根据 USB 报告再筛选可显示的字段。请求头和固件标记都不能代替本人授权。

| 显示内容 | Hub 返回条件 | USB 能力 |
| --- | --- | --- |
| 最多 3 张待办卡 | 基础摘要 `team.v=1`，含 `owner,pending,slots`。Bridge 移除 `owner` | `TEAM=1` |
| 「问我的」和「我问的」 | 本人允许详情并带 `X-Desk-Feed: 2`。各取最近变化的 6 条已发问题，每页 3 条 | 另有 `TEAM_FEED=2` |
| 提问时的公开职责 | 已获得列表并带 `X-Desk-Details: 1` | 另有 `TEAM_DESC=1` |
| 来访形象和代送名 | `X-Desk-Portraits: 1`，摘要也可显示，不依赖标题权限 | `TEAM=1` 与 `TEAM_PEER=1` |
| 确认开始、查看草稿与发送 | 插件和同一配对的授权小屏核对近期来信 | `LIVE=1 TEAM=1 TEAM_FEED=2 TEAM_OPS=1`，且无本机审批或 USB 恢复 |

设置页显示的待办总数和列表中的记录数可能不同。列表含已结束问题，网页只列进行中的问答。原会话可以用 `/hub:inbox 进度` 查询历史。

### 一个代送问题的两张图

阿哲让当前会话的「研究员松果」向小林的「数据团子」提问。插件用 `from_agent_id` 和 `from_agent_version` 指定代送角色，Hub 在提交时验证并保存送信和目标形象。

| 设备 | 对方 | 被问的 Agent |
| --- | --- | --- |
| 小林的「问我的」 | `peer` 为阿哲，`peer_agent` 为研究员松果，`peer_avatar` 为松果发信时的形象 | 数据团子及提问时的公开职责 |
| 阿哲的「我问的」 | `peer` 为小林，`peer_avatar` 为小林当前的个人形象 | 数据团子及同一份职责 |

省略代送角色时，收件人看到发起人发信时的个人形象。[问题详情](assets/desk-lvgl.png)只显示标题，最长 60 字。点名片可翻页查看公开职责。问题正文由确认处理后的原会话读取。

### 像素映射

[Hub](../hub/avatar.py)在生成设备响应时，把 64×64 动态造型按[小屏图层](../plugins/hub/lib/looks.json)单独绘制，将自由像素按覆盖率和颜色缩小。经典动物键 `fox`、`raccoon`、`chick`、`snow`、`panda`、`mint` 由 Bridge 展开。详见[头像规范与对照图](AVATAR.md#在对方桌上出现)。

自定义图案用 256 个小写十六进制字符按行表示 16×16 像素，`0` 透明，`1` 至 `f` 对应[默认色表](AVATAR.md#自由像素-json)。设备将两个像素压入一个字节，左侧占高四位，每张图 128 字节。来访图损坏时清除该图与相应代送名。

## 触屏回包与草稿

1. 本机插件通过 `POST /api/v1/personal/relay` 取得当前设备的 `stream`，向 Hub 请求 `POST /api/v1/plugin/desk`。Hub 只返回同一配对最近 6 条来信中属于该会话、未暂停且未过期的可操作项。插件按 `key` 匹配，核对角色 ID 和版本。
2. Bridge 在 `team.feed.in[].op` 中附加 `action` 和可选的短期 `ticket`。设备返回 `team <32位十六进制凭证> start`。会话忙时，经本人确认的排队操作在内存中保留最多两分钟，期间须保持同一会话、连接、问题和版本。
3. 插件复查权限，首次处理提交 `accept`，再通过 `asyncRewake` 唤醒[原交互会话](SESSION_ROUTING.md#从硬件唤醒当前会话)。模型用 `hub:run` 读题和准备答复。预览确认码保留在本机，未发送的草稿不会提交到 Hub。
4. 设备请求 `review` 时才会收到 `team.feed.review`，包括 `ticket`、独立的 `send` 凭证、`answer` 和 `source`。每台设备共用一份 PSRAM 草稿缓冲，按字符宽度分页。`close` 只退出预览，完整读完后才能发送。回包只带凭证和动作。
5. 插件核对最新草稿并一次性领取，向 Hub 发布审核过的内容。Hub 在写事务中复查配对、可见范围、角色、版本和时限。修改草稿、断线或解绑后旧按钮失效。网络结果不明时先查进度，避免重复发送。

中继请求和结果使用独立的 `team-request`、`team-result` 签名范围，并检查随机数、时戳和设备连接。它们与本机工具审批分开。持有本机用户权限或能模拟 USB 的进程属于本地信任范围。

## USB 帧与通知

- 115200 波特，Bridge 发 `ping`，设备用 `DESK/1 PSRAM=…` 报告能力。主报告最多 512 字节，触摸统计单独使用 `TOUCH/1`。
- 快照为 UTF-8 JSON 加换行，整帧上限 128 KiB，每次写 2048 字节，块间暂停 4 ms。`sessions` 为 3 个主卡位，`overflow_sessions` 放其余会话，按设备容量最多共 30 个。`generated_at_ms` 必须递增，设备实时数据过期窗口为 10 秒。
- 本机审批和恢复帧优先。出现审批、USB 恢复或能力不符时，Bridge 停止相应的团队投递。空间不足时裁减可选内容，答复预览必须完整，无法容纳时取消本次团队操作。`interaction` 回包只处理本机权限和选项，`team` 回包只处理小屏问答。
- `stream` 标识当前授权，`notice` 取最近一次收到问题或答复的事件标记。首次连接、重连或变更授权时只建立基准。新问题和新答复分别使用等待、完成提示音，遵循音量与离席静音。主屏和时钟显示约 5 秒的可点击信封。每轮同步最多合并播放一次。

## 在硬件仓库查代码

以下路径相对[配套硬件源码](../hardware/README.md#获取与验证源码)。模拟器和设备共用模型、界面与音效。

| 位置 | 职责 |
| --- | --- |
| `bridge/desk_migration.py`、`desk_session.py`、`desk_interaction.py` | 清理旧 Hooks，处理 `/api/v1/personal/claude`，管理本机审批和答题 |
| `bridge/desk_personal.py`、`desk_relay.py`、`desk_bridge.py` | 只读同步、触屏中继、本机 HTTP、能力检查和 USB 帧 |
| `agent_desk_device/agent_desk_device.ino` | 设备报告、串口解析、触摸回包 |
| `simulator/src/agent_model.h`、`demo_source.c`、`live_source.c` | 解码、字段校验、时序和过期 |
| `simulator/src/agent_ui.c`、`desk_views.c`、`desk_draft.c`、`desk_sound.c` | [设置入口](assets/desk-settings.png)、列表和详情、草稿分页、通知。团队问答视图是 `DESK_HUB` |
| `simulator/tests/test_hub_device.c` | `--wire` 模式与 [Hub 触屏测试](../tests/test_desk_control.py)交换帧 |

测试步骤见[跨仓库联测](HANDOFF.md#跨仓库联测)。复现演示时，把 `AGENT_HUB_CAPTURES` 设为已有空目录，在硬件仓库执行 `ctest --test-dir simulator/build -R simulator-behavior --output-on-failure`，输出 PPM 帧和单声道 16000 Hz 的 `desk.s16le`。演示视频使用模拟器回放，音轨增益为 18 dB，不能代表实体扬声器的音量。
