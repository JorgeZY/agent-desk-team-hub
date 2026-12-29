# Agent Desk 硬件端

TeamHub 0.7.0 与 [Agent Desk Windows v0.7.0](https://github.com/JorgeZY/agent-buddy-esp32/releases/tag/windows-v0.7.0) 配套。固件、Bridge、模拟器和测试使用同一份[硬件仓库源码](https://github.com/JorgeZY/agent-buddy-esp32/tree/windows-v0.7.0)。新版直接使用发行标签。历史补丁只用于重现旧的 0.5.2 开发基线，v0.7.0 无需套用。

插件 0.8 的本机交互和自动迁移需要硬件仓库 0.8 版 Bridge，其中包括 `bridge/desk_session.py` 与 `bridge/desk_migration.py`。下方标签用于重现旧固件和触屏协议。升级 Bridge 时可以保留 0.7.0 固件和已有配对。

## 获取与验证

```sh
git clone --branch windows-v0.7.0 --depth 1 https://github.com/JorgeZY/agent-buddy-esp32.git ../agent-buddy-esp32
cd ../agent-buddy-esp32
cmake -S simulator -B simulator/build -DAGENT_SIM_SDL=OFF -DBUILD_TESTING=ON
cmake --build simulator/build --parallel 2
ctest --test-dir simulator/build --output-on-failure
```

[硬件仓库的开发环境](https://github.com/JorgeZY/agent-buddy-esp32/blob/windows-v0.7.0/simulator/README.md) 说明工具链与依赖。Windows 安装包和固件从发行页获取。打包或编译不会写入设备。刷写会修改设备数据，单独取得授权并备份。

## 查代码

- `bridge/desk_personal.py` 负责只读投影和授权变化，`bridge/desk_relay.py` 处理短期按钮、忙碌排队和草稿，`bridge/desk_bridge.py` 负责回环 HTTP、签名与 USB。
- `agent_desk_device/agent_desk_device.ino` 声明 `TEAM_OPS=1` 并写触摸回包，`simulator/src/demo_source.c` 解析设备帧，`live_source.c` 处理租约和提醒。
- `desk_views.c` 控制列表、详情和预览命中区域，`desk_draft.c` 建立分页索引。每个屏幕共用一个草稿缓冲，不按问题数量分配正文内存。
- `simulator/tests/test_hub_device.c` 含测试专用的 `--wire` 模式，配合本仓库的 [test_desk_control.py](../tests/test_desk_control.py) 做跨仓库联测。[硬件协议](../docs/AGENT_DESK.md) 和[用户流程](../docs/TOUCH.md) 记录了安全边界。
