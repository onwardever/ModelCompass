# ModelCompass 离线部署包说明（v0.5.0 · linux/amd64）

本压缩包可在**完全断开互联网**的 Linux 服务器（或 Windows Docker Desktop）上部署 ModelCompass，无需在线拉取镜像、安装 Python/Node 依赖或单独执行数据库迁移。

## 包含内容

| 路径 | 说明 |
| --- | --- |
| `images/modelcompass-0.5.0.tar.gz` | ModelCompass 应用镜像（已内置前端静态资源、Python 依赖与 Alembic 迁移脚本） |
| `images/mysql-8.0.tar.gz` | MySQL 8.0 数据库镜像（与应用版本解耦的官方镜像） |
| `docker-compose.yml` | 离线编排文件，引用本地镜像并设置 `pull_policy: never`，禁止联网拉取 |
| `.env.example` | 环境变量模板（端口、数据库密码、健康监控开关等） |
| `load-and-start.sh` | Linux 一键校验、导入镜像并启动脚本 |
| `load-and-start.ps1` | Windows PowerShell 导入镜像并启动脚本 |
| `SHA256SUMS.txt` | 镜像压缩包 SHA-256 校验值 |

## 一、离线目标机前置要求

1. **CPU 架构一致**：本包镜像架构为 `linux/amd64`。可在目标机执行 `uname -m` 确认与包架构匹配（amd64 对应 `x86_64`，arm64 对应 `aarch64`）。若为 ARM（`aarch64`），需在有网构建机上使用 buildx 按 `linux/arm64` 重新构建导出。
2. **已安装 Docker 与 Compose v2**：执行 `docker version` 和 `docker compose version` 确认可用；目标机**无需**安装 Python、Node.js、MySQL 或 uv。
3. **开放端口**：默认管理台与 API 使用宿主机 `8000` 端口（可通过 `.env` 的 `MODELCOMPASS_PORT` 修改）。数据库仅绑定 `127.0.0.1:3306`，外部网络无法直接访问数据库。

## 二、Linux 一键部署（推荐）

将整个目录拷贝到内网服务器（U 盘、移动硬盘、内网文件共享均可），然后执行：

```bash
cd modelcompass-offline-0.5.0-amd64
chmod +x load-and-start.sh
# 生产环境建议先编辑 .env 修改数据库密码
./load-and-start.sh
```

## 三、手动命令方式（了解过程 / 排错用）

```bash
# 1. 校验压缩包未损坏（可选但推荐）
sha256sum -c SHA256SUMS.txt

# 2. 导入镜像
gunzip -c images/modelcompass-0.5.0.tar.gz | docker load
gunzip -c images/mysql-8.0.tar.gz | docker load
docker images | grep -E 'modelcompass|mysql'

# 3. 配置环境变量
cp .env.example .env
vi .env   # 修改 MYSQL_PASSWORD、MYSQL_ROOT_PASSWORD 等

# 4. 启动（首次启动会自动执行 alembic upgrade head 建表）
docker compose -f docker-compose.yml --env-file .env up -d

# 5. 查看状态与日志
docker compose ps
docker compose logs -f app
```

## 四、访问与验证

将 `127.0.0.1` 替换为内网服务器 IP：

- 管理台：`http://<服务器IP>:8000/model-compass/model-profiles`
- Swagger 文档：`http://<服务器IP>:8000/model-compass/docs`
- 服务自身健康检查：`http://<服务器IP>:8000/model-compass/healthz`（期望返回 `{"status":"ok","database":"up"}`）
- Prometheus 指标：`http://<服务器IP>:8000/model-compass/metrics`

业务 API 前缀为 `http://<服务器IP>:8000/model-compass/api/v1/model-profiles`。

## 五、日常运维

```bash
# 查看状态与日志
docker compose ps
docker compose logs --tail=100 app

# 停止 / 启动 / 重启（数据保留在命名卷 db_data 中）
docker compose stop
docker compose start
docker compose restart app

# 停止并删除容器（不加 -v 不会删除数据库数据卷！）
docker compose down

# 备份数据库
docker exec modelcompass-db-1 mysqldump -umodelcompass -p'<MYSQL_PASSWORD>' modelcompass > backup.sql

# 升级到后续离线版本：导入新镜像包后，修改 .env 中 MODELCOMPASS_IMAGE 或直接替换
# docker-compose.yml 里的 image: modelcompass:0.5.0 为新版本标签，再执行：
docker compose -f docker-compose.yml --env-file .env up -d
```

## 六、内网部署注意事项

1. **修改默认密码**：`.env.example` 中的密码仅供快速验证，内网正式使用请修改 `MYSQL_PASSWORD` 和 `MYSQL_ROOT_PASSWORD`。注意：首次初始化后，修改 `.env` 里的 `MYSQL_PASSWORD` 不会自动更改 MySQL 已存在的账号密码（容器环境变量只在空数据卷首次初始化时生效）；如需改密码，应在 MySQL 内执行 `ALTER USER`，同时修改 `.env`。
2. **无认证与密钥存储**：当前版本无登录鉴权，API Key 明文存储并随 `runtime-config` 接口返回。请仅部署在可信内网，或置于带鉴权/访问控制的内网反向代理之后。
3. **模型健康监控的上游网络**：ModelCompass 的健康探针由容器直接请求配置的模型 `base_url`。若上游模型也在内网，确保内网路由可达即可；若 Profile 指向公网 API，离线内网无法连通属正常现象，不影响配置分发。
4. **Compose 版本过旧**：若目标机 `docker compose version` 报错不支持 `pull_policy`（Compose v2.24 之前版本），删掉 `docker-compose.yml` 中的两行 `pull_policy: never` 即可，本地已有镜像时默认不会联网拉取。
5. **独立数据库部署**：若内网已有统一 MySQL 8.0，可删除 `docker-compose.yml` 中的 `db` 服务与 `depends_on`，将 `MODELCOMPASS_DATABASE_URL` 改为指向现有 MySQL 的地址（需自行保证库已存在且字符集为 `utf8mb4`）。
