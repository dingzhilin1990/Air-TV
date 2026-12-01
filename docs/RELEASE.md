# 发布检查表

> 每次打 tag / 发 Release 前过一遍。**任何一项 ❌ 都不发。**

## 1. 硬门槛（必须全 ✅）

| # | 检查 | 命令 | 判据 |
|---|---|---|---|
| 1 | 测试全绿 | `python tests/test_smoke.py` | `OK`，且项数与 CHANGELOG 一致 |
| 2 | 语法 | `python -m compileall -q airtv` | 无输出 |
| 3 | 全部命令可解析 | 逐个 `--help` | 19 个命令都有 usage |
| 4 | 离线命令可用 | `reskin list` / `dns --export` / `focus bank` | 正常输出 |
| 5 | 文档链接 | 见下方脚本 | 0 个失效 |
| 6 | 无敏感信息 | `git grep -nE "192\.168|ghp_|PRIVATE KEY"` | 只剩示例占位符 |
| 7 | 无垃圾文件入库 | `git ls-files \| grep -E "pycache\|\.pyc\|\.airtv/"` | 空 |
| 8 | 版本一致 | `python -m airtv --version` vs `CHANGELOG` | 一致 |
| 9 | 工作区干净 | `git status --short` | 空 |
| 10 | 有远端 | `git remote -v` | 指向目标仓库 |

链接检查脚本（无依赖）：

```python
import os, re
bad = []
for root, _, files in os.walk('.'):
    if '.git' in root or '__pycache__' in root:
        continue
    for fn in files:
        if fn.endswith('.md'):
            p = os.path.join(root, fn)
            for m in re.finditer(r'\[[^\]]*\]\(([^)]+)\)', open(p, encoding='utf-8').read()):
                link = m.group(1)
                if link.startswith(('http', 'mailto:', '#')):
                    continue
                t = os.path.normpath(os.path.join(root, link.split('#')[0]))
                if link.split('#')[0] and not os.path.exists(t):
                    bad.append((p, link))
print(bad or "✅ 0 个失效链接")
```

## 2. 软件层（发 1.0 前必须）

- [x] `pyproject.toml` + `console_scripts`：`pipx install .` 可用
      （v0.2.0 已完成：数据移入 `airtv/data/profiles/`，由 `airtv/paths.py` 定位；
      已在干净 venv 验证 `airtv --version` / `reskin list` / `focus bank`）
- [ ] CI 通过（`.github/workflows/ci.yml`：Ubuntu + Windows × 3.10/3.13）
- [ ] 打 tag：`git tag -a v0.2.0 -m "..."` 并推送
- [ ] Release 附 `SHA256SUMS`（对应我们自己打包的产物）

## 3. 真机层（发 1.0 前必须）

- [ ] `doctor --ensure-adb` → `apply --action disable` → `verify` → `restore` 全链路
  至少在 1 台设备跑通
- [ ] `focus selftest --yes` 通过（尤其第 ③ 步"系统仍正常"）
- [ ] `install --apk` 在真机装成功一次
- [ ] `handover --close-adb` 执行后，确认 5555 不可达
- [ ] 把结果写进 `docs/VERIFICATION.md`（机型 / 版本 / 到哪一层）

## 4. 准出结论怎么写

发布说明里必须包含这几句（不要美化）：

```
真机验证：<机型>，<Android 版本>，验证到 L1/L2/L3。
未验证：<列出>。
已知不可解：<例如无 root 时开机广告无法根治>。
```

## 当前状态（2026-12-01）

| 项 | 状态 |
|---|---|
| 1-9 硬门槛 | ✅ |
| 10 有远端 | ✅ https://github.com/dingzhilin1990/Air-TV |
| pipx 安装 | ✅ 已做（venv 实测 + CI 每轮验证） |
| CI | ✅ 5 作业全绿（3.10/3.13 × Ubuntu/Windows + 打包），2026-12-01 |
| 真机验证 | ⚠️ 乐视 F55 部分完成；apply/focus/install 未跑全链路 |

**结论：已上线的 v0.2.2 可公开使用；标 1.0 前必须补真机全链路验证。**
