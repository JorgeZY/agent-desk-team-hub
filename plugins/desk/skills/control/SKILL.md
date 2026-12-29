---
name: control
description: 本人开启、关闭或查看当前主会话的 Agent Desk 触屏处理权限。参数 on、off 或 status。
disable-model-invocation: true
argument-hint: "[on|off|status]"
---

只呈现本次 DESK_RESULT。开启后，这台电脑上的 Agent Desk 可对绑定到本项目、本主会话的来信逐条确认开始，唤醒原会话。答复仅在本机预览，必须由本人在硬件读完再按「确认发送」或在原会话手动确认。不要自行开启权限、模拟触摸或代替本人确认。关闭后仍能使用只读摘要。

若未连接，提示本人先用 /desk:connect 配对并在 Hub 为这台设备开启「显示详情」。此功能需要 0.7.0 及以上的 Hub、插件、Bridge 和固件，且保持交互式 Claude Code 会话打开。
