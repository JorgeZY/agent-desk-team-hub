# 部署、备份与恢复

一个团队运行一个 Hub 实例、一个 Uvicorn worker 和一份本机 SQLite 数据卷。主机需要 Docker 与支持 `up --wait` 的 Compose 插件。以下命令默认在仓库根目录执行，涉及变量和重定向的示例使用 POSIX shell，Windows 可用 WSL。

## 首次启动

```sh
docker compose version
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps
curl -fsS http://127.0.0.1:47830/healthz
docker compose exec hub python -m hub.manage bootstrap
```

健康接口应返回 `{"ok":true}`。最后一条命令显示一次性建镇码。打开[本机小镇](http://127.0.0.1:47830/)，用该码创建管理员，密码长度为 10 至 128 字符。建镇后码文件会删除，后续成员通过邀请加入。

本机试用时，点右上角头像进入「连接插件」，复制带地址的 `/hub:connect` 命令到 Claude Code 执行。**创建项目角色前先确定团队地址，推荐 HTTPS。** 地址参与会话绑定，更换协议、域名或端口会影响已有路由。

## 让同事访问

1. 准备受信任的团队域名和证书。把 [`.env.example`](../.env.example) 复制为 `.env`。同机反向代理可使用下面的配置，域名换成实际值。

   ```dotenv
   HUB_BIND=127.0.0.1
   HUB_PORT=47830
   HUB_ORIGIN=https://desk.example.com
   ```

2. 按 [Caddy 示例](../deploy/Caddyfile)配置站点，或使用现有反向代理。保留 `Host`、`Origin`、`Authorization` 和 `X-Desk`、`X-Desk-*` 请求头，允许 `/api/v1/events` 升级为 WebSocket。禁用 API 缓存，避免记录凭据、会话头、Cookie 与请求正文。
3. 执行 `docker compose up -d --wait`。从正式 HTTPS 地址访问 `/healthz` 并重新登录。在浏览器开发者工具的网络面板确认 `/api/v1/events` 返回 `101`。浏览器、插件的 Node.js 和 Bridge 都要信任证书链。
4. 管理员点「邀请」，为每位成员单独发送一条链接。链接只显示一次，7 天内有效，用后失效。遗失时撤销并重新生成。让两名成员先完成[配对](CLAUDE_CODE.md#每台电脑首次配对)和[协作演练](SCENARIOS.md)。

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `HUB_BIND` | `127.0.0.1` | Docker 在宿主机发布端口的地址 |
| `HUB_PORT` | `47830` | 宿主机端口，容器内为 `8080` |
| `HUB_ORIGIN` | 空 | 访问源，含协议、域名及非标准端口，不含子路径。留空按 HTTP Host 校验浏览器来源 |
| `HUB_ALLOW_MIXED_DELIVERY` | `1` | 允许普通和隔离模式互相委派。设为 `0` 时仅允许同模式 |
| `HUB_ISOLATED_MEMBERS` | `none` | 部署层强制隔离，兼容旧试用配置。可选 `*` 或逗号分隔的完整成员 ID。网页不能解除 |
| `HUB_DRAINING_MEMBERS` | 空 | 逗号分隔的完整成员 ID，暂停相关新投递以便处理旧信 |
| `HUB_DATA` | 镜像内 `/data`，源码运行时 `data/` | 容器内的数据目录。[Compose](../compose.yaml) 将命名卷 `hub-data` 挂载到 `/data` |

在可信局域网试用 HTTP 时，可将 `HUB_BIND` 设为宿主机的局域网 IP，`HUB_ORIGIN` 设为浏览器实际访问的完整地址（含 `http://` 和对外端口），重新运行 `docker compose up -d --wait`。限制端口仅供可信设备访问。插件和新版 Bridge 可直接配对，**登录密码、配对码、令牌和问答内容以明文传输**。请勿将 HTTP 端口暴露到公网。

通过同一反向代理的用户可能共享每分钟 30 次的登录类请求额度。

容器使用 UID/GID 10001 和只读根文件系统。改用宿主机目录时确保该用户能写入数据目录。不要同时用多个实例访问同一个数据库，也不要把主目录、个人 Bridge、USB 或 Docker Socket 挂入 Hub。

## 正式使用前的安全核对

1. **服务和插件。** 使用同一版本的 Hub 与插件，保留单实例、单 worker。通过正式 HTTPS 地址下载插件，核对包的 SHA-256 与可信构建记录一致。在目标 Claude Code 中运行 `/hooks`，确认已加载该插件的命令检查和工具限制。旧版本升级前先[备份和核对待办](MODES.md#从旧版本升级)。
2. **普通协作。** 使用两个测试账号和没有生产凭据的全新会话，保留默认本机阅读，不设置 `TEAM_HUB_ALLOW_MODEL_CONTEXT`。按[协作演练](SCENARIOS.md)核对收发。只接单时不应自动起草，未确认的草稿不应出现在对方会话。手动输入的文字仍可能留在本地转录中。
3. **敏感业务。** 强制涉及的成员使用隔离模式，并设置 `HUB_ALLOW_MIXED_DELIVERY=0`。需要全员隔离时可设 `HUB_ISOLATED_MEMBERS=*`。应用部署变更后，在「隔离策略」核对结果，确认普通端接不到受保护的测试信。禁止向外部模型发送材料时，在[独立终端](../isolation/README.md)手写，不配置起草模型。
4. **撤权和急停。** 在测试账号切换模式前保留一封未确认的信。切换后核对旧预览、网页交办和小屏详情失效，确认其他会话不能读取正文。在原终端试一次 `/hub:control stop`，中断后先查看网页进度，再决定是否继续。急停不清理历史，已经开始的网络请求可能仍会完成。
5. **备份恢复。** 在独立空卷试恢复，核对角色和信件仍在，旧连接、令牌及邀请都已失效。备份和日志按敏感资料保管。若任何一项结果不符，先暂停相关委派，按[安全边界](SECURITY_ARCHITECTURE.md)检查。

## 日常管理

| 操作 | 命令 |
| --- | --- |
| 查看状态和日志 | `docker compose ps`、`docker compose logs --tail 80 hub` |
| 重启服务 | `docker compose restart hub` |
| 重置成员密码 | `docker compose exec hub python -m hub.manage reset-password alice`，将 `alice` 换成登录名 |

重置密码会撤销该账号的登录和个人令牌。管理员可在网页停用普通成员，撤销连接并取消尚未发出、待确认或处理中的问题。已发布的历史记录保留。

`docker compose down` 默认保留卷。**正式项目不要加 `-v`，否则会删除数据卷。**

## 在线备份

使用管理命令调用 SQLite 备份接口并检查完整性。直接复制运行中的 `hub.sqlite3` 可能遗漏 WAL 中的写入。

```sh
snapshot=$(docker compose exec -T hub python -m hub.manage backup) &&
  backup_dir="$HOME/teamhub-backups" &&
  mkdir -p -m 700 "$backup_dir" &&
  backup_file="$backup_dir/$(basename "$snapshot")" &&
  docker compose cp "hub:$snapshot" "$backup_file" &&
  printf '%s\n' "$backup_file"
```

保留最后输出的宿主机路径。把备份转存到访问受限、加密的异机存储。数据库与备份含已发布的问题、答复、历史记录和旧客户端的私人草稿。插件的未确认草稿留在个人电脑。卷内 `/data/backups` 不会自动轮换，请定期检查容量。不要把备份或 `.env` 提交到仓库。

## 从可信备份恢复

用兼容镜像、**全新 Compose 项目和空卷**演练。确认 `desk-recovery` 未被使用、47832 端口可用。示例沿用上一步的 `backup_file`，若换了终端请先把它设为备份文件的绝对路径。

```sh
(
  set -eu
  test -s "$backup_file"
  export HUB_BIND=127.0.0.1 HUB_PORT=47832 HUB_ORIGIN=
  docker compose -p desk-recovery run --rm --no-deps -T hub python -m hub.manage restore < "$backup_file"
  docker compose -p desk-recovery up -d --no-build --wait
  curl -fsS http://127.0.0.1:47832/healthz
)
```

`restore` 拒绝非空目录。它检查版本、表、完整性和外键，保留账号、密码哈希、角色、会话绑定与问答，清除登录、凭据、待配对记录、邀请和在线租约。恢复后需重新登录、配对插件和小屏，并补发未使用的邀请。

在[恢复实例](http://127.0.0.1:47832/)核对管理员、人数、未完成问题与抽样答复。切换前恢复正式 `HUB_ORIGIN`，按代理配置重新创建恢复项目的容器。保留原卷供回退。

## 升级与回滚

**首次升级到 0.14.0** 前请办结试用中的委派、备份旧库并阅读[升级步骤](MODES.md#从旧版本升级)。旧插件不能继续配对或办理业务。v8 以前尚未完成的插件信件升级后需要双方在隔离模式处理。v5 及更早的隔离试用库须在首次启动前指定原 `HUB_ISOLATED_MEMBERS`。新库无需导入旧数据。查询建镇码不会替旧库完成升级。

普通与隔离模式共用 `hub.app:app` 和一个市场包。常规个人切换和管理员强制策略在网页上即时生效，无需修改环境变量或重启容器。

1. 记录当前提交和运行镜像，保留旧镜像标签，完成[在线备份](#在线备份)并在独立项目演练恢复。
2. 更新源码，在原 Compose 项目执行 `docker compose up -d --build --wait`。若已导入离线镜像，改用 `--no-build`。核对 `/healthz`、账号、名片和问答。
3. 刷新已打开的网页，按[插件更新步骤](CLAUDE_CODE.md#更新插件)升级并恢复原项目会话。正常升级保留配对。精细头像从 0.10.0 开始提供，[网页与小屏同步交办](CLAUDE_CODE.md#网页提醒与一键交办)从 0.11.1 开始提供。旧名插件的 0.11.3 合并了[委派保护](CLAUDE_CODE.md#委派权限和敏感信息)。本文的 `/hub:` 命令要求服务和新插件使用 0.14.0 或更新版本。网页交办无需 Bridge 和固件。重启会清除尚未接单的临时交办请求，问题本身保留，可在原会话恢复后重新点击。

[数据库初始化](../hub/db.py)支持版本 1 至 8，启动时把旧库迁移到版本 8，遇到未知版本会停止。即使数据库版本相同，旧 Hub 也可能无法解析新头像。

**回滚要用旧镜像和升级前的同版本备份。** 按[恢复步骤](#从可信备份恢复)在新卷中验证，再切回原地址。不要用旧镜像直接打开已升级的卷。备份后的新增记录不会出现在回滚库里，切换前应保留新卷并核对差异。

## 离线部署

同架构主机可直接搬运镜像。在联网主机构建后，把归档、`compose.yaml` 和 `.env.example` 传到目标主机。镜像含 Hub 和插件市场包，不含团队数据、Claude Code、Node.js 或个人 Bridge。

```sh
docker compose build hub
docker save agent-desk-team-hub:local | gzip > teamhub-image.tar.gz
```

在目标主机配置 `.env` 后导入，首次建镇时再执行 `bootstrap`。

```sh
docker load -i teamhub-image.tar.gz
docker compose up -d --no-build --wait
```

若需要离线重建，在同平台、Python 3.12 的联网机器上运行以下命令。

```sh
python -m pip download --require-hashes --only-binary=:all: -r requirements.txt -d deploy/wheels
```

把源码、`deploy/wheels` 和按 [Dockerfile](../Dockerfile) 核对过摘要的基础镜像带到目标主机，导入对应标签后构建。

```sh
docker compose build --build-arg PIP_NO_INDEX=1 --build-arg PYTHON_IMAGE=python:3.12-slim-bookworm hub
docker compose up -d --no-build --wait
```

## 部署自测

使用单独的测试主机，在仓库根目录运行。`compose_smoke.py` 默认会重建 `agent-desk-team-hub:local`，已有待测镜像时加 `--no-build`。升级演练需提前保留旧镜像，将 `previous` 替换成实际标签。

```sh
python scripts/compose_smoke.py --no-build
python scripts/upgrade_smoke.py --from-image agent-desk-team-hub:previous
```

脚本用随机项目名、回环端口和独立卷检查多人协作、重启、备份恢复及旧版本回退。只清理各自创建的项目和卷。真实证书、跨机网络与硬件需另行验收。
