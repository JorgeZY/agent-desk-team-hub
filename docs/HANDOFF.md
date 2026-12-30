# 开发与测试

先读[代码地图和修改约束](../CLAUDE.md)，再按改动范围选择验证路径。服务端使用 Python 3.12、FastAPI 和 SQLite，插件使用 Node.js 20+ 内置模块。测试用合成账号、临时目录和本地模型响应，不需要真实团队凭据或模型密钥。

## 本地运行

在仓库根目录准备依赖。`--extra client` 用于兼容客户端测试，成员使用插件时无需安装 Python。

```sh
uv sync --locked --extra client
uv run --locked --extra client ruff check hub client isolation tests scripts
uv run --locked --extra client ruff format --check hub client isolation tests scripts
uv run --locked --extra client python -m pytest -q -ra
```

用独立的源码副本验证离线插件包时，也要在副本根目录执行 `uv sync --locked --extra client`。旧版 MCP 兼容测试会在该目录单独执行 `uv run --no-sync`，只给外层 pytest 安装依赖无法启动旧客户端。

手动演练时，把 `HUB_DATA` 设为新的临时目录。以下示例使用 POSIX shell。同一段命令会先显示建镇码，再启动服务。停止后终端恢复原来的环境变量。

```sh
(
  set -eu
  HUB_DATA=$(mktemp -d)
  export HUB_DATA
  uv run --locked python -m hub.manage bootstrap
  uv run --locked python -m uvicorn hub.app:app --host 127.0.0.1 --port 47840
)
```

打开[开发实例](http://127.0.0.1:47840/)，用两个独立浏览器配置分别注册管理员和受邀成员。测试插件和 Bridge 时给每位成员单独的 `TEAM_HUB_HOME`，不要复用日常连接。演练步骤见[协作场景](SCENARIOS.md)。

## 按改动选择测试

| 改动 | 主要用例 | 核对重点 |
| --- | --- | --- |
| 账号、配对、授权、撤销 | [Hub](../tests/test_hub.py)、[插件接口](../tests/test_plugin.py) | 配对竞争、过期、撤销、越权、旧客户端隔离 |
| 会话与委派 | [原生插件](../tests/test_native_plugin.py)、[角色](../tests/test_agents.py)、[进度](../tests/test_watch.py) | 只有目标会话能取件，只有发起会话能查收，网页和搜索不泄露标题或内容 |
| 委派保护 | [工具限制](../tests/test_guardrails.py)、[敏感信息](../tests/test_privacy.py)、[真实终端](../tests/test_guard_cli.py) | 单封取件、预授权工具拒绝、本人下一轮恢复、预览及确认前检查、旧草稿升级、Hub 拒绝且不回显 |
| 运行安全 | [授权与结束](../tests/test_runtime_contract.py)、[停机与并发](../tests/test_runtime_limits.py)、[本机写入故障](../tests/test_runtime_storage.py)、[提醒上限](../tests/test_runtime_budget.py)、[真实 CLI](../tests/test_runtime_cli.py)、[本机阅读](../tests/test_private_reader.py) | 默认取件后恢复会话不得回放正文。保留主动选择兼容模式的正向检查，不能将回放标成预期失败 |
| 模式切换与独立审核 | [实时策略与双向委派](../tests/test_live_modes.py)、[个人和管理员网页](../tests/test_mode_web.py)、[同会话切换](../tests/test_runtime_cli.py)、[切换迁移](../tests/test_isolation_transition.py)、[审核服务](../tests/test_isolation_server.py)、[隔离客户端](../tests/test_isolation_client.py)、[双终端](../tests/test_isolation_cli.py) | 按[独立审核验证说明](../isolation/README.md#验证)检查独立授权、模型输入、改稿、崩溃恢复和开发会话历史。对两种模式及交叉方向[分别判定](SECURITY_ARCHITECTURE.md#验证证据与未完成工作) |
| 网页提醒与交办 | [交接恢复](../tests/test_handoff_recovery.py)、[网页提醒](../tests/test_web_alerts.py)、[交办](../tests/test_handoff.py)、[真实终端](../tests/test_interactive_desk.py) | 同数量的新来信、登录隔离、按钮和版本、排队与撤销、双端竞争只唤醒一次、小屏断连时网页仍可交办、审稿时暂缓下一条 |
| 提醒与本机交互 | [会话提醒](../tests/test_watch_hooks.py)、[本机 Hooks](../tests/test_session_hooks.py)、[迁移](../tests/test_session_cli.py) | 忙闲交接、静音、去重、断网恢复、审批与旧注册清理 |
| 形象与代送 | [编解码](../tests/test_portraits.py)、[快照](../tests/test_town.py)、[设备图像](../tests/test_personal_api.py) | 网页、插件与 Hub 对同一造型生成一致的小屏图，换装不改变已发送的形象 |
| 小屏操作 | [触屏流程](../tests/test_desk_control.py)、[交互式终端](../tests/test_interactive_desk.py) | 排队、误投、重复触摸、撤销、读完后发送，失败时重新审核 |
| 容器、迁移与备份 | [部署自测](DEPLOYMENT.md#部署自测) | 多成员投递、重启、旧卷升级、恢复后凭据失效和新卷回退 |

网页改动还要在桌面和窄屏查看[小镇](assets/mobile.png)、[项目名片](assets/agents.png)、[个人形象](assets/workshop-mobile.png)与[问答进度](assets/agent-delivery.png)。用[观星师](assets/astronomer.json)试导入、调整和导出，用[机器人](assets/robot.json)检查原有 16×16 图案。

## 插件与打包

安装 Claude Code 后在仓库根目录校验两个清单。

```sh
claude plugin validate .
claude plugin validate ./plugins/hub
uv run --locked --extra client python -m scripts.package_marketplace
```

- [打包命令](../scripts/package_marketplace.py)核对项目、锁文件、Hub 和 ZIP 内插件版本，生成 `output/release/<版本>/agent-team-hub-marketplace.zip` 和同名的 `.sha256` 文件。[版本检查](../tests/test_package_marketplace.py)允许内容相同的重复构建。同一发布目录下，旧包、校验值或市场名称存在冲突时停止。合并多项改动时，先核对已有产物，再统一递增版本并用 `uv lock` 更新锁文件。保留旧包以便回溯。
- [市场包](../hub/marketplace.py)只包含白名单文件。新增插件文件时核对 [Docker 构建上下文](../.dockerignore)。[安装测试](../tests/test_plugin_cli.py)从隔离 Hub 下载市场包，在临时配置中安装插件并完成角色、头像、委派、恢复和撤销。
- 修改 `sensitive.json` 时需同步核对 [privacy.mjs](../plugins/hub/lib/privacy.mjs) 的规则摘要。摘要输入为解析后的规则经 `JSON.stringify` 产生的 UTF-8 字节。缺文件、内容截短、无效表达式和版本不匹配都须阻止相关输入。
- 修改生产依赖时运行 `uv lock`，再用 `uv export --frozen --no-dev --no-emit-project -o requirements.txt` 同步镜像依赖。只改文档无需重新锁定依赖。
- 变更数据格式时同步核对 [API](API.md)、[会话路由](SESSION_ROUTING.md)、[头像规范](AVATAR.md)和[硬件协议](AGENT_DESK.md)。

### 本地版本衔接

网页与小屏同步交办、第一阶段委派保护曾在本地共用 `0.11.2`。这两份离线包内容一致。`0.11.3` 为旧名 `desk@agent-desk` 的合并包。`0.12.0` 起使用 `hub@agent-team-hub`，保留两项功能。可从旧版[直接迁移](CLAUDE_CODE.md#更新插件)。`0.13.0` 起使用[同一插件和实时策略](MODES.md)。测试跨模式投递时使用同一个 Hub 的两个临时账号，切换前后核对配对 ID 和角色绑定。

`0.14.0` 使用插件协议 2、数据库 v8 和新版审核载荷。旧授权不能直接沿用。重点检查部署前后撤权、错误命令的工具限制、外部起草前撤权、最终发送前的词表变动和单独接单后的取件权限。

## 跨仓库联测

需要的路径均为绝对路径。按需参考[硬件仓库说明](../hardware/README.md)构建模拟器。配置好变量后重新运行 `uv run --locked --extra client python -m pytest -q -ra`，查看跳过的用例与原因。

| 环境变量 | 用途 |
| --- | --- |
| `TEAM_HUB_CLAUDE_BIN` | Claude Code 原生可执行文件，Windows 使用 `claude.exe` |
| `TEAM_HUB_DESK_REPO` | 含 Bridge、迁移脚本和模拟器的硬件仓库根目录 |
| `TEAM_HUB_DESK_TOUCH` | 构建出的 `hub-device-tests`，用于 LVGL 触摸回包 |
| `TEAM_HUB_DESK_SIM` | 构建出的 `agent-buddy-sim`，用于 `test_visitor_usb_frame` 逐像素检查来访者与目标图案 |
| `TEAM_HUB_DESK_SHOT`、`TEAM_HUB_HD_SHOT` | 可选，分别指定原图与精细造型的 PPM 输出文件路径 |

以下示例使用 POSIX shell 和单配置 CMake 构建。

```sh
export TEAM_HUB_CLAUDE_BIN="$(command -v claude)"
export TEAM_HUB_DESK_REPO="$(cd ../agent-buddy-esp32 && pwd)"
export TEAM_HUB_DESK_TOUCH="$TEAM_HUB_DESK_REPO/simulator/build/hub-device-tests"
export TEAM_HUB_DESK_SIM="$TEAM_HUB_DESK_REPO/simulator/build/agent-buddy-sim"
uv run --locked --extra client python -m pytest -q -ra tests/test_plugin_cli.py tests/test_personal_api.py tests/test_desk_control.py
```

### Windows 交互式会话

先设置 CLI、硬件仓库和触摸测试程序路径。使用多配置构建时，程序可能在 `RelWithDebInfo` 等子目录中。支持 ConPTY 的 Windows 可额外运行以下命令。

```powershell
$env:TEAM_HUB_INTERACTIVE = '1'
uv run --locked --extra client --with pywinpty==3.1.2 --with pyte==0.8.2 python -m pytest -q -ra tests/test_interactive_desk.py
```

交互式测试使用临时项目、独立配置和本地模型响应。只测网页交办或两个终端分别接收提醒时，无需硬件仓库与触屏程序。小屏用例另用虚拟串口覆盖无配对答题、同一会话交替从小屏和网页接单、在小屏查看来源并发送、网页同步已答复。CLI 信任提示的语言或界面变化可能影响测试。

## 现场验收

- 用团队 HTTPS 地址、两台电脑和各自的 Claude 账号完成一次[双人问答](SCENARIOS.md)。核对实际模型是否遵循技能说明、完整显示预览并保护私有资料。
- 取得授权后，在真实设备验证 USB 重连、来访形象、标题权限、长文翻页、提示音和离席静音、本机审批优先级及撤销后的清空。模拟器与虚拟串口不能证明实体触摸或扬声器效果。
