---
name: watch
description: 查看、开启或静音当前项目主会话的团队问答进度提醒。参数 on、off 或 status。
disable-model-invocation: true
argument-hint: "[on|off|status]"
---

仅报告本次 HUB_RESULT 的提醒设置。enabled 表示本人已开启，registered 表示已登记跟踪，last_sync 是最近一次成功同步的 Unix 秒数。主动提醒默认关闭，创建角色和收发委派都不会开启。仅本人可用 /hub:watch on 开启。滚动 60 分钟内本路由最多 3 次，同一配对合计最多 10 次。remaining 表示剩余额度。

提醒只报告数量和状态，不读取问题或答复。本人输入 /hub:inbox 查收，输入 /hub:inbox 进度 查看收发状态。交互式会话需要保持打开，主动提醒会使用模型回合。没有必要另外轮询、调用工具或开新会话。提醒设置与 /hub:control 授权独立。本人可用 /hub:control on 开启交办，或用 /hub:control start 加完整问题 ID 直接接单并起草，无需小屏。
