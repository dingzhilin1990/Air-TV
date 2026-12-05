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

## 2. 禁用被固件拒绝（不可绕过）

```
pm disable-user --user 0 <pkg>  → SecurityException: attempt to change component state
pm disable <pkg>                → 同上
pm hide <pkg>                   → Neither user 2000 nor current process has MANAGE_USERS
```

MIUI 把 `CHANGE_COMPONENT_ENABLED_STATE` 从 shell（uid 2000）里摘掉了。
**这是参数改不动的**，重试无意义。

## 3. 但"卸载 → 装回"闭环成立（2026-12-05 实测）

拿 `com.xiaomi.statistic`（`/system/vendor/app/MiTVStat`）做了完整实验：

| 步骤 | 命令 | 结果 |
|---|---|---|
| 0 备份 | `adb pull /system/vendor/app/MiTVStat/MiTVStat.apk` | 883,737 B，sha256 `c8107bb0…` |
| 1 卸载 | `pm uninstall --user 0 com.xiaomi.statistic` | **Success**，用户 0 下消失，进程被杀 |
| 2 装回 | `pm install -r --user 0 /system/vendor/app/MiTVStat/MiTVStat.apk` | **Success**，但变成 `UPDATED_SYSTEM_APP`（多一份 `/data/app` 副本） |
| 3 清副本 | `pm uninstall com.xiaomi.statistic` | **Success**，回到纯系统版 |

结束时核对：

```
pm path  → /system/vendor/app/MiTVStat/MiTVStat.apk
flags    → [ SYSTEM HAS_CODE ALLOW_CLEAR_USER_DATA ALLOW_BACKUP ]   # 与实验前逐字相同
version  → versionCode=3 / 1.0                                       # 未变
健康分   → 85/100                                                    # 未变
```

`pm install-existing` 在这台机器上**不存在**（Android 6 没有该命令），所以恢复必须走
"系统 APK 重装 + 清 update" 两步。

## 4. 边界：什么样的包能这么办

| 包位置 | 卸载可逆性 | 做法 |
|---|---|---|
| `/system`、`/system/vendor` | ✅ 可闭环 | 卸载 → 用系统 APK 重装 → 清 update（本机已验证） |
| 仅 `/data/app`（应用商店装的） | ⚠️ 需先备份 | 先 `adb pull` APK，卸载后用备份装回；装回后是用户应用，签名相同、数据会丢 |

本机的 10 个绿灯里：

- **系统分区（可闭环）**：`com.miui.tv.analytics`、`com.xiaomi.statistic`、
  `com.xiaomi.mitv.tvpush.tvpushservice`、`com.mitv.videoplayer`
- **仅 /data/app（需备份）**：`com.mitv.shoplugin`、`com.xiaomi.gamecenter.sdk.service.mibox`、
  `com.xiaomi.mimusic2`、`com.xiaomi.mitv.calendar`、`com.mitv.mivideoplayer`

## 5. 其他实测

- **截图噪声**：`screencap -p` 输出前多打 `argc: 2`。0.3.3 已修（查找 PNG 签名而非首 4 字节）。
- **无默认网关**：只能访问局域网；广告/推荐大概率拉不到数据，
  改 DNS/代理去广告在这台机器上也无效（没有出口）。
- 屏保实际是 **`com.xiaomi.tv.gallery/.view.ScreenSaverActivity`**（相册屏保），
  不是 `com.mitv.screensaver`；`screensaver_enabled=0` 说明系统开关关闭但相册仍会拉起。
- **没有 `cmd` 命令**（`/system/bin/sh: cmd: not found`），只有 `pm`。
  影响：`set-home-activity`、`install-existing` 全部不可用。

## 6. 一句话

**这台电视禁不了（disable 被拒），但可以"卸了再装回来"，且能回到原封状态。**
结论来自实测，不是推断——三步命令和每步输出都记在上面。

## 7. 操作记录（2026-12-05）

| 时间 | 操作 | 结果 |
|---|---|---|
| 16:48 | 快照 `.airtv/snapshot-20261205-164835-…json` | ✅ |
| 16:52 | `pm disable-user` ×6 | ❌ 固件拒绝，0 改动 |
| 16:57 | `statistic` 卸载→装回→清 update | ✅ 回到原封 |
| 17:03 | `com.miui.tv.analytics` + `com.xiaomi.mitv.tvpush.tvpushservice` 卸载 | ✅ 2/2，健康分 85 不变 |

APK 备份（在 `.airtv/backup/`，已 gitignore）：

```
MiTVStat.apk            883,737 B  sha256 c8107bb0…
MiTVBiAnalytics.apk   5,657,907 B  sha256 fa76cab0…
TVPushService.apk       685,274 B  sha256 9a29d42d…
```

装回命令（任选其一）：

```bash
airtv restore --last --snapshot .airtv/snapshot-20261205-164835-xiaomi-mitv4-ans.json
# 或单包手工：pm install -r --user 0 /system/app/MiTVBiAnalytics/MiTVBiAnalytics.apk
```

下一步（待观察 1-2 天）：`com.mitv.videoplayer`（预告播放会失效）。
仅 `/data/app` 的 4 个包需先备份 APK 再动。
