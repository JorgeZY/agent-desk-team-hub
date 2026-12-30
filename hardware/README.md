# Agent Desk 硬件接入

TeamHub 通过个人电脑上的 Bridge 连接 JC4827W543C 小屏。团队问答可直接在 Claude Code 中完成，硬件是可选项。

| 需要什么 | 获取方式 |
| --- | --- |
| Windows Bridge 0.8.2 或更新版本 | 使用团队提供的配套 x64 包，或在配套源码中按 [Windows Bridge 构建说明](https://github.com/JorgeZY/agent-buddy-esp32/blob/main/docs/bridge-windows.md#从源码打包)打包。运行 `AgentDeskBridge.exe --version` 核对版本 |
| JC4827W543C 固件 0.7.0 | [Windows 发行页与校验清单](https://github.com/JorgeZY/agent-buddy-esp32/releases/tag/windows-v0.8.0)。已有该固件的设备无需为头像或会话提醒刷写 |
| Claude Code 插件 0.14.0 或更新版本 | 从 **Agent Team Hub** 市场[安装用户级插件](../docs/CLAUDE_CODE.md) `hub@agent-team-hub`。已安装旧插件的用户请先[迁移](../docs/CLAUDE_CODE.md#更新插件)，避免重复加载 Hooks |

使用小屏请先看[配对和触屏审核](../docs/TOUCH.md)。理解个人 API、授权、USB 帧和显示逻辑请看[硬件协议](../docs/AGENT_DESK.md)。

Bridge 从 0.8.2 起能识别更名后的插件并迁移旧 Hooks。升级 Bridge 无需刷写小屏。旧固件若仍提示旧命令，在原会话使用相应的 `/hub:` 命令即可。跨设备同步推荐 HTTPS。HTTP 会明文传输令牌和摘要，仅在可信网络使用。

## 获取与验证源码

将配套的[硬件仓库](https://github.com/JorgeZY/agent-buddy-esp32)源码放在 TeamHub 同级目录。确认 `bridge/desk_migration.py` 包含 `hub@agent-team-hub`。需要 CMake 3.24+、C/C++ 编译器和[模拟器依赖](https://github.com/JorgeZY/agent-buddy-esp32/blob/main/simulator/README.md)。在 TeamHub 仓库根目录执行以下命令。

```sh
cd ../agent-buddy-esp32
cmake -S simulator -B simulator/build -DAGENT_SIM_SDL=OFF -DBUILD_TESTING=ON
cmake --build simulator/build --parallel 2
ctest --test-dir simulator/build --output-on-failure
python -m unittest discover -s bridge
```

构建和模拟器测试不会刷写设备。真机刷写需单独授权并备份。跨仓库测试所需的环境变量见[开发与测试](../docs/HANDOFF.md#跨仓库联测)。
