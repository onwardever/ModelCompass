#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "==> 1/4 校验镜像包完整性"
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c SHA256SUMS.txt
fi

echo "==> 2/4 导入 Docker 镜像（若本地已存在同名同标签镜像仍会覆盖更新）"
for archive in images/*.tar.gz; do
  echo "加载 $archive ..."
  gzip -dc "$archive" | docker load
done

echo "==> 3/4 准备 .env 配置"
if [ ! -f .env ]; then
  cp .env.example .env
  echo "已生成 .env，生产使用前请检查并修改其中的数据库密码。"
fi

echo "==> 4/4 启动 ModelCompass（离线模式，不拉取任何外部镜像）"
docker compose -f docker-compose.yml --env-file .env up -d

echo ""
echo "完成。可通过以下地址访问："
PORT=$(grep -E '^MODELCOMPASS_PORT=' .env | tail -n1 | cut -d= -f2 || true)
PORT=${PORT:-8000}
echo "  管理台:  http://127.0.0.1:${PORT}/model-compass/model-profiles"
echo "  Swagger: http://127.0.0.1:${PORT}/model-compass/docs"
echo "  健康检查: http://127.0.0.1:${PORT}/model-compass/healthz"
