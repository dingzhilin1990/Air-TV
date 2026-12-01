# CleanYourTV 调研笔记

> 仓库：<https://github.com/Gathin23/cleanyourtv> · 站点：<https://cleanyour.tv>
> 调研时间：2026-11-23 · 许可：**MIT**（`LICENSE` 实测为 MIT，GitHub 侧显示 NOASSERTION）

## 1. 它是什么

一个 **Python 工具链 + 参考桌面**的组合，不是普通"去广告脚本"：

| 组成 | 内容 |
|---|---|
| `PROMPT.md` | 给 AI Agent 的作业流程（人复制粘贴给 Claude Code / Codex / Gemini CLI） |
| `tools/` | `tv.py`（ADB 客户端）+ `disable.sh` / `check.py` / `restore.sh` / `adb-closed.py` 等 |
| `launcher/` | 参考桌面，包名 `com.gathin.tvhome`，Java + AndroidX，`minSdk` 26，**无 INTERNET 权限** |
| `examples/<型号>/` | 每台实测机型一个文件夹：`debloat.txt` + `tv.json`（README 表格由它生成） |
| `addons/` | 独立 Gradle 工程的"模块卡片"App，永不编进 launcher |
| `themes/` | 纯配置的主题（`config.json` + 截图） |
| `AGENTS.md` | 给 Agent 的仓库级规则（16KB，含硬约束与 PR 门槛） |

规模：60.4K★ / 7,931 fork / 2026-11-22 仍在更新。语言标 Python，但桌面与插件是 Java。

## 2. 我们与它的定位差异

| | CleanYourTV | Air-TV |
|---|---|---|
| 重心 | 清理 + 换桌面（把电视变干净、变好看） | 清理之后的**运维闭环**（验证、守护、回滚、收尾） |
| 交付形态 | 一个 Agent 提示词 + 一堆脚本 | 可编排的 CLI（17 个命令）+ 机型知识库 |
| 对 Agent 的假设 | 人把提示词贴给 Agent，Agent 照着做 | 项目本身可被 Agent 调用（`docs/agent.md`） |
| 桌面 | 自研 launcher（576KB 体积上限） | 不造桌面，做 9 个桌面的适配器 |

结论：**互补，不竞争。** 它的 `examples/` 是我们 profile 的上游数据源之一。

## 3. 吸收了什么（已落地）

### ① 默认 disable，绝不 uninstall —— ★ 最重要

原文（AGENTS.md，不可协商的规则）：

> **Disable, never uninstall.** `pm disable-user --user 0`, one package per shell call.
> No `pm uninstall`, no root, nothing flashed. Every step must be undone by `tools/restore.sh`.

我们之前默认 `pm uninstall --user 0`，代价在乐视上全部兑现了：
需要装回 → `pm install -r` 产生 `/data/app` 副本 → 副本缺 `oat/lib` → 崩溃循环。

落地：
- `airtv apply` 默认 `--action disable`，回滚是 `pm enable`（一步、不需要 APK）
- `airtv restore` 先查 `pm list packages -d`，发现"包还在只是被禁用"就直接 `pm enable`
- `pm path` 有输出 **不等于** 已还原（disable 后路径仍在）——这个陷阱写进 SAFETY 第 4 节

### ② 硬禁清单要"列全"，不能靠关键词猜

它列的是实测会起不来的清单：`android`、`android.ext.services` / `.shared`、
`com.android.permissioncontroller`、`com.google.android.overlay.modules.*`、
`com.android.phone`、`com.android.systemui` / `.shell` / `.settings` / `.tv.settings`。

我们的启发式会把 `com.android.permissioncontroller` 判成 yellow（不在原清单里）。
落地：全部进 `FORBIDDEN_EXACT` / `FORBIDDEN_PREFIX_REASON`。

### ③ 工厂包连"点开看看"都不行

> Never start a factory or test package (`com.cvte.tv.hkcfac`, `mediatek.factorymenu.ui`).
> On some boards that flips a factory-mode flag the shell cannot undo.

落地：两个包进硬禁清单；原因写明"启动即翻转工厂标志"。

### ④ Home guard：以 `mFocusedApp` 为唯一判据

> The stock launcher is disabled only after the new launcher is installed and confirmed as
> Home (`dumpsys activity activities | grep mFocusedApp`).

落地：`airtv reskin` 新增 `mFocusedApp` 复核，并把 `home_owner` 写进结果 JSON。

### ⑤ setupwraith 持有 Wi-Fi 时禁用 = 断网 + 断 ADB

> On Google TV, check `dumpsys wifi | grep -o 'cname=[^ ]*'` before disabling setupwraith:
> if it owns the saved Wi-Fi network, disabling it takes the TV off Wi-Fi and ADB.

落地：`reskin preflight` 检查该项并告警；写入 SAFETY 5.6。

### ⑥ CVTE 板卡：保留原厂桌面 + 重启复验

> On a CVTE board, leave its stock launcher enabled… Make the new launcher Home with
> `cmd package set-home-activity`, reboot once, and confirm Home and ADB come back.
> Don't enable a remote-key helper in the same pass (#741).

落地：`com.cvte.tv.launcher.*` 进禁卸前缀；检测到 `com.cvte.*` 时
`reskin` 强制要求 `--reboot-verify`（否则直接拒绝执行）。

### ⑦ 收尾必须关 ADB，而且要验证"真的关了"

> Close ADB afterwards… check it with `tools/adb-closed.py <tv ip> <port>`…
> Only the tool's "closed" counts. Port 5555 is plaintext.

落地：新增 `airtv handover`——先查残留（代理 / ADB 开关 / 网络端口 / 无线调试），
再关 ADB；**代理没清就拒绝关 ADB**（否则再也连不上）。

### ⑧ 小批量 + 批间截图

> Disable in small batches and screenshot between them.

我们已有批间健康门禁，但缺截图。留作后续（`apply --screenshot`）。

## 4. 明确不吸收

| 项 | 原因 |
|---|---|
| 自研桌面（`com.gathin.tvhome`） | 我们做适配器，不做第 10 个桌面 |
| 主题系统 / 模块卡片 UI | 与治理无关，且需要 Android 构建链 |
| `examples/` 的 Windows/POSIX 双份脚本 | 我们用 Python 单实现，避免两端漂移 |
| 576KB APK 体积门禁 | 那是桌面项目的纪律，不适用于 CLI |

## 5. 一个必须澄清的误读

`addons/ad-blocking` **不做拦截**。它只是 Pi-hole / AdGuard Home 的**遥控面板**：
显示今日查询数/拦截数，并提供"暂停 5 分钟"按钮（`Server.java` 是 API 客户端，不是代理）。
作者也注明"**未在真实 Pi-hole / AdGuard 上验证过**"。

真正的设备侧/网络侧拦截在 Air-TV 的 `netblock`（本机 HTTP 代理）与 `dns`（网关规则）里。

## 6. 可以继续借鉴（未落地）

1. **`debloat.txt` 互操作**：`airtv scan --export-debloat` 输出 1 包 1 行的纯文本，
   可直接喂给它的 `tools/disable.sh`；反向也能导入它们的 `examples/`。
2. **`--screenshot` 批间取证**：`adb exec-out screencap` 存到 `.airtv/shots/`。
3. **"一次只问一个清单问题"**：把"家人会用的应用（流媒体/语音/投屏/固件升级）"
   合并成一个勾选清单，而不是逐个 y/N。这是交互设计上的优化，值得抄。

## 7. 许可证说明

`LICENSE` 为 **MIT**（Copyright (c) 2026 Gathin）。理论上可以复用代码，
但本次**只吸收规则与设计**，未复制任何源文件；`launcher/` 内的 Outfit 字体为 OFL 1.1，
与我们无关。
