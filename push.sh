#!/bin/bash
# 一键推送到 GitHub（首次需先执行 gh auth login）
#
# 用法：
#   gh auth login          # 选 GitHub.com → HTTPS → Login with a web browser
#   gh auth setup-git
#   bash push.sh           # 或 bash push.sh 自定义仓库名
set -e

OWNER="dingzhilin1990"
REPO="${1:-tvops}"
DESC="Android TV 治理控制台：去广告 · 计划 · 验证 · 守护 · 回滚。无 root，全程可逆。"

echo "▶ 1/3 检查登录状态"
if ! gh auth status >/dev/null 2>&1; then
  echo "❌ 未登录。请先运行：gh auth login"
  exit 1
fi
gh auth setup-git

echo "▶ 2/3 确认仓库 $OWNER/$REPO"
if gh repo view "$OWNER/$REPO" >/dev/null 2>&1; then
  echo "  仓库已存在，直接推送"
else
  echo "  创建仓库…"
  gh repo create "$OWNER/$REPO" --public --description "$DESC" --source . --remote origin --push
  echo "✅ 已创建并推送"
  echo "   https://github.com/$OWNER/$REPO"
  exit 0
fi

echo "▶ 3/3 推送 main 分支"
git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$OWNER/$REPO.git"
git push -u origin main

echo ""
echo "✅ 完成：https://github.com/$OWNER/$REPO"
