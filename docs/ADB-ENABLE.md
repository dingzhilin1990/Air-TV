# ADB 开启指南

> 实战统计：90% 的人卡在第一步——开不了 ADB。
> 本文把所有已知路径列全，按「能开 → 入口被藏 → 彻底封死」三种情况处理。

---

## 第 0 步：先判断是哪种情况

```bash
adb connect <电视IP>:5555
```

| 返回 | 含义 | 下一步 |
|---|---|---|
| `connected to ...` | 已连上 | 电视上点「始终允许」，进入第 3 节 |
| `connection refused` | 端口没开，ADB 未启用 | 看第 1、2 节 |
| `timeout` / `无法访问目标主机` | 网络不通 / 不同网段 | 先解决网络，别急着折腾 ADB |
| `unauthorized` | 连上了但没授权 | 电视上确认弹窗；没弹窗就撤销授权重试 |

---

## 第 1 节：常规入口（先试这个）

| 品牌 | 路径 |
|---|---|
| 小米 / Redmi | 设置 → 关于 → 连按「产品型号」7 次 → 账号与安全 → 开「ADB 调试」+「安装未知来源」 |
| 乐视 EUI | 设置 → 关于 → 连按版本号 → 开发者选项 → USB 调试（多数机型 `persist.adb.tcp.port=5555` 常开） |
| TCL / 雷鸟 | 设置 → 关于 → 本机信息 → 遥控「上 下 左 右」（间隔 <1 秒）→ 底部「更多」→ ADB |
| 索尼 | 设置 → 系统 → 关于 → 连按「Android TV 操作系统版本」7 次 → 开发者选项 → USB 调试 |
| 海信 / Vidda | 设置 → 设备偏好设置 → 关于 → 连按「版本号」7 次 → 开发者选项 → USB / 网络调试 |
| 通用 | 设置 → 关于 → 连按「版本号 / Build」7 次 → 开发者选项 → USB 调试 |

一条命令拿到对应步骤：

```bash
airtv adb-guide --brand xiaomi
```

---

## 第 2 节：入口被藏了？试这 9 条

> 原理：厂商删掉的通常只是**入口链接**，`android.provider.Settings` 的活动本身还在。
> 这 9 条来自 [BuddhaYi/android-tv-developer-enabler](https://github.com/BuddhaYi/android-tv-developer-enabler)（MIT，12KB APK）。
> 它**不提权**，只是导航到系统本来就有的设置页。

| # | 方式 | 说明 | 成功率 |
|---|---|---|---|
| 1 | `Intent: ACTION_APPLICATION_DEVELOPMENT_SETTINGS` | 标准入口 | 高 |
| 2 | 组件 `com.android.settings.DevelopmentSettings` | Android 8 前的旧类名 | 中 |
| 3 | 组件 `com.android.settings.development.DevelopmentSettingsActivity` | Android 8+ 新类名 | 高 |
| 4 | `SubSettings` + `DevelopmentSettingsDashboardFragment` | 通用 AOSP Fragment | 中 |
| 5 | `ACTION_DEVICE_INFO_SETTINGS` → 手动点版本号 7 次 | **最通用** | 很高 |
| 6 | `Settings.Global.putInt(adb_enabled, 1)` | 需 `WRITE_SECURE_SETTINGS` | 低 |
| 7 | `settings put global adb_enabled 1` | 需 root 或**已连上 ADB** | 仅救援时可用 |
| 8 | `ACTION_SETTINGS` | 打开设置根页 | 兜底 |
| 9 | `ACTION_WIRELESS_SETTINGS` | 个别 ROM 把开关放这儿 | 低 |

**手工试**（电脑上，无需装 APK）：

```bash
# 第 1 条
adb shell am start -a android.settings.APPLICATION_DEVELOPMENT_SETTINGS
# 第 3 条
adb shell am start -n com.android.settings/.development.DevelopmentSettingsActivity
# 第 5 条
adb shell am start -a android.settings.DEVICE_INFO_SETTINGS
```

> 装 APK 版则 9 条一键试，适合不想敲命令的场景。

---

## 第 3 节：特殊机型

| 设备 | 方案 | 注意 |
|---|---|---|
| **极米 Z7X / H3S / Z9X / M1 / Z6 / Z8X** | 装 [code-ant/z7x-adb](https://github.com/code-ant/z7x-adb) 的 APK，打开即开网络 ADB | 前提：固件 `ro.adb.secure=0`、SELinux Permissive。**卸载 APK 不会撤销已写入的 ADB 配置** |
| **华为 HarmonyOS 智慧屏** | 无公开可行方案 | 切换桌面后会失联、需恢复出厂，建议放弃 |
| **部分 TCL 中国区固件** | 只卡安装不卡连接：`settings put global verifier_verify_adb_installs 0` | 需 ADB 已连 |
| **纯 Tizen / webOS / Roku** | 不支持 | 不是 Android，没有 ADB |
| **老乐视 / 老康佳** | 部分机型看不到版本号，入口彻底无 | 只能放弃或用外接盒子 |

---

## 第 4 节：打开之后，立刻做这两件事

### 4.1 确认 ADB 常开（救援通道）

清理过程中如果 ADB 被关掉，你就**再也连不上**，只能恢复出厂。

```bash
airtv doctor --ensure-adb
```

它检查三项并尽量写回：

| 项 | 期望值 | 作用 |
|---|---|---|
| `settings get global adb_enabled` | `1` | ADB 总开关 |
| `persist.adb.tcp.port` | `5555` | 网络 ADB 端口，重启后保留 |
| `ro.adb.secure` | `1`（正常） | 有授权校验；`0` 表示免授权，安全性差 |

**如果写不进去**（普通电视通常会拒绝），先手动在开发者选项里确认「USB 调试」是开着的，再开始清理。

### 4.2 记下 IP 和原始桌面

```bash
airtv probe     # 记下型号、系统版本、桌面包名
```

原始桌面组件名是还原时的关键，别丢。

---

## 第 5 节：干完活记得关

```bash
# 关闭网络 ADB（保留 USB）
adb shell settings put global adb_enabled 0
```

网络 ADB 是**5555 端口明文**，局域网内任何设备拿到授权都能进 shell。用完关掉，别长期暴露。

---

## 附：为什么这一步这么难

| 原因 | 表现 |
|---|---|
| 厂商把入口从 UI 移除 | 设置里翻遍找不到「开发者选项」 |
| 入口藏在工厂菜单 | 需要遥控器特殊按键组合，改错会弄坏屏幕参数 |
| 版本号点击无效 | 连点 7 次没反应，说明该 ROM 改了这个逻辑 |
| 需要账号/激活 | 部分品牌要求登录账号才开放 |
| 端口被固件封 | ADB 开了但 5555 不监听 |

**这也是为什么文章里说"同样的教程，有人几分钟，有人卡在第一步"。**
不是教程不对，是设备差异太大。

---

## 参考

- [BuddhaYi/android-tv-developer-enabler](https://github.com/BuddhaYi/android-tv-developer-enabler) — 9 种路径，MIT，12KB
- [code-ant/z7x-adb](https://github.com/code-ant/z7x-adb) — 极米系列，MIT
- [Lpaipai/xgimi-adb-guide](https://github.com/Lpaipai/xgimi-adb-guide) — 极米手动开启过程
- `airtv adb-guide` — 本项目的命令行版本
