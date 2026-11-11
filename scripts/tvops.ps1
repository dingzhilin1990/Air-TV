# TVOps 便捷启动（Windows PowerShell）
# 用法: .\scripts\tvops.ps1 scan --profile profiles\letv-f55.json
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    python -m tvops @args
} finally {
    Pop-Location
}
