# S2Deploy

历史 Work 前端和 G2 服务的飞书自动部署。独立 Go 服务接收 Gitea 和 GitLab 推送、发送飞书卡片、处理按钮长连接、触发 GitHub Actions，并把进度和最终结果写回飞书。状态保存在本地 bbolt 数据库。S2Work 前端和 81 的五个 G2 后端入口分别从 Gitea 拉取 master 和 prod-merge，其他项目沿用各自的源码配置。

## 历史部署目标

| 飞书目标 | GitHub 手动入口 | 默认源码分支 |
| --- | --- | --- |
| Work 前端 81、演示、90 | `build.yml`、`build-demo.yml`、`build-work.yml` | `master` |
| G2 CHIS、WORK、TRNG、PLAT、CALL、JZXT、QWXT | `build-chis.yml`、`build-g2work.yml`、`build-g2trng.yml`、`build-g2plat.yml`、`build-g2call.yml`、`build-g2jzxt.yml`、`build-g2qwxt.yml` | `prod-merge` |

上述入口调用 `deploy-work-frontend.yml` 或 `deploy-g2.yml`。手动运行时将 `deployment_id` 留空。飞书点击会填入此字段，GitHub 的运行标题为 `deploy-<deployment_id>`。同一目标的 Actions 串行运行。演示和 90 的发布路径与步骤保持不变。

81 的 Work 前端和五个后端入口均发布到 `beta`。Nginx 对 `g2core.fmcs.cn` 的业务页面和 G1/G2 接口按 `$remote_addr` 精确分流，`183.36.246.119` 使用 `beta/Page` 和原网关端口 9881，其他来源使用 `last/Page` 和预留端口 8881。`last/Page` 不存在时，对应请求返回 503。独立的 `/G2Demo` 代理保持原样。

### S2Work 前端

三个入口共用 GitHub Actions Secrets `S2WORK_GIT_URL`（无凭据的克隆地址）和 `S2WORK_GIT_TOKEN`（建议只授予源码读取权限），用于读取 Gitea 的 `llx/S2Work`。令牌通过临时 `GIT_ASKPASS` 提供，不写入克隆地址。Actions 摘要记录实际构建的提交。源码拉取与飞书推送回调是独立配置。

在 `llx/S2Work` 的 Webhook 设置中选择 Gitea、POST、JSON 和 Push events，回调到部署服务的 `/api/skytek/GiteaWebhook`，密钥与容器的 `GITEA_WEBHOOK_SECRET` 相同。服务校验请求体的 HMAC-SHA256 签名，仅接受该仓库的分支推送，忽略标签和删除分支事件。沿用 Work 前端群和模板，只有 master 上的卡片可以发起部署。

只有 `build.yml` 启用 `server81`。81 站点根目录为 `/storage/sync/ng/site/G2CORE_FMCS_CN_0443/beta/Page`。打包和发布脚本使用 Python 3。

- `Run/Work/` 整体发布到 `Page/Work/`，包含入口、脚本、样式、图片和根目录字体。发布前后检查入口引用的 JS、CSS 文件。
- `Page/Cdn/` 只补缺失的公共依赖和 `Cdn/天锐81/` 下的模块配置。保留原有 `config.js`，缺失时停止发布。其他站点的配置、`common.js` 和检测到密码等字段的模块配置不进入部署包。
- `Page/Run/Img/` 只补真实图片。源码缺少 `G1.png` 时使用演示站同名文件并核对 SHA-256。找不到可信副本且 81 也缺少该文件时停止发布。缺少的模块配置和 `G1000.png` 至 `G1099.png` 会在日志中告警，不生成占位文件。
- 旧版 Work 保存在站点外的 `beta/work81-*/previous`，同级 `added.txt` 记录本次补入的公共文件。发布校验失败时自动恢复旧版并移除本次新增文件。

### 81 后端部署

WORK、CHIS、CALL、PLAT、JZXT 五个现有入口启用 `server81`。飞书和手动运行沿用相同的工作流文件，默认从 Gitea 的 `vic/G2Work` 拉取 `prod-merge` 分支。每个入口固定构建 `linux/amd64`，目标程序、路径、Supervisor 实例由入口确定。手动运行仍可选择源码、分支、构建路径和 CGO 设置。

默认源码地址使用 Actions Secret `G2WORK_GIT_URL`，填写不含凭据的克隆地址。通过 `G2WORK_GIT_TOKEN` 和临时 `GIT_ASKPASS` 提供 llx 账号的令牌。建议使用只读令牌。手动指定其他仓库地址时不会传入该令牌。TRNG、QWXT 的默认仓库仍由 `G2CHIS_REPO` 指定。

在 `vic/G2Work` 注册 Gitea Push Webhook，使用 POST、JSON、分支过滤器 `*` 和路径 `/api/skytek/GiteaWebhookG2`。签名使用部署服务已有的 `GITEA_WEBHOOK_SECRET`。仅该仓库的分支推送会进入 G2 后端飞书群，标签和删除分支事件会被忽略。只有 `prod-merge` 的卡片开放部署按钮。旧 GitLab 回调仍然可用，两个平台同时推送同一提交可能各产生一张卡片。

| 服务 | 81 容器内 Supervisor 实例 | RPC 端口 |
| --- | --- | --- |
| G2Work | `G2Work:G2Work_0` | 9883 |
| G2Chis | `G2Chis:G2Chis_0` | 9890 |
| G2Call | `G2Call:G2Call_0` | 9885 |
| G2Plat | `G2Plat:G2Plat_0` | 9892 |
| G2Jzxt | `G2Jzxt:G2Jzxt_0` | 9893 |

Runner 需要已验证的 81 SSH 主机密钥，使用 `MAIN_SERVER_HOST`、`MAIN_SERVER_PORT`、`SSH_PASSWORD`。脚本将程序通过 SSH 传给 81，核对容器挂载、目标配置、SHA-256 和 ELF 架构后，在 `/storage/sync/ng/site/G2CORE_FMCS_CN_0443/beta` 原子替换单个程序。容器内对应 `/sync/site/G2CORE_FMCS_CN_0443/beta`。发布前先探测主服务的 9882 端口。脚本只重启目标实例，间隔 3 秒两次核对 PID、运行文件、监听端口和 gRPC 服务注册状态。容器内的 curl 通过 HTTP/2 请求未实现的 `/pb.G2Grpc/DeploymentProbe`，仅接受明确指出该服务已注册但方法不存在的响应，不调用业务方法。空闲期间无需保留主服务到子服务的 TCP 连接。若验证失败，会恢复旧程序并再次启动。临时目录随发布结束清理。`Conf`、`Docs`、`Page` 和授权文件原样保留。

81 的 `/home/dk/G2.yaml` 把 `/home/dk/supervisor` 只读挂载到 `nginx` 的 `/etc/supervisor/conf.d`，把 `/var/log/g2-supervisor` 挂载到 `/etc/supervisor/logs.d`。重建前应保留 `PH=G2CORE_FMCS_CN` 和对 `beta/Conf` 的启动检查，防止镜像执行首次安装。可用 `docker exec nginx supervisorctl status` 检查全部七个进程。

G2 主服务、G2Plan 不在这五个入口的发布范围内。TRNG、QWXT 继续沿用原有的宿主机发布逻辑。

## 配置和启动

部署服务镜像为 `ghcr.io/g2-tr/s2deploy`，仅发布 `linux/arm64`，适用于 M 系列 Mac 上的 Docker。推送 `v*` 版本标签会发布版本号、`latest` 和 `sha-<完整提交号>` 三个镜像标签。也可以在 GitHub Actions 的 **Publish deploy service image** 工作流选择 `main` 手动发布 `latest` 和对应提交的镜像。

在服务器上选一个固定目录保存 Compose 文件和凭据。以下命令用于首次安装，假设 Docker 与 Nginx 在同一台宿主机。

```sh
mkdir -p ~/s2deploy && cd ~/s2deploy
curl -fsSLo compose.yaml https://raw.githubusercontent.com/G2-TR/S2Deploy/main/service/compose.yaml
curl -fsSLo .env.example https://raw.githubusercontent.com/G2-TR/S2Deploy/main/service/.env.example
umask 077
cp -n .env.example .env
```

编辑 `.env` 填入以下值。两个群都需要允许原飞书应用发送消息，并保有原卡片模板和更新卡片的权限。

| 配置 | 用途 |
| --- | --- |
| `GITHUB_REPOSITORY` | 工作流仓库，默认 `G2-TR/S2Deploy` |
| `GITHUB_TOKEN` | 对该仓库有 Actions 读写权限的令牌，用于 dispatch、查询运行及作业 |
| `GITHUB_WEBHOOK_SECRET` | 与 GitHub 仓库 Webhook 配置相同的签名密钥，订阅 Workflow runs，使用 JSON |
| `GITLAB_WEBHOOK_TOKEN` | 原有 GitLab 回调共享的 Secret token |
| `GITEA_WEBHOOK_SECRET` | S2Work 和 G2Work 两个 Gitea 入口共用的推送签名密钥。未设置时 Gitea 接口返回 503，其他入口不受影响 |
| `FEISHU_APP_ID`、`FEISHU_APP_SECRET` | 原飞书应用的身份凭据。切换时轮换原本写入博客代码的密钥 |
| `FEISHU_WORK_CHAT_ID`、`FEISHU_G2_CHAT_ID` | 前端部署群（S2Work、G2un.work、G2vw.work）和 G2 后端部署群的 chat ID，按钮处理会校验来源群和分支 |
| `FEISHU_VERIFICATION_TOKEN` | 使用原 `LarkWebhook` HTTP 验证地址时填写。部署按钮使用飞书长连接 |

```sh
docker compose pull
# 完成下一节的旧服务交接后启动
docker compose up -d
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8096/healthz
docker compose logs --tail=80 deploy-service
```

若 GHCR 提示没有读取权限，先运行 `docker login ghcr.io -u 你的GitHub用户名`，在密码提示处输入有权读取该包的 classic PAT（`read:packages`）。

日常更新时，在同一目录执行 `docker compose pull && docker compose up -d`。要固定版本或回到先前发布的镜像，在 `.env` 设置 `DEPLOY_IMAGE_TAG` 为对应版本标签或 `sha-<完整提交号>`，再执行同一条命令。

返回 200 表示 HTTP 已监听。一个实例独占一个状态库，容器重建时复用 Compose 命名卷 `deploy-data`。备份时先停止服务，再复制完整数据库。直接运行二进制也可以，在 `service/` 执行 `go build -o deploy-service .`，导出同一组环境变量后执行 `./deploy-service`。原生运行默认监听 `127.0.0.1:8096`，默认数据库为工作目录下的 `data/deploy.db`，可通过 `LISTEN_ADDR` 和 `DEPLOY_DB` 覆盖。

## 从 blog-go 切换

1. 先发布本仓库的工作流入口和共用工作流到 GitHub 默认分支 `main`。旧服务仍可以使用空 inputs 调用它们。
2. 配好新服务的环境、GitLab token 和 GitHub 签名密钥。先拉取服务镜像。选在历史部署和卡片收尾均已结束时交接，旧服务的 Redis 中间状态不会迁入新数据库。
3. 部署已移除 Skytek 路由和飞书长连接的 blog-go 构建，随后启动新服务。确保同一飞书应用只有新服务消费按钮事件。博客的构建 ID 和 SSE 接口继续走博客。
4. 在现有 webhook 域名的 Nginx server 中加入下列 location。保留 `proxy_pass` 的写法以转发完整 URI。检查 `nginx -t` 成功后重载。如果 Nginx 在容器中，请将上游改为其网络可达的服务地址。

   ```nginx
   location ^~ /api/skytek/ {
       proxy_pass http://127.0.0.1:8096;
   }
   ```

5. GitLab 推送沿用 `POST /api/skytek/GitlabWebhook` 和 `POST /api/skytek/GitlabWebhookG2`；GitHub 沿用 `POST /api/skytek/WorkflowWebhook`。先检查一次 webhook delivery，再从 81 群卡片点一次部署，核对 Actions 运行标题、进度卡链接和结果卡。每个部署目标的推送、进度和结果都只发到该目标所属的群。手动运行也会在收到完成事件后发送结果卡。

如需回切，先等待新服务中的部署和卡片收尾完成，停止新服务，再将上游切回旧博客版本并恢复其飞书连接。若已轮换飞书凭据，回切版本必须使用有效凭据。

## 状态恢复

点击事件、目标占用、GitHub run ID、卡片 ID 和发送进度均持久化。收到完成 webhook 或轮询到完成后，服务先保存结果并释放目标占用，再更新原进度卡和发送结果卡。飞书失败后会在后续轮询中重试，服务重启会继续处理。

派发时若建立连接前就发生 DNS 解析错误，服务会立即释放目标并通知飞书，可再次点击部署。若响应丢失或服务在派发时重启，服务只查询该工作流中的精确运行标题 `deploy-<ID>`，不自动重发。首次完整查询未找到任务后，至少间隔 2 分钟再次完整查询仍未找到，且期间没有收到对应的运行 ID，才会自动关闭并释放目标。首次未找到的时间写入数据库，重启后继续核对。

查询失败、列表不完整或已有 GitHub 运行 ID 时，服务会继续等待。若长期无法查询，可以人工核实后解除：

```sh
docker compose stop deploy-service
docker compose run --rm --no-deps deploy-service pending
# 在 GitHub Actions 中核对对应目标，确认没有 deploy-<ID> 运行后执行
docker compose run --rm --no-deps deploy-service close-unconfirmed DEPLOYMENT_ID
docker compose up -d
```

该命令只接受等待 dispatch 确认、尚无 run ID 和最终结果的请求。恢复服务后会向飞书发送关闭结果。使用原生二进制时，停止服务后以同一 `DEPLOY_DB` 运行相同的子命令。

## 本地验证

进入 `service/` 执行 `go test -race ./...`。测试使用临时状态库、模拟 GitHub HTTP 端点和飞书卡片，覆盖并发点击、响应丢失、签名回调、卡片更新失败后重启恢复以及手动运行的结果通知和前后端群隔离。

### G2un.work H5

- 发布飞书模板「G2un.work 推送」并授权给部署机器人。在 GitLab 的 G2un.work 项目添加 Push events webhook，地址为部署服务的 `/api/skytek/GitlabWebhookVue3`，Secret token 使用现有 `GITLAB_WEBHOOK_TOKEN`。
- 在工作流仓库添加只读克隆地址 Secret `G2UN_REPO`，以及站点变量 `G2UN_SITE_URL`（格式为 `https://站点域名/G2un/`）。SSH 使用 81 环境已有的 `MAIN_SERVER_HOST`、`MAIN_SERVER_PORT`、`SSH_PASSWORD`。
- 推送、进度和结果卡都发往 S2Work 使用的前端群。只有 master 的卡片可部署，点击后拉取 GitLab master 最新代码，实际构建的 SHA 记录在 Actions 摘要。工作流更新 `/storage/sites/G2/Page/G2un/` 并保留现有的 `static/config.js`。入口、业务深链、入口 JS 和配置文件通过 HTTP 内容核验后才报告成功。核验失败会恢复上一版。每次更新的上一版位于 Actions 日志中的 `previous` 路径。

### G2vw.work 多页面前端

- 飞书使用「G2vw.work 推送」模板，推送、进度和结果均发往前端部署群。GitLab 项目 `vic/G2vw.work` 使用同一条 `/api/skytek/GitlabWebhookVue3` webhook 和 `GITLAB_WEBHOOK_TOKEN`，选择 Push events。只有 master 的卡片可点击部署。
- 工作流仓库需要 Secret `G2VW_REPO`（可读取该 GitLab 项目的克隆地址）和 Variable `G2VW_SITE_URL`（HTTPS 站点根地址）。SSH 复用 81 环境的配置。
- 点击部署后，自托管 Mac runner 拉取当时的 master，用项目的 `pnpm run build` 构建 `vite.build.json` 中的 Test 模块。前端 master 需要包含支持 `G2VW_RELEASE` 的 Vite 配置。每次 Actions 运行的 JS/CSS 独立存放在 `Page/script/g2vw/<运行号>-<尝试号>/` 和 `Page/assets/g2vw/<运行号>-<尝试号>/`，旧页面仍可加载原有资源。
- 发布根目录为 `/storage/sites/G2/Page/`。脚本核验资源和站点已有的 `static/config.js`，只替换本次构建的 `module/<模块>/index.html`。脚本比对各入口及已知的 P002 深链响应。失败时恢复本次已切换的入口，上一版入口备份在 `/storage/sites/G2/g2vw-releases/build.*/previous/`。
