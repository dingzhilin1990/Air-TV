# 小米电视 4A（MiTV4-ANSM0）实测档案

采集：2026-12-05 ｜ 设备 `192.168.1.23` ｜ 固件 `22.10.20.3354`

## 1. 基本信息

| 项 | 值 |
|---|---|
| 型号 | Xiaomi MiTV4-ANSM0（小米电视 4A 系列） |
| 系统 | Android 6.0.1 / SDK 23 |
| 桌面 | `com.mitv.tvhome`（PatchWall） |
| 包数 | 74（🟢10 / 🟡36 / 🔴15 / ⛔13） |
| 健康分 | 85/100 |
| 网络 | **无默认网关**（`/proc/net/route` 只有 on-link 路由） |

## 2. 三条必须记住的实测结论

### ① 这台机器**不允许 adb 禁用组件**

三种写法都试过，全部被拒：

```
pm disable-user --user 0 <pkg>   → SecurityException: attempt to change component state
pm disable <pkg>                 → SecurityException: attempt to change component state
pm hide <pkg>                    → SecurityException: Neither user 2000 nor current process has MANAGE_USERS
```

原因：MIUI 电视固件把 `CHANGE_COMPONENT_ENABLED_STATE` 从 shell（uid 2000）里摘掉了。
**不是我们参数写错，重试无用。**

结论：这台电视在无 root 前提下**只能读，不能禁**。

### ② `--action uninstall` 在这台机器上不可回滚

Android 6 没有 `cmd package install-existing`（N 才加）。用 `pm uninstall --user 0` 卸掉后，
系统包理论上还能用 `pm install -r /system/...apk` 装回，但：

- `/data/app` 的包（商城/游戏/音乐/日历/小米视频）APK 会被真正删除；
- 装回后签名、数据、权限都不一定复原。

所以**没有执行**。我们的底线是"一条命令回滚"，做不到就不动。

### ③ 截图前有噪声

`screencap -p` 在输出 PNG 前会多打一行 `argc: 2`。这是 0.3.3 修复的：
改为在输出里查找 PNG 签名，而不是只认首 4 字节。

## 3. 顺带发现

- 该机**没有默认网关**，只能访问局域网。广告/推荐大概率拉不到数据，
  但也意味着"改 DNS 去广告"在这台机器上同样无效（没有出口）。
- 屏保指向 `com.android.deskclock`，且 `screensaver_enabled=0`，
  `com.mitv.screensaver`（priv-app TVSmartScreenSaver）当前未被使用。

## 4. 能做什么

| 能力 | 状态 |
|---|---|
| 读取设备信息 / 扫描分级 | ✅ |
| 健康检查（含截图、崩溃、桌面存活） | ✅ |
| 快照（本地基线） | ✅ |
| 禁用/清理 | ❌ 固件拒绝 |
| 换桌面 | 未试（`pm set-home-activity` Android 6 无此命令，需走 `am start -a MAIN -c HOME`） |
| 代理/DNS 去广告 | ❌ 无默认网关，没有出口可拦 |

## 5. 如果一定要清理

只有两条路，代价都写在后面：

1. **刷开发版固件 / 开 root** —— 能拿到 `CHANGE_COMPONENT_ENABLED_STATE`，
   但破坏 OTA 与保修，且与本项目"不刷机"的定位冲突。
2. **接受不可逆**：`pm uninstall --user 0` 只挑 `/system` 下的包
   （`analytics` / `statistic` / `tvpush` / `videoplayer`），
   装回靠 `pm install -r <系统路径>`。**我不建议，且需要你明确同意。**

## 6. 一句话

**这台电视是"只读设备"。** 工具能看清它、能给它做体检，但改不动它——
这不是我们的 bug，是 MIUI 的权限设计。把这条写进档案，比反复重试有价值。
