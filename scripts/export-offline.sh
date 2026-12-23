#!/usr/bin/env bash
# 导出内网离线部署包。用法：
#   bash scripts/export-offline.sh --arch amd64
#   bash scripts/export-offline.sh --arch arm64
# 可选参数：--version 0.5.0（默认读取 app/__init__.py 中的版本号）
set -euo pipefail

cd "$(dirname "$0")/.."
ARCH="amd64"
VERSION="$(python -c "import re; print(re.search(r'__version__\s*=\s*\"([^\"]+)\"', open('app/__init__.py', encoding='utf-8').read()).group(1))")"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --arch) ARCH="$2"; shift 2 ;;
    --version) VERSION="$2"; shift 2 ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
done

if [[ "$ARCH" != "amd64" && "$ARCH" != "arm64" ]]; then
  echo "只支持 --arch amd64 或 arm64" >&2
  exit 2
fi

APP_TAG="modelcompass:${VERSION}"
if [[ "$ARCH" == "arm64" ]]; then
  APP_TAG="modelcompass:${VERSION}-arm64"
fi
DB_TAG="mysql:8.0-${ARCH}"

BUNDLE_NAME="modelcompass-offline-${VERSION}-${ARCH}"
BUNDLE_DIR="release/${BUNDLE_NAME}"
rm -rf "$BUNDLE_DIR"
mkdir -p "$BUNDLE_DIR/images"

echo "==> 构建应用镜像 ${APP_TAG} (${ARCH})"
if [[ "$ARCH" == "arm64" ]]; then
  docker buildx build --platform linux/arm64 --target runtime -t "$APP_TAG" --load .
else
  docker build --target runtime -t "$APP_TAG" .
fi

echo "==> 准备 MySQL 镜像 ${DB_TAG} (${ARCH})"
if ! docker image inspect "$DB_TAG" >/dev/null 2>&1; then
  # 按多架构索引中对应平台的精确 manifest digest 拉取与打标，避免改动本机 mysql:8.0 标签或混入多平台层
  TARGET_DIGEST="$(python - "$ARCH" <<'PY'
import json, subprocess, sys
arch = sys.argv[1]
out = subprocess.check_output(["docker", "buildx", "imagetools", "inspect", "--raw", "mysql:8.0"])
data = json.loads(out)
print(next(m["digest"] for m in data["manifests"] if m.get("platform", {}).get("architecture") == arch))
PY
)"
  docker pull "public.ecr.aws/docker/library/mysql@${TARGET_DIGEST}" || docker pull "mysql@${TARGET_DIGEST}"
  docker tag "${TARGET_DIGEST}" "$DB_TAG"
fi
ACTUAL_DB_ARCH="$(docker image inspect "$DB_TAG" --format '{{.Os}}/{{.Architecture}}')"
if [[ "$ACTUAL_DB_ARCH" != "linux/${ARCH}" ]]; then
  echo "MySQL 镜像架构不符：期望 linux/${ARCH}，实际 ${ACTUAL_DB_ARCH}" >&2
  exit 1
fi

ACTUAL_APP_ARCH="$(docker image inspect "$APP_TAG" --format '{{.Os}}/{{.Architecture}}')"
if [[ "$ACTUAL_APP_ARCH" != "linux/${ARCH}" ]]; then
  echo "应用镜像架构不符：期望 linux/${ARCH}，实际 ${ACTUAL_APP_ARCH}" >&2
  exit 1
fi

echo "==> 导出镜像压缩包"
docker save "$APP_TAG" | gzip -1 > "$BUNDLE_DIR/images/${APP_TAG/:/-}.tar.gz"
docker save "$DB_TAG" | gzip -1 > "$BUNDLE_DIR/images/${DB_TAG/:/-}.tar.gz"

sed -e "s|image: mysql:8.0|image: ${DB_TAG}|" \
    -e "s|image: modelcompass:0.5.0|image: ${APP_TAG}|" \
    compose.offline.yaml > "$BUNDLE_DIR/docker-compose.yml"
# 对 arm64 导出避免 docker save 在 containerd 多架构存储下混入其他平台 blob：已通过精确 digest 单独打标隔离

python - "$BUNDLE_DIR" "$BUNDLE_NAME" "$ARCH" "$APP_TAG" "$DB_TAG" <<'PY'
import sys
from pathlib import Path

bundle, name, arch, app_tag, db_tag = sys.argv[1:]
root = Path(bundle)
readme = Path("scripts/offline/README-offline.md").read_text(encoding="utf-8")
label = "linux/amd64" if arch == "amd64" else "linux/arm64"
if arch == "amd64":
    wrong_hint = "若为 ARM（`aarch64`），请改用本项目的 `arm64` 离线包。"
    expected_arch = "`x86_64`"
else:
    wrong_hint = "若目标机为 `x86_64`，请改用本项目的 `amd64` 离线包。"
    expected_arch = "`aarch64`"
readme = (
    readme.replace("linux/amd64", label)
    .replace("（amd64 对应 `x86_64`，arm64 对应 `aarch64`）", f"（目标机应为 {expected_arch}）")
    .replace("modelcompass:0.5.0", app_tag)
    .replace("mysql:8.0", db_tag)
    .replace("modelcompass-0.5.0.tar.gz", f"{app_tag.replace(':', '-')}.tar.gz")
    .replace("mysql-8.0.tar.gz", f"{db_tag.replace(':', '-')}.tar.gz")
    .replace("modelcompass-offline-0.5.0-amd64", name)
    .replace("若为 ARM（`aarch64`），需在有网构建机上使用 buildx 按 `linux/arm64` 重新构建导出。", wrong_hint)
)
(root / "README-离线部署.md").write_text(readme, encoding="utf-8")
PY

cp scripts/offline/load-and-start.sh scripts/offline/load-and-start.ps1 "$BUNDLE_DIR/"
chmod +x "$BUNDLE_DIR/load-and-start.sh"

cat > "$BUNDLE_DIR/.env.example" <<'EOF'
# ModelCompass 离线部署配置
MODELCOMPASS_PORT=8000
MODELCOMPASS_LOG_LEVEL=INFO

# MySQL 配置（首次初始化空数据卷前请修改密码）
MYSQL_ROOT_PASSWORD=modelcompass_root
MYSQL_DATABASE=modelcompass
MYSQL_USER=modelcompass
MYSQL_PASSWORD=modelcompass
MYSQL_PORT=3306

# 模型健康后台监控
MODELCOMPASS_HEALTH_MONITOR_ENABLED=true
MODELCOMPASS_HEALTH_MONITOR_CONCURRENCY=4
MODELCOMPASS_HEALTH_MONITOR_POLL_SECONDS=5
EOF

docker compose -f "$BUNDLE_DIR/docker-compose.yml" --env-file "$BUNDLE_DIR/.env.example" config -q
(cd "$BUNDLE_DIR" && sha256sum images/*.tar.gz > SHA256SUMS.txt && sha256sum -c SHA256SUMS.txt)

tar -cf - -C release "$BUNDLE_NAME" | gzip -1 > "release/${BUNDLE_NAME}.tar.gz"
echo "完成: release/${BUNDLE_NAME}.tar.gz"
