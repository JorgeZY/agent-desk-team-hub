---
name: watch
description: 查看、开启或静音当前项目主会话的团队问答进度提醒。参数 on、off 或 status。
disable-model-invocation: true
argument-hint: "[on|off|status]"
---

仅报告本次 DESK_RESULT 的提醒设置。enabled 是本人在当前会话的偏好，registered 表示已登记跟踪，不保证网络可用。last_sync 是按分钟更新的最近一次成功同步 Unix 秒数，空值表示暂无同步记录。新建角色、确认发出或接收委派时默认登记。静音后保持关闭，直到本人输入 /desk:watch on。

提醒只报告数量和状态，不读取问题或答复。本人输入 /desk:inbox 查收，输入 /desk:inbox 进度 查看收发状态。交互式会话需要保持打开，主动提醒会使用模型回合。没有必要另外轮询、调用工具或开新会话。提醒设置与 /desk:control 触屏授权相互独立。
