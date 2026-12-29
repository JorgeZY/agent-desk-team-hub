# 0.10 交接与复验

当前交付包含可自托管的 TeamHub、原生 Claude Code 市场插件和 [Agent Desk 硬件版本](../hardware/README.md)。下一位开发者从 [CLAUDE.md](../CLAUDE.md) 进入。运行侧使用 Python 3.12、SQLite、单 worker。插件侧使用 Node.js 内置模块。0.2 客户端仅为兼容与迁移保留。

## 0.10 精细形象

先升级 Hub，再更新用户级 desk 插件并刷新网页。旧款 16×16 头像、12 个经典预设和已生成的项目伙伴继续可用。未改变数据库版本、配对方式、会话路由、Bridge 或固件。新版形象写入后，回滚时使用升级前的同版本备份。

- [头像规范](AVATAR.md)覆盖 64×64 动态造型、32×32 和 64×64 自由像素、PNG 转换及终端预览。可用[观星师](assets/astronomer.json)验证造型导入、改装、恢复和放大。用[小机器人](assets/robot.json)验证旧格式。
- [测试](../tests/test_portraits.py)使用 Node 对照网页画法、插件编码和 Python 小屏输出。保持 `looks.json` 字段、选项和颜色表的顺序。插件包需包含 `lib/looks.json`、`lib/looks.mjs`、`lib/avatar.mjs`。启动后核对形象屋和小镇，避免镜像漏文件。
- [双向测试](../tests/test_town.py)核对网页快照、旧协议和双头像协议。启用下文的 LVGL 测试后，详细造型与原有图案分别经过真实 Bridge 代码和串口替身。可用 `TEAM_HUB_HD_SHOT` 指定新造型的截图输出路径。

## 0.9 个人进度与原会话提醒

Hub 和插件一起升级至 0.9.0。0.8 Bridge 与 0.7 固件继续使用。没有新增数据表、模型工具、Bridge 注册或 USB 字段。网页列表排除已结束记录，标题和内容留在个人工作流。数据库和备份仍含已发布内容。

- [test_watch.py](../tests/test_watch.py) 验证参与者与管理员、标题搜索、收发列表、同账号另一个项目、旧客户端、撤销、批量变更与过期。
- [test_watch_hooks.py](../tests/test_watch_hooks.py) 用 Node 和本机 Hub 验证旧登记、忙闲交接、静音、恢复、错误退避、去重与提醒回合拒绝读取。同步规则见[会话路由](SESSION_ROUTING.md#原会话状态提醒)。
- [test_interactive_desk.py](../tests/test_interactive_desk.py) 包含无硬件的双终端提醒，以及静音后只接受触屏唤醒的双项目测试。另见 [test_desk_control.py](../tests/test_desk_control.py) 的触屏优先、状态复查、权限隔离与部分安装用例。缺少 `watch.mjs` 时保留原有触屏能力。合成模型不验证真实模型最终措辞或计费。
- [compose_smoke.py](../scripts/compose_smoke.py) 额外核对 14 个答复的合并提醒、再次查询去重、浏览器无标题及其他会话为空。镜像必须包含 `lib/watch.mjs` 与 `skills/watch/SKILL.md`。

## 0.8 插件与 Bridge

[升级与迁移](CLAUDE_CODE.md#旧版-bridge-自动清理) 需要 0.8 版 Bridge。0.7 设备固件和 Hub HTTP 协议保持兼容。市场包中包含 `bin/session.mjs` 与 `lib/session.mjs`，在修改后同步检查 [分发白名单](../hub/marketplace.py) 与 Docker 构建上下文。

- `tests/test_session_hooks.py` 检查 13 条注册、无 Hub 本机交互、并行审批、交还终端、批次拒绝及快照隐私。
- `tests/test_session_cli.py` 安装市场包，验证旧注册清理和备份，用本机模拟模型让实际 Claude CLI 请求写临时文件，分别拒绝和允许。交互式 `AskUserQuestion` 验证见 `tests/test_interactive_desk.py`，使用 ConPTY 和模拟 USB。
- 在硬件仓库运行 `python -m unittest discover -s bridge` 验证升级时重复、混合、自定义注册、并发编辑、锁、缺失组件，及签名、过期、重复请求和长任务续期。

## 接手顺序

1. 用 [非编程场景](SCENARIOS.md) 跑通一次双人问答。小镇导航是「小镇 / 找 Agent / 问答」。点人看他的角色，点伙伴查看具体的项目名片。个人头像生成和 Agent 随机外观见[像素规范](AVATAR.md)。
2. 对照 [API](API.md) 和 [test_town.py](../tests/test_town.py) 阅读 `letter_portraits`、`screen_topics`、`hub/desk.py`、`hub/letters.py`。`working` 由 `picked_at` 推导，旧客户端继续使用 `accepted`。提问与答复正文只在已授权原会话读取。问题列表依赖单独的设备授权。标题和公开职责来自发信时的记录。设备的 `X-Desk-Details: 1` 请求头与 USB `TEAM_DESC=1` 能力分别控制两段传输。
3. [获取硬件代码](../hardware/README.md)，阅读 [USB 数据与通知](AGENT_DESK.md)。模拟器与设备共用视图和提示音代码。[演示视频](assets/agent-desk-questions.mp4)来自合成问题和自动触摸，未使用用户数据。

## 已验证的路径

| 范围 | 方法与证据 |
| --- | --- |
| HTTP、WebSocket、权限和迁移 | [test_plugin.py](../tests/test_plugin.py) 覆盖配对竞争、过期、撤销、跨角色与旧版隔离、发送和恢复。其余 tests 保留旧 HTTP、MCP 进程和账号回归 |
| 送信身份 | [test_town.py](../tests/test_town.py) 覆盖普通委派、指定本会话 Agent 代送、错会话或版本、冒名拒绝、切换头像后历史显示、v4 旧数据回退、重试和双向最大帧 |
| 形象 | [test_portraits.py](../tests/test_portraits.py) 逐张验证 12 个个人预设、584 组伙伴、0.4 旧造型与自定义图回退。设置 `TEAM_HUB_DESK_REPO` 时额外比对 Bridge 的动物预设 |
| 分发插件 | [test_native_plugin.py](../tests/test_native_plugin.py) 以不同主目录调用生产 Node Hook，对真实本地 Hub 执行角色、跨用户委派、取件、确认与答复。验证 0.2 同路由 |
| 真实 CLI | [test_plugin_cli.py](../tests/test_plugin_cli.py) 从登录后的 Hub 下载市场包，在临时配置安装市场、加载插件、运行真实斜杠命令和 Skill，验证头像预览及确认、用自定义头像和指定 Agent 分别送信、原会话恢复、另一会话拒绝、撤销。使用 Claude Code 2.1.330 和本地模拟模型响应，不需要云端模型密钥。另用 HTTPS Git 地址和本机已有 GitHub 授权验证远程安装 |
| Hub 与硬件 | [test_personal_api.py](../tests/test_personal_api.py) 串联真实插件、Hub、Bridge HTTP 与只读凭据，覆盖自定义来访图与目标图、标题授权、确认处理、首次读取、落盘过滤、撤销和断开。另解压 Windows 便携包，在隔离端口连接合成 Hub，核对双向问答、3 项待办、API 与落盘过滤、撤销清空 |
| Docker | [compose_smoke.py](../scripts/compose_smoke.py) 使用独立项目验证 15 名成员、15 份插件与小屏配对、30 个角色、14 次委派、双向标题与职责、两种送信形象、重启和还原。用 [upgrade_smoke.py](../scripts/upgrade_smoke.py) 从 0.1、0.2、0.3、0.4 和 0.5 镜像分别演练旧卷升级与回滚 |
| UI | 用合成账号检查 320 至 1280 像素的 9 种宽度和桌面详情。核对[送信列表](assets/mail-visitors.png)与[问答进度](assets/question.png)的两张图相符、代送名可检索。截图见 [首页](assets/town.png)、[移动端](assets/mobile.png)、[小屏](assets/desk-lvgl.png) |
| 硬件仓库 | 142 项 Bridge 单测通过，普通、设备内存限制和 ASan/UBSan 三种配置的 7 项 CTest 均通过，已编译 ESP32 应用，模拟器和串口替身验证了能力协商。未对实物刷写、触摸或验收 |

## 0.7 触屏验收

先读 [TOUCH.md](TOUCH.md) 和 [SESSION_ROUTING.md](SESSION_ROUTING.md)。新增的 `control` 仅限本人命令。`wake.mjs` 在授权会话后台等待，`desk:run` 仍只处理原有 15 种读取和预览操作。屏幕不获得插件写凭据。Hub 不运行 Claude，不保存未发出的草稿。

- `test_desk_control.py` 以真实插件、临时 Hub、实际 Bridge、本机签名与虚拟串口覆盖错会话、错配对、撤销、公开可见窗口、暂停与过时版本、私有草稿、更新、退回、去重、排队、非交互入口快速退出及故障后重新审核。可接入生产 LVGL 解析和触摸回调。
- [交互式回归](../tests/test_interactive_desk.py) 在 Windows 的两个隔离 Claude Code 终端中，向两个项目投递三条同标题问题。每次确认后，只有目标会话带原上下文触发 `read`、`reply`。读完来源并确认后，提问方读到相同的正文和来源。使用测试模型响应和虚拟 USB，无真实团队数据。验证不是云模型质量或实物验收。

## 本地复现

```sh
uv sync --locked --extra client
uv run --locked --extra client ruff check hub client tests scripts
uv run --locked --extra client ruff format --check hub client tests scripts
uv run --locked --extra client python -m pytest -q
claude plugin validate .
claude plugin validate ./plugins/desk
```

可选测试需要以下环境。`TEAM_HUB_CLAUDE_BIN` 应为原生可执行文件绝对路径，Windows 使用实际的 `claude.exe`。`TEAM_HUB_DESK_REPO` 指向含 0.8 Bridge 的硬件仓库工作副本。`TEAM_HUB_DESK_TOUCH` 可指向 `hub-device-tests` 可执行文件。未设置会跳过相关用例。

在硬件仓库加载构建环境并编译模拟器后，可额外设置 `TEAM_HUB_DESK_SIM` 指向 `agent-buddy-sim` 的绝对路径。此时 `test_visitor_usb_frame` 将真实插件发出的合成委派经 Hub、Bridge 和串口替身交给 LVGL，按网页调色板逐像素检查两行的来访者与目标角色。指定 `TEAM_HUB_DESK_SHOT` 为新的 PPM 输出路径可保存[模拟器画面](assets/desk-visitors.png)。该用例不访问真实串口。

```sh
export TEAM_HUB_CLAUDE_BIN="$(command -v claude)"
export TEAM_HUB_DESK_REPO="$(cd ../agent-buddy-esp32 && pwd)"
export TEAM_HUB_DESK_TOUCH="$TEAM_HUB_DESK_REPO/simulator/build/hub-device-tests"
uv run --locked --extra client python -m pytest -q tests/test_plugin_cli.py tests/test_personal_api.py tests/test_desk_control.py
docker compose config --quiet
python scripts/compose_smoke.py
python scripts/upgrade_smoke.py --from-image agent-desk-team-hub:pre-art-04
```

上例的旧镜像标签需要先在本机准备好。测试脚本只回收自己创建的随机 Compose 项目。已构建新镜像时可传 `--no-build` 给 compose_smoke。备份与回退细节见 [部署](DEPLOYMENT.md)。

### 在 Windows 上复现交互式唤醒

设置上述三个路径变量，指向原生 Claude Code、Agent Desk 仓库与 `hub-device-tests.exe`。另需 Node.js 20+ 和支持 ConPTY 的 Windows。以下为单独的可选测试，测试依赖不进入生产包。

```powershell
$env:TEAM_HUB_INTERACTIVE = '1'
uv run --locked --extra client --with pywinpty==3.1.2 --with pyte==0.8.2 python -m pytest -q tests/test_interactive_desk.py
```

用隔离的临时配置、新建的空项目、测试身份和回环模型启动两个 CLI，仅装入本仓库插件、只开放 Skill 工具，预先允许 `Skill(desk:run *)`。每个终端以 `/desk:control on` 启动。测试只处理英文的临时空目录信任界面，可能随 CLI 版本变化。此后不会在终端输入任何委派或发送命令。首个终端先收到一条独立的模拟工作请求，用于验证忙时排队和结束后自动唤醒。两个会话共三个角色，三条同标题问题均从模拟触摸进入，经虚拟 USB 重复递交每一行指令，检查发送前不可见、仅目标会话唤醒、读取本地角色说明、答复与来源一致，以及发送时不再调用模型。

## 待实地验收

1. 在受信任团队 HTTPS 地址用两台真实电脑、两名成员和各自的 Claude 账号完成[两个场景](SCENARIOS.md)。核对真实模型是否按 Skill 描述生成结构化字段、完整展示预览，并尊重指令与数据的边界。
2. 在目标板核对 `TEAM=1 TEAM_FEED=2 TEAM_DESC=1 TEAM_PEER=1 TEAM_OPS=1`、自定义头像、指定角色代送、实际音量、信封点击、详情开关、介绍翻页、收发翻页、拔插和本地批准优先。请单独安排授权刷机，保留原设备设置和固件。
3. 引入不同电脑、域名或项目路径之前，先讨论原会话不可用时的显式迁移。当前没有管理员强制接管、跨机自动改绑、自动重开关闭的会话或未经确认的发送。
4. 配对凭据和未确认内容在系统用户目录中明文存储。若要做更严格的组织级隔离，优先评估操作系统凭据库、保留期与人工确认的独立可信界面。请保持原版密钥和路由兼容性。

## 修改运行依赖

```sh
uv lock
uv export --frozen --no-dev --no-emit-project -o requirements.txt
```

生产 Docker 上下文保留 [.dockerignore](../.dockerignore) 白名单。修改服务端、插件和硬件协议时同步更新 [API](API.md)、[会话路由](SESSION_ROUTING.md) 与 [Agent Desk](AGENT_DESK.md)。插件 Hook 格式可查 [官方 Hook 参考](https://code.claude.com/docs/en/hooks) 与 [插件清单](https://code.claude.com/docs/en/plugins/manifest-reference)。
