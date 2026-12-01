# Air-TV 便捷启动（Windows PowerShell）
# 用法: .\scripts\airtv.ps1 scan --profile profiles\letv-f55.json
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    python -m airtv @args
} finally {
    Pop-Location
}
