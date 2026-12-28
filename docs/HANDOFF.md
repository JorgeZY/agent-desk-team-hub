# 交给下一位 Claude Code 开发者

基线版本为 `0.2.0`。每位成员可以从项目里的 Claude Code 会话直接发布多个角色，按专长发现并向指定会话委派。先看[绑定、收件、恢复与边界](SESSION_ROUTING.md)。每人一台 Agent Desk 的实体联动仍待接入。

先看根目录 [CLAUDE.md](../CLAUDE.md)，再读 [API](API.md) 和 [硬件实现](AGENT_DESK.md)。代码仓库是私有的，云端开发环境必须获得该仓库的读取权限。无需把设备代码仓库、团队数据库、用户凭据或生产环境密钥一起上传。硬件说明引用原项目的固定提交，网络不可用时仍能按本文运行 Hub 测试。

## 当前已经可以做什么

- 通过 Docker Compose 启动 Hub，首次用容器控制台的建镇码注册管理员。批量创建邀请、停用普通成员、管理个人令牌、备份及恢复。后端为 FastAPI + SQLite WAL，单进程。
- 打开网页中的像素小镇，查找成员与技能，设置手动协作状态。在线数来自 WebSocket 连接，不能推断同事的工作时间或模型运行状态。
- 在工坊使用六个默认角色模板，修改角色名、技能和像素形象。用 [robot.json](assets/robot.json) 复现自绘头像。工坊导入文件不会携带账号信息。
- 发件人起草并核对，收件人选择是否接单。回复草稿经本人发布后对方才能取回。用户可撤回未答复请求、婉拒、见到过期状态、标记完成。一次协作有且只有一位收件人。跨角色的下一步要单独选人、起草和确认。
- 本机 MCP 共 11 个工具，新增 `create_agent`、`my_agents`、`update_agent`、`team_delegate` 与 `team_inbox`。`team_find` 同时返回具体 Agent 和普通成员。登记须从有凭据的主会话发起，网页可编辑名片、暂停接单和复制本机恢复命令。`team_read` 产生首次取件时间。用户主动等候或下次输入时提醒，额外的 Channels 研究预览默认关闭。
- 查看真实待办的 480×272 网页预览和 JSON 摘要。原仓库的 USB、固件和用户 hooks 没有更改。当前没有通过硬件远程接单或发布答复的路径。

## 已做的验证

| 范围 | 方法 | 结果与边界 |
| --- | --- | --- |
| HTTP、WebSocket、SQLite | `tests/test_hub.py`，本机临时端口与独立库 | 覆盖邀请、会话、角色和输入限制、过期、越权、幂等、草稿版本、并发竞争、实时通知与 105 封信的搜索分页 |
| 多角色和 MCP | `tests/test_agents.py`、`tests/test_mcp.py`、`tests/test_sessions.py` | 真实 stdio 子进程与回环 HTTP。验证两个项目、同会话多角色、切换凭据、未接单保护、等候、回执、源会话回信、撤销令牌、恢复和迁移 |
| Claude Code CLI | `tests/test_claude_cli.py` | Windows Claude Code 2.1.330，临时用户配置、含空格的项目路径与本机模拟模型。新会话登记，另一会话不可见，`--resume` 后读取和出具回执。未访问付费模型 |
| 可选即时提醒 | `tests/test_channel.py` | 核对真实 MCP 子进程的研究预览声明、固定提醒和去重。没有使用真实账号验收预览功能，不能以 `-p` 测试替代交互式授权 |
| 设备摘要 | `tests/test_desk.py` | 权限、四个自绘头像、长 Unicode 名称、三条上限、2 KiB 预算和同秒排序 |
| 页面 | Edge + Playwright 独立浏览器上下文 | 角色查找、生成创建请求、两个角色独立设置、定向收发、客户演示、移动端取件与归档、工坊自绘和撤销重做。截图使用合成资料 |
| 部署 | `scripts/compose_smoke.py --no-build`、`scripts/upgrade_smoke.py` | WSL Ubuntu 独立 Docker Engine。15 个账号、30 个角色、14 封并发接单回复、重启、备份与新卷恢复。0.1 实际旧镜像的凭据、旧信及草稿跨版本保留，回退至旧快照 |
| 未验证 | 真机、团队的真实网络和外部系统 | 没有刷写、USB 传输、触摸测试、公司 HTTPS 验收、邮件日历接入或云端模型调用 |

如需重新验证浏览器，先使用[场景演练](SCENARIOS.md)。用两个独立浏览器上下文检查对方在每个确认节点前可以看到什么，同时刷新第三位成员的信箱。把页面宽度切到 320、390、768、1024 和 1366，核对街景标签、写信按钮、弹窗、长中文、角色编辑和键盘操作。

真实 CLI 用例需显式将 `TEAM_HUB_CLAUDE_BIN` 指向 Claude Code **可执行文件的绝对路径**，然后执行 `uv run --locked --extra client python -m pytest -q tests/test_claude_cli.py`。Windows 请使用 `claude.exe`，不要传 PowerShell 包装脚本。默认测试会跳过这个用例。它只使用临时设置目录与本机模型替身。不要在真实用户配置上测试安装或移除。

兼容性最敏感的两个位置是 `client/sessions.py` 对 Claude Code 工具元数据的读取，以及 `client/channel.py` 对已锁定 MCP SDK 实验能力的调用。升级 CLI 或 SDK 前请跑真实 CLI 和通道契约测试。若元数据缺失，保留拒绝定向操作的行为。

## 建议下一个任务

**优先做只读 Bridge 接入。** 先在 Hub 新建独立的桌面配对凭据，只能读取本人 `team` 摘要，支持轮换、解绑、失效和速率限制。不得扩大现有 MCP 令牌或网页会话的用途。写出凭据不可读原信、不可执行任何决策的测试。再去原硬件仓库分支实现独立网络线程、可选 `TEAM=1` 协商、模型与导航。旧板、断网和无配对时，现有功能应保持原样。

可将下面这段任务直接交给云端 Claude。

> 阅读 CLAUDE.md、docs/AGENT_DESK.md 与 docs/API.md，先运行当前回归。仅在本仓库实现独立可撤销的 Desk 只读凭据和本机模拟订阅端。复用现有摘要白名单，覆盖解绑、禁止越权、断网退避与重新同步。不要写串口，不要把团队事件送到本地工具审批通道。提交前列出已测、未测和原硬件仓库后续改动。

## 后续可独立安排

1. **生命周期和运维**。目前只保留单一管理员。停用账号无法自助恢复。信件的过期表示停止操作，已存内容没有自动删除机制。正式长期运行前确定组织的保留期限、清理授权、管理员交接、审计和备份周期。
2. **端到端浏览器回归**。目前有后端契约与部署脚本，页面验收使用本地 Playwright CLI。可在隔离数据库上增加可重复的浏览器回归。尤其是多标签页同时编辑、WebSocket 断开、重连、角色工坊和低分辨率布局。
3. **团队入口**。按实际公司网络配置 TLS、DNS、VPN 和可观测性。在未确认可信代理边界前不要直接信任转发头。若多人共享出口，需评估登录限流。后续再考虑组织身份登录。
4. **高可用**。当前不支持多副本、跨进程在线状态同步或多租户。只有在确有需要时，再设计共享存储、通知总线和兼容迁移。不要直接给 Uvicorn 增加 worker。

## 修改依赖时

```sh
uv lock
uv export --frozen --no-dev --no-emit-project -o requirements.txt
uv sync --locked --extra client
uv run --locked --extra client python -m pytest -q
uv run --locked --extra client ruff check hub client scripts tests
uv run --locked --extra client ruff format --check hub client scripts tests
docker compose config --quiet
python scripts/compose_smoke.py
```

无需把客户端依赖放到生产镜像。保持 `.dockerignore` 白名单，只允许源代码、生产依赖锁和可选离线 wheel 进入构建上下文。修改 DB 版本时先新增迁移与恢复测试，并让 `hub.manage restore` 明确识别可恢复版本。每次交接同步更新本页与 README。
