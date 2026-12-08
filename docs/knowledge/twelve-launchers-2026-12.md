# 12 个电视桌面项目横向对照（2026-12）

> 目的：我们卡在三件事上——**改不了默认桌面、禁不了组件、广告回推**。
> 看这 12 个项目有没有已经解过的，别自己重造。

星级为 2026-12-08 抓取。

## 1. 全景

| 项目 | ★ | 语言 | 怎么接管 HOME | 关键点 |
|---|---|---|---|---|
| CleanYourTV | 63.8k | Python | 装自带桌面 + `set-home` | 清理用 `pm disable-user`，**不做 uninstall**；有 Home guard |
| Aerial | 14.3k | Kotlin | 标准版声明 HOME；Guard 版用**无障碍** | 国产电视不弹"选桌面"，必须开无障碍 + 通知使用权 |
| Free My TV | 7.0k | Java | 声明 HOME + 睡眠切换 | TCL 有 TGuard 二次杀进程；导出/导入设置文件 |
| Tigris | 709 | Kotlin | 标准版 / Guard（不声明 HOME） | 分品牌兼容矩阵；明确"小米 PatchWall 阻止接管时先诊断" |
| GenTV | 749 | Java | 声明 + 无障碍强制 | 手机端安装；明说"开机广告是固件在桌面启动前播的" |
| quiet-tv | 324 | Java | relay / 厂商 shim（`home-proxy`） | 把厂商包名编进构建（酷开、小米） |
| OneTV | 269 | Kotlin | 声明 HOME | 直播 / 网页 / 手机遥控 |
| halo-tv | 1083 | Python | Aerial 二次开发，Standard/Guard/Lite | Guard 面向"固件限制第三方桌面" |
| tvOS-Launcher | 673 | Java | 声明 HOME + 无障碍按键 | 内置 CleanYourTV beta 清理器 + 一键撤销 |
| OmarchyTV | 620 | Java | `cmd package set-home-activity` | **只 disable 不 uninstall**；3 次崩溃 5 分钟内自动还原原桌面 |
| 归藏电视 | 307 | Java | 声明 HOME（小米适配） | 明确**移除了**上游的一键清理与禁用流程 |
| Couchy Launcher | 178 | Kotlin | `set-home-activity` + 禁旧桌面 | 最简；文档直接给 adb 命令 |

## 2. 对照我们的三个卡点

### 卡点一：固件不认第三方 HOME 声明

**行业解法只有两条**：Guard（不声明 HOME，用无障碍把前台抢回来）/ 厂商 shim（自定义包名 + 中转）。
Aerial、Tigris、halo-tv、GenTV 都是 Guard 路线。quiet-tv 走 shim。

它们的共同前提是**用户手动去电视设置里开无障碍**，而国产电视经常把入口藏起来。
Aerial 的原话：*"电视设置里没有这些入口时，Aerial 只能当普通 App 用。"*

→ **这是我们能补的空白**：adb shell 有 `WRITE_SECURE_SETTINGS`，可以直接写
`enabled_accessibility_services` / `enabled_notification_listeners`。
0.3.7 已实现（`airtv/guardperm.py`），Android 6 也能用，不依赖 `cmd`。

### 卡点二：`pm disable-user` 被固件拒绝

- CleanYourTV / OmarchyTV / Couchy：**假定 disable 可用**，主力手段就是它。
- OmarchyTV 明确"只用 disable，绝不 uninstall，不碰 DNS 和 setupwraith"——保守到极致。
- 归藏电视干脆**移除了**上游的禁用流程，只做桌面。
- 只有我们实测了"disable 被拒 → uninstall + 装回 + 清 update"的闭环。

→ 结论：**没有项目解决这个**。我们的做法是独有资产，但代价是"卸载"比"禁用"风险高，
所以必须保留三步装回与快照（已做）。

### 卡点三：开机广告回推

GenTV 写得最直白：*"去掉开机广告？那是电视固件在桌面启动前播放的。"*
quiet-tv 也只做"排查"（`docs/APP_MANAGEMENT.md`），不承诺消除。
Tigris、Couchy 完全不提广告回推。

→ 12 个项目没有一个解决开机广告。**不是我们无能，是无 root 场景下的共性边界。**
我们的 `proxy` 取证已经证明"拦了还会播"，这条写进结论即可。

## 3. 我们采纳了什么

| 采纳 | 来源 | 落地 |
|---|---|---|
| Guard 授权自动化 | Aerial / Tigris / GenTV 的"手动开无障碍"痛点 | `guardperm.py`：解析 `dumpsys package` 找服务组件，写入 secure settings，幂等不重复 |
| 无 `cmd` 时给出 Guard 出路 | Tigris 的分机型策略 | `home_gate_error()`：非 Guard 变体在无 cmd 机型上直接指路 |
| 崩溃看门狗的思路 | OmarchyTV（3 次崩溃 5 分钟回滚） | 未实现（需常驻进程），记为后续可选 `verify --watch` |
| "别停原厂桌面"的安全观 | GenTV（停用后可能黑屏只能 ADB 救） | 我们早已把 `com.mitv.tvhome`、`com.stv.deskplatform` 列为硬禁 |

## 4. 不采纳

| 项 | 原因 |
|---|---|
| 自带桌面 APK | 我们是 CLI，不跟 12 个 launcher 抢同一件事 |
| 手机端配对 / 无线 ADB 握手（OmarchyTV、GenTV） | 需要 App；我们假设电脑在场 |
| `tools/relay.py`（CleanYourTV） | 解决的是"沙箱连不到局域网"，我们本地跑 |
| relay/shim 构建（quiet-tv） | 需要 Android 构建链，且各厂商固件不同 |

## 5. 一句话结论

**12 个项目里 11 个在解决"看什么"，只有 CleanYourTV 在解决"跑什么"。**
两个问题都不包括"开机那 15 秒广告"——那是固件的地盘。

我们真正独有的，是**把"改不动"也变成可验证的结论**：哪一步被拒、为什么、还剩哪条路。
