# 部署、备份与恢复

## 单机 Docker

适合一个团队、一份本地 SQLite 数据卷和一个 Uvicorn worker。Docker 主机可以是一台常开的内网 Linux 机器。建议先把团队服务放在 VPN 或公司网络内。不要把本机 Desk Bridge、USB 串口、Docker Socket 或用户主目录挂进容器。

可用 Git 拉取源码，或把同一版本的源码包放到部署主机。Linux amd64 主机也可以用离线部署包，按照内附 `README.txt` 导入镜像并使用 `--no-build` 启动。需要 Docker Engine 与支持 `up --wait` 的 Compose 插件。可参考 [Docker 官方 Ubuntu 安装说明](https://docs.docker.com/engine/install/ubuntu/)。

```sh
docker compose version
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps
curl -fsS http://127.0.0.1:47830/healthz
docker compose exec hub python -m hub.manage bootstrap
```

健康接口应返回 `{"ok":true}`。建镇码仅从最后一条命令读取，应用不会把它写入启动日志。打开 [首次设置](http://127.0.0.1:47830/) 领取管理员。建镇后码文件会被删除。没有默认密码或公开自助注册。密码长度 10 至 128 字符，建议使用密码管理器生成独立密码。

| 配置 | 默认值 | 用途 |
| --- | --- | --- |
| `HUB_BIND` | `127.0.0.1` | Docker 发布端口的宿主机地址。反向代理和 Hub 同机时保留默认值。 |
| `HUB_PORT` | `47830` | 宿主机端口。容器固定监听 8080。 |
| `HUB_ORIGIN` | 空 | 本机 HTTP 通过 Host 比对同源。正式环境设为浏览器访问的 HTTPS 源，含非标准端口，不含子路径。 |
| `HUB_DATA` | 容器 `/data`，源码运行 `data/` | SQLite、未领取的首次建镇码与本地临时备份目录。Compose 已挂载同名服务的数据卷。 |

Dockerfile 以 UID/GID 10001 运行，根文件系统只读，临时目录单独挂载。Compose 放弃 Linux capabilities，设置进程、内存和日志大小限制。新的命名卷会复制镜像中 `/data` 的目录属主。若自行改成宿主机目录，需让 UID 10001 能写入该目录，不能把整台主机的根目录映射进去。

## 让同事访问

1. 在可信网络准备团队域名与受信任的 HTTPS 证书。反向代理部署在同一宿主机时，后端继续监听 `127.0.0.1:47830`。VPN、DNS 与证书由团队自己的基础设施提供。
2. 复制 `.env.example` 为 `.env`，写入实际域名。例如下面的配置。

```dotenv
HUB_BIND=127.0.0.1
HUB_PORT=47830
HUB_ORIGIN=https://desk.example.com
```

3. 替换 [deploy/Caddyfile](../deploy/Caddyfile) 中的域名，把对应站点加入主机上的 Caddy，保证 `/api/v1/events` 可以 WebSocket 升级。也可用现有代理保留 Host、Origin 与 Upgrade。不要缓存 `/api/`，不要记录 Authorization、Cookie 或请求正文。使用公司内网证书时，确保浏览器、运行插件的 Node.js 和运行 Bridge 的 Python 运行时都信任签发链。
4. 运行 `docker compose up -d --wait` 重新加载环境。用正式 HTTPS 域名登录，页脚应显示「实时连接」。若访问入口从 HTTP 切换到 HTTPS，需要重新登录。配置固定源后，从其他来源执行网页写请求会被拒绝。
5. 管理员点击「邀请」，填写实际成员数并为每人私发一条独立链接。链接中的邀请码在 URL 片段内，页面读取后会从地址栏移除。有效期 7 天，用一次即失效。链接只显示一次，遗失时撤销并重建。
6. 先用两位成员完成[协作演练](SCENARIOS.md)，再发给其余成员。每位用户在自己的电脑上按 [Claude Code 接入](CLAUDE_CODE.md) 配置。成员需要有市场仓库的读取权限，或使用可信的本地市场副本。小屏与 Bridge 使用单独的只读授权。

服务端不信任任意转发头，内置登录限流按来源地址计算。共享反向代理时多个成员可能共用每分钟 30 次的额度。频繁触发时先检查代理层限流与重复登录。局域网 IP 上的裸 HTTP 不适合正式邀请与个人令牌传输。

## 日常操作

```sh
docker compose ps
docker compose logs --tail 80 hub
docker compose restart hub
docker compose exec hub python -m hub.manage reset-password alice
```

重置密码命令交互式读取新密码，并撤销该账号现有登录和个人令牌。管理页面可停用普通成员，停用会撤销会话和所有令牌，并取消进行中请求。保留已发出的记录。当前只支持一名管理员，未实现邮箱找回、多因素登录、停用账号自动恢复或管理员移交。

`docker compose down` 默认保留卷。**不要对正式项目使用 `down -v`**，它会移除项目卷。不要把仓库放入两台机器共享的网络文件系统上同时运行同一个 SQLite 数据库。

### 在线备份

在运行中调用 SQLite backup API，会先生成带完整性检查的快照。把它复制到宿主机，再放到访问受限、加密的异机存储中。服务器与备份中保存着已发布的请求、答复、历史记录和旧版私人草稿。插件端未确认的草稿留在本人电脑。直接复制一个处于 WAL 模式的主数据库文件可能漏掉最近写入。

```sh
docker compose exec -T hub python -m hub.manage backup
# 把输出的完整文件名替换到下一条命令
docker compose cp hub:/data/backups/team-YYYYMMDD-HHMMSS-ffffff.sqlite3 ./team-backup.sqlite3
```

可在 Linux 主机上直接捕获文件名。每次备份保留单独的时间戳。

```sh
snapshot=$(docker compose exec -T hub python -m hub.manage backup)
docker compose cp "hub:$snapshot" "./$(basename "$snapshot")"
```

备份不会自动轮换，定期核对卷容量、备份保管与清理周期。不要提交数据库、`.env` 或备份到 Git。

### 从可信备份恢复

使用与备份兼容的镜像，在**全新项目和空卷**中演练。不要覆盖运行中的数据库。下例使用 POSIX shell，Windows 可从 WSL 运行。先确认 47832 未占用，`desk-recovery` 是新项目名。

```sh
export HUB_BIND=127.0.0.1 HUB_PORT=47832 HUB_ORIGIN=
docker compose -p desk-recovery run --rm --no-deps -T hub python -m hub.manage restore < ./team-backup.sqlite3
docker compose -p desk-recovery up -d --no-build --wait
curl -fsS http://127.0.0.1:47832/healthz
```

`restore` 要求空目录，检查数据库版本、完整性、外键和所需表，然后清除旧会话、个人令牌与邀请码。成员和密码哈希仍保留。恢复后所有人需要重新登录和配对插件及小屏。核对原管理员、团队人数、未完成请求与抽样答复，再决定是否切换反向代理。如要正式切换，请为恢复项目配置正确的 `HUB_ORIGIN` 并重新创建容器，原卷留作回退。脚本中的临时环境变量只用于本次恢复终端。

### 升级

0.10.0 的精细形象使用现有数据库版本 5。先升级 Hub 并刷新网页，随后更新 desk 插件。原账号、预设和旧头像不需要迁移。旧版 Hub 无法识别新造型，写入新版头像后如需回退，请使用升级前备份。现有 Bridge 和固件仍接收原尺寸的小屏图。

1. 确认当前提交和镜像 ID，先导出完整备份，保留旧镜像或可回退的版本标签。
2. 在新工作目录审阅变更与数据库迁移说明。运行测试并演练恢复，再更新正式工作目录和镜像。
3. 执行 `docker compose up -d --build --wait`，核对健康状态、原账号、历史记录和两端协作。0.9 继续使用 0.6 和 0.7 的数据库版本 5，保留原会话绑定、配对和问题。升级网页后刷新已打开的浏览器标签页。旧插件可继续收发，0.9 的完整提醒功能还需更新用户范围插件并恢复原项目会话。设备无需为此刷写。需要触屏处理时依次更新 Hub、插件、Bridge 和固件，并在目标会话单独授权。0.4 和 0.5 使用版本 4。0.6 在已有库新增 `letter_portraits`，不回填历史形象，不需要重新配对或重存头像。0.1 到 0.3 的数据库版本 1、2、3 在首次启动时以同一事务补全路由、`pairing`、`connections`、`plugin_agents`、`plugin_mail`、`screen_topics` 及相应索引和撤销触发器。旧小屏凭据默认继续只读摘要，需本人明确授权标题。未知版本停止启动。
4. 成员从市场安装并配对插件，参考[旧版角色迁移](CLAUDE_CODE.md)。在保持原电脑、路径、密钥、根地址和会话的情况下，由本人逐个确认升级旧角色。旧信件仍由旧流程完成。代理须保留 `X-Desk-Session`、`X-Desk`、`X-Desk-Feed`、`X-Desk-Details`、`X-Desk-Portraits`、`Authorization` 且不记录这些头。若新版设备有摘要却一直没有问题，先确认设备已获标题权限，再检查反向代理是否转发 `X-Desk-Feed: 2`。有标题但缺介绍时，核对 `X-Desk-Details: 1`、Bridge 与设备的 `TEAM_DESC=1` 能力。
5. 跨电脑使用时，先确定团队 HTTPS 根地址再创建正式角色。变更根地址会改变会话路由。局域网裸 HTTP 仅用于受控网页预览，远端插件与小屏不会连接此类地址。

**回滚**。不要用旧镜像直接打开升级过的卷。保留新卷，在新 Compose 项目中使用旧镜像和升级前同版本备份，验证后再切回入口。切换会遗漏备份以后的新增数据。0.9 的恢复工具接受 1 到 5 版可信备份。恢复清除登录、授权、小屏连接、待配对记录、邀请与在线租约，保留名片、绑定和信件。重新配对后，使用相同的地址和原电脑环境访问原会话。

若同时保留旧镜像和 0.10 的 `agent-desk-team-hub:local`，可以用随机命名的隔离项目演练。将示例标签替换为实际旧标签。

```sh
python scripts/upgrade_smoke.py --from-image agent-desk-team-hub:pre-town-03
python scripts/upgrade_smoke.py --from-image agent-desk-team-hub:pre-plugin-02
```

## 离线或受限网络

镜像的生产依赖来自附带哈希的 `requirements.txt`。支持两种交付方式。

**直接搬运镜像**。在同架构的已联网机器上构建，复制镜像归档、`compose.yaml` 和 `.env.example` 到服务器。镜像不包含命名卷中的数据。下面示例的 `.tar.gz` 也适用于已提供的 Linux amd64 离线包。

```sh
docker compose build hub
docker save agent-desk-team-hub:local | gzip > agent-desk-team-hub-linux-amd64.tar.gz
# 在目标服务器运行
docker load -i agent-desk-team-hub-linux-amd64.tar.gz
docker compose up -d --no-build --wait
```

**离线重建**。在可联网、同平台、Python 3.12 的机器上下载 wheel。将 wheel 及已核对摘要的 Python 基础镜像一起转移。镜像摘要见 [Dockerfile](../Dockerfile)，其中 `PYTHON_IMAGE` 是多架构索引。离线使用标签覆盖时要自行确认标签指向同一基础镜像。

```sh
python -m pip download --require-hashes --only-binary=:all: -r requirements.txt -d deploy/wheels
docker compose build --build-arg PIP_NO_INDEX=1 --build-arg PYTHON_IMAGE=python:3.12-slim-bookworm hub
docker compose up -d --no-build --wait
```

如果离线 Docker 主机未配置默认 bridge，在临时 Compose 覆盖文件的 `services.hub.build` 下加 `network: none` 即可构建。运行中的服务仍需要自己的网络。Docker 服务端离线包不包含每台电脑的 Claude Code、Node.js、插件或 Bridge。

## 部署自测

```sh
python scripts/compose_smoke.py
# 使用已构建的 agent-desk-team-hub:local 镜像
python scripts/compose_smoke.py --no-build
```

测试创建随机命名的 Compose 项目和两个独立卷，绑定回环临时端口，注册 15 个成员、15 对插件与小屏授权和 30 个项目角色，以合成的会话标识验证隔离、14 组并发问题与答复、取件回执、收发列表和职责快照、旧设备回退、重启、备份和新卷恢复。最后只清理脚本创建的项目与卷。构建模式会更新本机的 `:local` 镜像标签，正式主机上建议用 `--no-build`。它不会验证真实内网证书、远程网络、硬件或模型。
