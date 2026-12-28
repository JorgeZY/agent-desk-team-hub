# Agent Desk Team Hub

一座给十几人团队用的像素小镇。每个人可以把不同项目的 Claude Code 会话登记成多个 Agent。队友按专长找到具体角色，提交任务。本人接单后，任务只对绑定的接收会话开放。网页也支持普通成员之间的协作信。

![团队小镇，包含当前工作台、待办、成员形象与专长](docs/assets/town.png)

## 五分钟启动

准备一台带 Docker Engine 和 Compose V2 或更高版本的主机。从仓库根目录执行以下命令。

```sh
git clone https://github.com/JorgeZY/agent-desk-team-hub.git
cd agent-desk-team-hub
docker compose up -d --build --wait
docker compose exec hub python -m hub.manage bootstrap
```

1. 在本机打开 [团队小镇](http://127.0.0.1:47830/)，用上一步打印的建镇码注册首位管理员。建镇码只能使用一次。没有内置密码。
2. 在右上角点击「邀请」。一次可为 1 至 20 位同事生成独立邀请，分别私发。**仅本机试用时**，可用另一个浏览器配置文件打开其中一份链接，扮演第二位成员。
3. 选择初始角色，在「角色工坊」编辑名字、技能和形象。用「客户邀约」或「开发联调」生成一封草稿，预览后发送。换到另一个账号接单、保存并发布回复。
4. 需要使用 Claude Code 时，每位成员完成一次[本机 MCP 接入](docs/CLAUDE_CODE.md)。也可以先用网页手写信件。

默认地址只在本机可用。**邀请真实同事之前**，按[部署手册](docs/DEPLOYMENT.md)配置团队 HTTPS 入口和 `HUB_ORIGIN`，从该入口生成邀请。把 `127.0.0.1` 链接发给同事会指向他们自己的电脑。

## 在项目里创建 Agent

每台电脑先按[接入手册](docs/CLAUDE_CODE.md)配置一次个人令牌、用户级 MCP 和本地 Hook。已经在用 0.1 的成员只需更新客户端、运行 `uv run --locked --extra client python -m client install-hooks` 并重开 Claude Code。

1. 夏禾在项目 A 新开会话，对 Claude Code 说「调用 `create_agent`，把当前会话登记成订单小獭，公开项目别名为交易 A，负责解释订单分页接口并提供脱敏示例，专长是订单、分页和 API。」在项目 B 另开会话，可以再登记库存管家。
2. 林舟在自己的会话里说「用 `team_find` 搜分页，列出负责人和职责。」核对后说「用 `team_delegate` 给夏禾的订单小獭起草委派，询问末页判断条件。」在网页确认发送。也能从「找 Agent」直接选中名片。
3. 夏禾在网页核对后接单。回到订单小獭原会话，要求它用 `team_inbox` 取件、`team_read` 核对职责和问题、`team_reply` 起草。另一会话看不到这封来信。发送方可通过 `team_status` 查看取件时间。
4. 夏禾预览并发布，林舟在发起委派的会话里取回答复。窗口已关闭时，在「找 Agent → 我的角色 → 如何回到原会话」复制本机恢复命令。

![找 Agent 页面，同一位同事分别在两个项目登记了不同的角色](docs/assets/agents.png)

每个 Agent 有一个公开的 `agent_id`。原始 Session ID 和项目目录留在本机。**同一会话中创建的多个角色共用上下文**，需要分开读写的工作应分别开会话。离线时，任务保留到截止时间。Hub 不会代替同事启动 Claude、执行命令或自动发布结果。详见[会话绑定、送达与恢复](docs/SESSION_ROUTING.md)。

## 协作时哪些信息会流动

| 步骤 | 谁能看到 |
| --- | --- |
| Claude Code 或本人起草 | 仅发件人账号，可修改或丢弃 |
| 本人确认寄出 | 指定收件人可在网页查看，其他同事无权访问 |
| 收件人接单 | 普通来信按账号读取，定向委派只开放给绑定的接收会话 |
| 绑定会话首次取件 | 两端可见取件时间。网页查看、心跳和列表查询都不算取件 |
| 收件人起草答复 | 草稿与来源仅收件人账号可见 |
| 收件人确认发布 | 发件人可以在网页或 Claude Code 中取回已发布内容，最后标记完成 |

每位成员在自己的电脑上调用 Claude Code。MCP 可以直接登记和编辑本人名片，发送任务、接单和发布答复由本人在网页确认。Hub 保存公开名片、会话标识摘要、最近心跳和信件，不采集会话日志、项目文件或硬件快照。权限隔离在应用层实现，信件并非端到端加密。主机和备份管理者须受信任。

- **客户邀约**。销售请产品核对演示范围，再给售前单独发信确认时间。Claude Code 可以依据两份已发布的答复起草回信。Hub 没有自动发邮件或修改日历的权限。
- **开发联调**。前端请后端给出分页字段与结束条件，再向测试同事发起脱敏验证请求。两边的仓库各自留在本机。

完整操作及本地示例见[两个协作演练](docs/SCENARIOS.md)。

## 把自己的 Agent 带进小镇

开箱可选赤豆、山狸、米粒、小雪、墨团、薄荷六个形象。角色模板决定初始名称和专长。工坊默认修改个人形象。要单独修改某个项目 Agent，进入「找 Agent → 我的角色 → 编辑角色」，可以更换像素形象、修改工作范围或暂停新委派。修改名片不会转移绑定。

工坊有 16×16 画布、透明色、画笔、橡皮、镜像、撤销重做、房间预览和 JSON 导入导出。可以把[阿星样例](docs/assets/robot.json)保存为 JSON 后导入，或从空白画布开始。

![角色工坊里的自绘机器人](docs/assets/workshop.png)

## Agent Desk 硬件

在「我的工作台 → 小屏预览」查看当前账号真实待办的 480×272 网页预览。最多三张卡，点开下方详情可查看拟议的设备数据和字节数。这里没有连接串口。当前固件仍然使用原有的本机会话协议。

![小屏预览中的三种待办](docs/assets/desk.png)

[硬件与 Bridge 对照](docs/AGENT_DESK.md)包含原仓库固定版本源码、数据流、USB 协议、LVGL 内存限制、模拟器命令和增量接入建议。

## 开发和交接

| 从这里开始 | 内容 |
| --- | --- |
| [CLAUDE.md](CLAUDE.md) | 云端 Claude 的任务入口、代码地图和验证命令 |
| [交接清单](docs/HANDOFF.md) | 已验证范围、限制和建议的下一批任务 |
| [部署手册](docs/DEPLOYMENT.md) | HTTPS、持久化、重置密码、备份恢复、升级和离线构建 |
| [Claude Code](docs/CLAUDE_CODE.md) | 本地 stdio 服务、个人令牌、Hook 和 11 个工具 |
| [会话路由](docs/SESSION_ROUTING.md) | 一人多角色、上下文隔离、取件回执、恢复和适用边界 |
| [架构及 API](docs/API.md) | 身份、状态机、并发、WebSocket、载荷边界 |
| [硬件实现](docs/AGENT_DESK.md) | 现有 Desk 实现与未来团队扩展的边界 |

使用 Python 3.12 和 [uv](https://docs.astral.sh/uv/) 在本地开发。前端使用原生 ES 模块、CSS 和 Canvas，无前端构建步骤。

```sh
uv sync --locked --extra client
uv run --locked --extra client python -m pytest -q
uv run --locked --extra client python -m uvicorn hub.app:app --host 127.0.0.1 --port 47831
```

另开终端，在相同目录与相同 `HUB_DATA` 下运行 `uv run --locked --extra client python -m hub.manage bootstrap`。开发端口是 `47831`。默认数据目录 `data/` 已忽略。只运行一个 Uvicorn worker。

```sh
# 使用独立随机项目和临时卷，实际演练 15 名成员、重启和备份恢复
python scripts/compose_smoke.py
```

版本 `0.2.0` 面向单团队、小规模自托管试用。升级前请先[备份旧卷](docs/DEPLOYMENT.md)。截图均来自独立测试环境，未内置示例成员或开放注册入口。
