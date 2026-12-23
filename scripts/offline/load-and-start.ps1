$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "==> 1/3 导入 Docker 镜像"
$tmpDir = Join-Path $PSScriptRoot ".image-load-tmp"
New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null
try {
    foreach ($archive in Get-ChildItem -Path "images" -Filter "*.tar.gz") {
        $tarName = [System.IO.Path]::GetFileNameWithoutExtension($archive.Name)
        Write-Host "解压并加载 $($archive.Name) ..."
        tar -xzf $archive.FullName -C $tmpDir
        $tarPath = Join-Path $tmpDir $tarName
        if (-not (Test-Path $tarPath)) { throw "解压失败：未找到 $tarPath" }
        docker load -i $tarPath
    }
} finally {
    Remove-Item $tmpDir -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "==> 2/3 准备 .env 配置"
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "已生成 .env，生产使用前请修改数据库密码。"
}

Write-Host "==> 3/3 启动 ModelCompass（离线模式）"
docker compose -f docker-compose.yml --env-file .env up -d
$portLine = Get-Content .env | Where-Object { $_ -match "^MODELCOMPASS_PORT=" } | Select-Object -Last 1
$port = if ($portLine) { ($portLine -split "=", 2)[1] } else { "8000" }
Write-Host "管理台地址：http://127.0.0.1:$port/model-compass/model-profiles"
