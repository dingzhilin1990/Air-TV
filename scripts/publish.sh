#!/usr/bin/env bash
# 发布到 GitHub：建仓库 → 填占位符 → 推送 main 与 tag → 设置 topics
# 用法：bash scripts/publish.sh [仓库名] [public|private]
set -euo pipefail

REPO_NAME="${1:-Air-TV}"
VISIBILITY="${2:-public}"
DESC="Android TV 治理控制台：去广告 · 计划 · 验证 · 守护 · 回滚（无 root，全程可逆）"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

command -v gh >/dev/null || {
  echo "❌ 缺 gh CLI：https://cli.github.com/"
  exit 1
}
gh auth status >/dev/null 2>&1 || {
  echo "❌ 还没登录 GitHub。先运行：gh auth login"
  exit 1
}

LOGIN="$(gh api user --jq .login)"
echo "账号：$LOGIN"
echo "仓库：$REPO_NAME（$VISIBILITY）"

# 1. 把 README 里的 <owner> 换成真实账号
if grep -q "<owner>" README.md; then
  sed -i "s|<owner>|$LOGIN|g" README.md
  git add README.md
  git -c user.name="${GIT_AUTHOR_NAME:-$LOGIN}" \
      -c user.email="${GIT_AUTHOR_EMAIL:-$LOGIN@users.noreply.github.com}" \
      commit -q -m "docs: 填入真实仓库地址"
  echo "✅ README 已替换为 $LOGIN"
fi

# 2. 版本 tag（已存在则跳过）
if ! git rev-parse -q --verify "refs/tags/v$(python -c "import airtv;print(airtv.__version__)" 2>/dev/null)" >/dev/null; then
  VER="v$(python -c "import airtv;print(airtv.__version__)" 2>/dev/null || echo 0.0.0)"
  git tag -a "$VER" -m "$VER"
  echo "✅ 已打 tag $VER"
fi

# 3. 建仓库 / 复用
if gh repo view "$LOGIN/$REPO_NAME" >/dev/null 2>&1; then
  echo "仓库已存在，直接推"
  git remote get-url origin >/dev/null 2>&1 \
    || git remote add origin "https://github.com/$LOGIN/$REPO_NAME.git"
  git push -u origin main
else
  gh repo create "$REPO_NAME" "--$VISIBILITY" --description "$DESC" \
     --source . --remote origin --push
fi

# 4. 推 tag + 元数据
git push --tags
gh repo edit "$LOGIN/$REPO_NAME" \
  --add-topic android-tv --add-topic adb --add-topic debloat \
  --add-topic android-tv-launcher --add-topic parental-control >/dev/null || true

echo
echo "✅ 完成：https://github.com/$LOGIN/$REPO_NAME"
echo "   Actions：https://github.com/$LOGIN/$REPO_NAME/actions"
echo "   Release：https://github.com/$LOGIN/$REPO_NAME/releases/new?tag=v0.2.0"
