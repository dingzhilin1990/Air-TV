# 参与贡献

## 能做什么

| 类型 | 放哪 | 备注 |
|---|---|---|
| 新机型 profile | `tvops/data/profiles/<品牌型号>.json` | 最有价值。附 `tvops scan --export` 的原始输出 |
| 真机验证记录 | `docs/VERIFICATION.md` | 写清机型、Android 版本、固件、验证到哪一层 |
| 知识/踩坑 | `docs/knowledge/` | 一篇一个主题，附命令与原始输出 |
| 命令/逻辑 | `tvops/` | 改完必须能过 `python tests/test_smoke.py` |
| 文档纠错 | 任意 `*.md` | 链接必须能打开 |

## 本地检查

```bash
python -m compileall -q tvops     # 语法
python tests/test_smoke.py        # 81 项，不需要设备
```

测试不需要真机，也不联网。涉及设备的路径用假对象模拟（见 `tests/test_smoke.py` 里的 `FakeAdb`）。

## 提交前必须过

1. `python tests/test_smoke.py` 全绿。
2. 新增命令要同时改 `README.md` 的命令一览和 `docs/` 的对应说明。
3. 改了默认行为，写进 `CHANGELOG.md` 的 `[未发布]` 段。
4. 中文文档用简体；代码注释可用中文，标识符用英文。

## 安全红线（违反直接拒）

- **不提交** 任何真实 IP、设备序列号、Wi-Fi 名、ADB 密钥、APK、截图里的账号信息。
- **不提交** 预编译二进制或第三方 APK。
- **不改** `risk.py` 的硬禁清单去"放开"某个包，除非附事故证据。
- **不做** root / 刷机 / 改 `/system` 相关功能。
- 涉及禁用/卸载的动作，必须保留可逆路径（`pm enable` 或两步装回）。

## 报告问题

用 Issue 模板，附：

```
机型 / Android 版本 / 固件
执行的命令（原样）
完整输出（含报错）
是否仍能开机、能否连 ADB
```
