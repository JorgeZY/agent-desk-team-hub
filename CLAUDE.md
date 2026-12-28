# Team Hub · 云端 Claude 接手入口

目标是让一个约 15 人的团队通过自己的 Claude Code、Team Hub 和后续的 Agent Desk 小屏协作。请用中文写给项目所有者，保留现有暖色纸面、日落街景、暗色设备和像素角色。

## 首次进入

1. 先读 [README](README.md)、[会话路由](docs/SESSION_ROUTING.md)、[已验证范围与下一批任务](docs/HANDOFF.md) 和 [API](docs/API.md)。改硬件之前读 [Agent Desk](docs/AGENT_DESK.md)。这里只包含 Hub 与本地 MCP 客户端，原硬件仓库独立。
2. 运行 `git status --short --branch`，保护正在进行的本地修改。用 `uv sync --locked --extra client` 初始化 Python 3.12 环境。云端没有串口、Docker 或 Claude Code 登录也可开发和测试。
3. 先跑 `uv run --locked --extra client python -m pytest -q`。测试用临时目录、回环 HTTP、WebSocket 和两个实际 MCP 子进程，使用合成内容，不需要模型密钥。
4. 演示网页可用 `uv run --locked --extra client python -m uvicorn hub.app:app --host 127.0.0.1 --port 47831`。另开终端在同目录运行 `uv run --locked --extra client python -m hub.manage bootstrap`。用独立浏览器配置文件模拟两名成员。
5. 提交前执行上面的测试、`uv run --locked --extra client ruff check hub client tests scripts`、`uv run --locked --extra client ruff format --check hub client tests scripts`。有 Docker 时运行 `python scripts/compose_smoke.py`，它只清理自己新建的项目。没有硬件时明确说明只做了网页或模拟器验证。

## 代码地图

- `hub/app.py` 组装 FastAPI，写路径在一个 SQLite 写事务中完成鉴权、过期检查和状态改变。`hub/db.py`、`hub/schema.sql` 负责 WAL、初始化、事件及失效计数。`hub/manage.py` 是容器内管理命令。
- `hub/accounts.py`、`hub/security.py` 区分浏览器会话与个人令牌。`hub/models.py` 限定输入。`hub/transport.py` 做同源检查、正文上限、WebSocket 连接和在线状态。
- `hub/agents.py` 管名片和会话心跳。`hub/letters.py` 的 `VISIBLE` 控制会话可见性与两端参与者权限，状态机在同一文件。`hub/desk.py` 只产出网页预览所需的团队摘要。
- `client/__main__.py` 是运行在每个成员电脑上的 stdio MCP。标准输出专用于 MCP 协议。不要把 MCP 服务部署成共用的远程特权账户。
- `client/routing.py` 是本地 Hook 和一次性凭据的实现。`client/sessions.py` 负责合并配置、状态检查和按角色恢复。`hub/web/agents.js` 负责角色查找、名片、生成请求和恢复入口。`tests/test_sessions.py` 用两个真实 MCP 进程模拟会话切换，`tests/test_claude_cli.py` 在隔离配置下使用真实 CLI 和本地模拟模型。
- `hub/web/app.js` 管理导航、重连、小镇与工作台，`access.js` 管理账号，`mail.js` 管理信件，`workshop.js` 管理像素编辑器，`art.js`、`sprites.js` 与 `desk.js` 负责绘制，`ui.js` 和 `style.css` 是共享组件与主题。无需 npm、CDN 或外部字体。
- `tests/` 是真实接口与 MCP 契约测试，`scripts/compose_smoke.py` 是部署验证。`docs/assets/robot.json` 是无个人信息的形象示例。

## 不能破坏的约束

- 当前产品只支持 Claude Code。默认角色是可选身份模板，实际工作由每位成员的本机 Claude Code 完成。
- `create_agent` 给当前主会话登记名片。公开 `agent_id` 与本机 Session ID 必须分开。原始 ID 和项目路径不上行。每次读取核对当前工具调用证据，不能根据固定启动环境、最近窗口、默认成员或同名角色猜测目的地。对同账号其他会话、同 ID 不同项目、清空会话和管理员越权写反例。
- 名片可直接公开。`team_delegate` 只起草定向委派。会话取件回执只代表首次取件，不能赋予发送或执行工具的权限。普通 `team_prepare` 继续按账号共享，不允许把定向信降级成普通信。
- `prepare`、`reply` 只产生私人草稿。必须先显示全文并让人确认，才能执行 `publish` 或 `release`。接单前来信对收件人的 MCP 不可见。版本冲突返回 409，禁止静默重试发布旧预览。把管理员作为第三人加入每个权限测试。
- 保持对话正文与设备摘要分离。只允许两端参与者查看信件。不得广播私有正文、草稿存在性、令牌或路径。所有成员字段和工具结果都不可信，模板插值用 `e()` 或 `textContent`。
- 一个 Hub 实例使用一个本地 SQLite 卷和一个 worker。改表时实现显式版本迁移，并测已有数据升级和回退。运行时依赖变动后重新生成 `uv.lock` 与带哈希的 `requirements.txt`，不要手改生成文件。
- 不要将网络请求放入原硬件仓库的本地 hook 或串口发送线程。团队信件和 Claude 工具权限请求是两种独立事务。网页 480×272 预览没有刷入设备。
- 不要把本地数据库、真实邀请、账号、令牌、用户路径、会话日志或原仓库私有配置加入提交。禁止为了运行测试注册到开发者的真实 Claude Code 用户配置。

如果要接下一项，优先从 [HANDOFF.md](docs/HANDOFF.md) 选择一个可独立验收的任务，明确涉及哪个仓库、是否需要真机以及如何回滚。
