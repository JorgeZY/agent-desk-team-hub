# 交给下一位 Claude Code 开发者

基线版本为 `0.1.0`。交接目标是让一支十几人的团队用自己的 Claude Code 互相请教，并为每人一台 Agent Desk 提供未来的只读协作入口。

先看根目录 [CLAUDE.md](../CLAUDE.md)，再读 [API](API.md) 和 [硬件实现](AGENT_DESK.md)。代码仓库是私有的，云端开发环境必须获得该仓库的读取权限。无需把设备代码仓库、团队数据库、用户凭据或生产环境密钥一起上传。硬件说明引用原项目的固定提交，网络不可用时仍能按本文运行 Hub 测试。

## 当前已经可以做什么

- 通过 Docker Compose 启动 Hub，首次用容器控制台的建镇码注册管理员。批量创建邀请、停用普通成员、管理个人令牌、备份及恢复。后端为 FastAPI + SQLite WAL，单进程。
- 打开网页中的像素小镇，查找成员与技能，设置手动协作状态。在线数来自 WebSocket 连接，不能推断同事的工作时间或模型运行状态。
- 在工坊使用六个默认角色模板，修改角色名、技能和像素形象。用 [robot.json](assets/robot.json) 复现自绘头像。工坊导入文件不会携带账号信息。
- 发件人起草并核对，收件人选择是否接单。回复草稿经本人发布后对方才能取回。用户可撤回未答复请求、婉拒、见到过期状态、标记完成。一次协作有且只有一位收件人。跨角色的下一步要单独选人、起草和确认。
- 本机 MCP 已提供六个工具。凭据按成员与设备区分。不要为团队搭一台共用 Claude Code 进程。可通过网页手动完成所有业务操作。
- 查看真实待办的 480×272 网页预览和 JSON 摘要。原仓库的 USB、固件和用户 hooks 没有更改。当前没有通过硬件远程接单或发布答复的路径。

## 已做的验证

| 范围 | 方法 | 结果与边界 |
| --- | --- | --- |
| HTTP、WebSocket、SQLite | `tests/test_hub.py`，本机临时端口与独立库 | 覆盖邀请、会话、角色和输入限制、过期、越权、幂等、草稿版本、并发竞争、实时通知与 105 封信的搜索分页 |
| MCP | `tests/test_mcp.py` | 官方客户端启动两个独立 stdio 进程，通过真实 HTTP Hub 交换测试内容，网页身份执行人工决策 |
| Claude Code CLI | 在临时 `CLAUDE_CONFIG_DIR` 下运行 `claude mcp add` 和 `claude mcp list` | 已在 Windows 的 Claude Code 2.1.330 上得到 Connected。没有调用付费模型，没有验证真实模型挑选工具的质量 |
| 设备摘要 | `tests/test_desk.py` | 权限、四个自绘头像、长 Unicode 名称、三条上限、2 KiB 预算和同秒排序 |
| 页面 | Edge + Playwright 独立浏览器上下文 | 建镇、批量邀请、加入、跨账号收发与归档、头像导入和保存、镜像、撤销重做、手机及桌面检查。截图使用合成资料 |
| 部署 | `scripts/compose_smoke.py --no-build` | WSL Ubuntu 内的独立 Docker Engine。15 个账号、14 封并发接单回复、容器重启、在线备份与新卷恢复。镜像以校验过的本地基础镜像和哈希锁定的 wheel 构建 |
| 未验证 | 真机、团队的真实网络和外部系统 | 没有刷写、USB 传输、触摸测试、公司 HTTPS 验收、邮件日历接入或云端模型调用 |

如需重新验证浏览器，先使用[场景演练](SCENARIOS.md)。用两个独立浏览器上下文检查对方在每个确认节点前可以看到什么，同时刷新第三位成员的信箱。把页面宽度切到 320、390、768、1024 和 1366，核对街景标签、写信按钮、弹窗、长中文、角色编辑和键盘操作。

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
