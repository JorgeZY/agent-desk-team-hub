# 从私有交付包恢复 Agent Desk 开发分支

[agent-desk-personal-api.patch](agent-desk-personal-api.patch) 是一份包含 PNG 的 Git binary patch，针对硬件仓库基线 `3529cb9ee72509b8793c257e8b8b3cbbd3101fd2`。补丁含双向问答、对方和目标角色、提问时的公开介绍与翻页、像素形象、触摸进度、信封动画与声音。新版 Bridge 和固件用 `TEAM_DESC=1` 协商介绍，用 `TEAM_PEER=1` 独立协商送信者和目标 Agent 的双头像。可用 `/desk:device` 里的 `agent_descriptions`、`visitor_portraits` 核对支持情况。参见 [LVGL 演示](../docs/assets/agent-desk-questions.mp4)。使用独立目录。下例从本仓库根目录启动，假定兄弟目录 `agent-desk-personal` 尚不存在。

```sh
git clone https://github.com/JorgeZY/agent-buddy-esp32.git ../agent-desk-personal
git -C ../agent-desk-personal switch -c feature/desk-personal-api 3529cb9ee72509b8793c257e8b8b3cbbd3101fd2
git -C ../agent-desk-personal apply --check --index ../agent-desk-team-hub/hardware/agent-desk-personal-api.patch
git -C ../agent-desk-personal apply --index ../agent-desk-team-hub/hardware/agent-desk-personal-api.patch
git -C ../agent-desk-personal write-tree
```

Hub 目录名如有变化，调整两个相对路径。最后一行应输出 `85111cd6a7473afb1b238b2dd609c2499f75ae9c`，与原工作站上的本地提交 `f2d52eed1fe245538b1a44cb5200bc488b09e9bf` 的 Git 树完全相同。无需获取该本地提交。补丁 SHA-256 为 `dfbd65980734e3fa588789a0f93bea8175473979a4da730e5196b6248d7f47ca`。

将 `TEAM_HUB_DESK_REPO` 设为恢复后的硬件仓库绝对路径，回 Hub 运行 `uv run --locked --extra client python -m pytest -q tests/test_personal_api.py`。需复查实际渲染时，设置 `TEAM_HUB_DESK_SIM` 指向编译出的模拟器，测试会逐像素验证[两种送信方式](../docs/assets/desk-visitors.png)。在硬件仓库中阅读 `docs/team-hub.md` 了解构建、打包和真机验收。参见 [Agent Desk 实现说明](../docs/AGENT_DESK.md)。

补丁包含本私有项目的使用说明。硬件仓库的公开稳定分支仍为原版本，本次交付未向其推送，也没有发布固件或写入设备。
