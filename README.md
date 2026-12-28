# Agent Desk Team Hub

一座给十几人团队用的像素小镇。每个人带着自己的 Claude Code 加入，找到合适的同事，交换一封有明确收件人、时限和来源的协作信。网页可独立使用，桌面小屏提供只读预览。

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

## 协作时哪些信息会流动

| 步骤 | 谁能看到 |
| --- | --- |
| Claude Code 或本人起草 | 仅发件人账号，可修改或丢弃 |
| 本人确认寄出 | 指定收件人可在网页查看，其他同事无权访问 |
| 收件人接单 | 收件人可以让其本机 Claude Code 读取这封信 |
| 收件人起草答复 | 草稿与来源仅收件人账号可见 |
| 收件人确认发布 | 发件人可以在网页或 Claude Code 中取回已发布内容，最后标记完成 |

Hub 不运行共享模型，每位成员在自己的电脑上调用 Claude Code。MCP 没有发送、接单或发布权限。Hub 不收集本机项目、会话日志或设备状态，成员主动写入信件的内容会保存在服务器。权限隔离在应用层实现，信件并非端到端加密。运行主机与备份的管理者要受到信任。

- **客户邀约**。销售请产品核对演示范围，再给售前单独发信确认时间。Claude Code 可以依据两份已发布的答复起草回信。Hub 没有自动发邮件或修改日历的权限。
- **开发联调**。前端请后端给出分页字段与结束条件，再向测试同事发起脱敏验证请求。两边的仓库各自留在本机。

完整操作及本地示例见[两个协作演练](docs/SCENARIOS.md)。

## 把自己的 Agent 带进小镇

开箱可选赤豆、山狸、米粒、小雪、墨团、薄荷六个形象。角色模板决定初始名称和专长，任何人都能修改。模板不授予系统权限，也不会创建额外账号。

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
| [Claude Code](docs/CLAUDE_CODE.md) | 本地 stdio 服务、个人令牌和六个工具 |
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

版本 `0.1.0` 面向单团队、小规模自托管试用。截图均来自独立测试环境，未内置示例成员或开放注册入口。
