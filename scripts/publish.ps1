# 发布到 GitHub（PowerShell 版）
# 用法：powershell -File scripts\publish.ps1 [-RepoName airtv] [-Visibility public]
param(
    [string]$RepoName = "Air-TV",
    [string]$Visibility = "public"
)
$ErrorActionPreference = "Stop"
$Desc = "Android TV 治理控制台：去广告 · 计划 · 验证 · 守护 · 回滚（无 root，全程可逆）"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw "缺 gh CLI：https://cli.github.com/" }
gh auth status 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { throw "还没登录 GitHub。先运行：gh auth login" }

$Login = gh api user --jq .login
Write-Host "账号：$Login  仓库：$RepoName（$Visibility）"

if (Select-String -Path README.md -Pattern "<owner>" -Quiet) {
    (Get-Content README.md -Raw -Encoding utf8).Replace("<owner>", $Login) |
        Set-Content README.md -Encoding utf8 -NoNewline
    git add README.md
    git commit -q -m "docs: 填入真实仓库地址"
    Write-Host "README 已替换"
}

$Ver = "v" + (python -c "import airtv;print(airtv.__version__)")
git rev-parse -q --verify "refs/tags/$Ver" 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { git tag -a $Ver -m $Ver; Write-Host "已打 tag $Ver" }

gh repo view "$Login/$RepoName" 2>&1 | Out-Null
if ($LASTEXITCODE -eq 0) {
    git remote get-url origin 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { git remote add origin "https://github.com/$Login/$RepoName.git" }
    git push -u origin main
} else {
    gh repo create $RepoName "--$Visibility" --description $Desc --source . --remote origin --push
}

git push --tags
gh repo edit "$Login/$RepoName" --add-topic android-tv --add-topic adb --add-topic debloat --add-topic parental-control 2>&1 | Out-Null

Write-Host ""
Write-Host "完成：https://github.com/$Login/$RepoName"
