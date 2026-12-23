# 内网离线部署指南

ModelCompass 生产运行时只依赖两个容器镜像：

1. `modelcompass:<version>`（多阶段构建产物，内部已包含 Python 运行时、依赖包、FastAPI 应用、Alembic 迁移和编译好的 React 静态资源）。
2. `mysql:8.0`（官方数据库镜像）。

离线部署的核心思路是：**在有网机器上构建并导出这两个镜像为 tar 包，连同纯 `image` 引用的 Compose 文件一起拷贝到内网，执行 `docker load` 后启动**。内网机器不需要访问 Docker Hub、PyPI、npm 或任何外网地址，也不需要安装 Python、Node.js 或 uv。

## 1. 在有网机器构建并导出镜像

项目提供了 [compose.offline.yaml](../compose.offline.yaml)，使用本地已加载镜像并声明 `pull_policy: never`，避免 Compose 在离线环境下尝试拉取远端镜像。

手动构建与导出（以 `0.5.0` 为例）：

```bash
# 1. 构建生产运行镜像（默认架构与本机 Docker 一致，例如 linux/amd64）
docker build --target runtime -t modelcompass:0.5.0 .

# 2. 确认本机已有 mysql:8.0 镜像（无则在线拉取一次）
docker pull mysql:8.0

# 3. 导出并压缩为 tar.gz
mkdir -p release/images
docker save modelcompass:0.5.0 | gzip -1 > release/images/modelcompass-0.5.0.tar.gz
docker save mysql:8.0 | gzip -1 > release/images/mysql-8.0.tar.gz
```

### 跨架构构建（如内网服务器是 ARM64）

项目提供打包脚本 [scripts/export-offline.sh](../scripts/export-offline.sh)，在有网机器上一条命令即可构建并导出指定架构的离线包：

```bash
# 生成 linux/amd64 离线包 -> release/modelcompass-offline-<版本>-amd64.tar.gz
bash scripts/export-offline.sh --arch amd64

# 交叉构建 linux/arm64 离线包 -> release/modelcompass-offline-<版本>-arm64.tar.gz
bash scripts/export-offline.sh --arch arm64
```

若手动构建 ARM64 材料，注意：官方 `mysql:8.0` 包含 `linux/arm64/v8`，但部分 Docker 存储驱动下 `docker pull --platform linux/arm64` 仍会解析到宿主 amd64 镜像；稳妥做法是用 `docker buildx imagetools inspect --raw mysql:8.0` 查出 `architecture == "arm64"` 的 manifest digest，按精确 digest 拉取（可用 `public.ecr.aws/docker/library/mysql@<digest>` 备用源）。本仓库已为 ARM64 镜像显式打上 `modelcompass:<version>-arm64` 与 `mysql:8.0-arm64` 标签，避免与构建机本地 x86 镜像混淆，对应的 Compose 文件会自动引用这两个标签。

## 2. 已打包好的离线部署包

仓库构建产物目录 `release/` 下同时提供 **x86_64（amd64）** 与 **ARM64（arm64）** 两种离线包（解压目录和单文件 `.tar.gz` 各一份）：

```text
release/
├── modelcompass-offline-0.5.0-amd64/        # 用于 x86_64 服务器
├── modelcompass-offline-0.5.0-amd64.tar.gz
├── modelcompass-offline-0.5.0-arm64/        # 用于 aarch64 / ARM64 服务器（如鲲鹏、飞腾、Apple Silicon、ARM 云主机）
└── modelcompass-offline-0.5.0-arm64.tar.gz
```

为便于区分与避免跨架构导出混入其他平台层，离线包内 MySQL 镜像标签统一使用 `mysql:8.0-amd64`（x86 包）或 `mysql:8.0-arm64`（ARM 包），对应的 `docker-compose.yml` 已自动引用一致标签，直接导入使用即可。

以 ARM64 包为例，解压后的目录结构：

```text
modelcompass-offline-0.5.0-arm64/
├── docker-compose.yml           # 离线 compose，引用 modelcompass:0.5.0-arm64 与 mysql:8.0-arm64
├── .env.example                 # 配置模板
├── load-and-start.sh            # Linux 一键校验、导入并启动
├── load-and-start.ps1           # Windows PowerShell 导入并启动
├── README-离线部署.md            # 包内详细操作手册
├── SHA256SUMS.txt               # 镜像包完整性校验
└── images/
    ├── modelcompass-0.5.0-arm64.tar.gz
    └── mysql-8.0-arm64.tar.gz
```

## 3. 内网目标机部署步骤

前置条件：目标机已安装 Docker Engine 与 Docker Compose v2（可使用离线 rpm/deb 包先行安装 Docker 本体）。

```bash
tar -xzf modelcompass-offline-0.5.0-amd64.tar.gz
cd modelcompass-offline-0.5.0-amd64
chmod +x load-and-start.sh
./load-and-start.sh
```

手动命令等价流程：

```bash
gunzip -c images/modelcompass-0.5.0.tar.gz | docker load
# 注意包内 MySQL 压缩包名为 mysql-8.0-amd64.tar.gz 或 mysql-8.0-arm64.tar.gz
gunzip -c images/mysql-8.0-amd64.tar.gz | docker load   # ARM 包替换为 mysql-8.0-arm64.tar.gz
cp .env.example .env   # 修改 MYSQL_PASSWORD、MYSQL_ROOT_PASSWORD
docker compose -f docker-compose.yml --env-file .env up -d
```

容器入口脚本 `docker/entrypoint.sh` 会在每次启动应用前自动执行 `alembic upgrade head`：

- 首次部署自动创建全部表结构到最新迁移版本（当前为 `0005_profile_health`）。
- 后续替换新版应用镜像重启时，也会自动增量升级数据库结构。

## 4. 部署后验证与配置

- 管理台：`http://<服务器IP>:8000/model-compass/model-profiles`
- 服务健康检查：`curl http://<服务器IP>:8000/model-compass/healthz`
- OpenAPI：`http://<服务器IP>:8000/model-compass/openapi.json`

离线环境使用建议：

- **修改默认数据库密码**：编辑 `.env` 中的 `MYSQL_PASSWORD` 和 `MYSQL_ROOT_PASSWORD`（需在首次初始化空数据卷之前设置；已初始化的数据卷修改 `.env` 不会自动改库密码）。
- **健康监控周期参数**：在 `.env` 中配置 `MODELCOMPASS_HEALTH_MONITOR_ENABLED`、`MODELCOMPASS_HEALTH_MONITOR_CONCURRENCY`、`MODELCOMPASS_HEALTH_MONITOR_POLL_SECONDS`，修改后执行 `docker compose -f docker-compose.yml --env-file .env up -d` 生效。
- **访问上游模型**：模型探针与业务应用直连上游，不经过 ModelCompass 代理。离线内网中的 Profile 应指向内网可达的模型服务地址（如内网 vLLM、Ollama、内网 API 网关）。
- **安全边界**：服务当前无登录鉴权、API Key 明文返回，请部署于可信内网或在前面加带鉴权的反向代理。

## 5. 版本升级与数据备份

- 升级：在有网机器构建新版本镜像并替换离线包中的镜像与 `docker-compose.yml` 的 `image:` 标签，内网执行 `docker load` 后 `docker compose up -d`。数据库命名卷 `modelcompass_db_data` 保留，启动时自动迁移。
- 备份：定期执行 `docker exec modelcompass-db-1 mysqldump -uroot -p'<root密码>' modelcompass > backup.sql` 保存到内网备份介质。
