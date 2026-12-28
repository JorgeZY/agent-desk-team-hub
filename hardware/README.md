# 从私有交付包恢复 Agent Desk 开发分支

[agent-desk-personal-api.patch](agent-desk-personal-api.patch) 是一份包含 PNG 的 Git binary patch，针对硬件仓库基线 `3529cb9ee72509b8793c257e8b8b3cbbd3101fd2`。使用独立目录。下例从本仓库根目录启动，假定兄弟目录 `agent-desk-personal` 尚不存在。

```sh
git clone https://github.com/JorgeZY/agent-buddy-esp32.git ../agent-desk-personal
git -C ../agent-desk-personal switch -c feature/desk-personal-api 3529cb9ee72509b8793c257e8b8b3cbbd3101fd2
git -C ../agent-desk-personal apply --check --index ../agent-desk-team-hub/hardware/agent-desk-personal-api.patch
git -C ../agent-desk-personal apply --index ../agent-desk-team-hub/hardware/agent-desk-personal-api.patch
git -C ../agent-desk-personal write-tree
```

Hub 目录名如有变化，调整两个相对路径。最后一行应输出 `2ccc5dc0db593507d25dbb268fe6b5552e768c3a`，与原工作站上的本地提交 `ad3c873de0df489602849fed6464b8d9e99bd95f` 的 Git 树完全相同。无需获取该本地提交。补丁 SHA-256 为 `4db275f35846fd0d67e5f65c0707ecb8f123e512f5eb88fea165abbeafae7834`。

将 `TEAM_HUB_DESK_REPO` 设为恢复后的硬件仓库绝对路径，回 Hub 运行 `uv run --locked --extra client python -m pytest -q tests/test_personal_api.py`。在硬件仓库中阅读 `docs/team-hub.md` 了解构建、打包和真机验收。参见 [Agent Desk 实现说明](../docs/AGENT_DESK.md)。

补丁包含本私有项目的使用说明。硬件仓库的公开稳定分支仍为原版本，本次交付未向其推送，也没有发布固件或写入设备。
