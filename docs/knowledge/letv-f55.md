# 乐视 F55 机型档案

采集时间：2026-11-10 ~ 11-11 ｜ 设备 `192.168.0.100`

## 1. 设备信息

| 项 | 值 |
|---|---|
| 型号 | F55 |
| 系统 | Android 6.0（API 23），EUI 8.0.114S_0706 |
| build | `V2605RCN02C080114B07061S`（2022-07-06） |
| 芯片 | MStar `mooney` / `almond`，AArch32 |
| 分辨率 | 1920×1080 |
| root | ❌ 无（production build，`adb root` / `su` / remount 全不可用） |
| ADB | 常开 `persist.adb.tcp.port=5555` |
| 桌面 | `com.stv.deskplatform/.ui.activity.Launcher` |

## 2. 能力边界（重要）

| 项目 | 结论 |
|---|---|
| `pm disable-user` | ❌ 固件拦截（`SecurityException: package uid=1000`） |
| `pm hide` | ❌ 需 `MANAGE_USERS` |
| `pm uninstall --user 0` | ✅ **唯一可用手段** |
| `pm install-existing` | ❌ Android 6 无此命令 |
| 改 `/tvconfig/config/Flags` | ❌ 只读（`ADVERT_BOOTING_ENABLE=1` 改不了） |
| 改 `ro.letv.ado` | ❌ `ro.*` 只读，值恒为 1 |
| 改 `/system/etc/hosts` | ❌ 只读 |
| 改 `/tvdatabase/*.db` | ✅ 可写，但 73 张表全是画质/信号设置，无广告开关 |
| 自造 `persist.*` 属性 | ✅ 可写，但 APK 不读（实测 8 个属性全无引用） |

## 3. 已卸载清单（2026-11-10 清理，桌面正常）

```
com.letv.android.tv.letvlive   乐视直播
com.letv.lekids                儿童模式
com.letv.leso                  乐视视频
com.stv.calendar               日历
com.stv.cdeapk                 增值业务
com.stv.factorytest            出厂测试
com.stv.guider                 桌面推荐流
com.stv.lekey                  遥控器按键
com.stv.litemode               轻量模式
com.stv.message                消息推送
com.stv.miracast               投屏
com.stv.music                  音乐
com.stv.net.misc               网络杂项
com.stv.reportService          数据上报
com.stv.stvpush                推送服务
com.letv.tvos.appstore         应用商店
com.letv.combine               跨屏
com.letv.unityplayer           播放器（含 mgtv 广告 SDK）
sina.mobile.tianqitongstv      天气（含微博广告 SDK）
```

## 4. ⛔ 禁卸清单

| 包 | 后果（实测） |
|---|---|
| `com.stv.commonservice` | **卡在开机动画**，`boot_completed` 空超 6 分钟 |
| `com.stv.appdaemon` | 同上风险；应用守护，负责拉起系统服务 |
| `com.stv.systemupgrade` | OTA，卸载可能阻塞启动流程 |
| `com.stv.deskplatform` | 桌面本体，卸了无 Home |
| `com.stv.systemui` | 系统 UI |

## 5. 回推链（广告反复回来的根因）

```
开机 ~3 分钟
  com.stv.commonservice (PatchUpdateDownTask)
    → http://g3.letv.com/.../AdManager-LETV-v106.0.76-...apk
    → 静默安装到 /data/app/com.stv.bootadmanager-1
    → UPDATED_SYSTEM_APP，installed=true
    → 覆盖 pm uninstall --user 0 的状态
```

同一机制还回推：`com.stv.commonservice` 自身（v14.2.01）、`com.letv.tvos.appstore`（v7.5.0）。

## 6. 固件层（无解部分）

```
/tvconfig/video.ts    6,433,736 字节  MPEG-TS 开机品牌视频
/tvconfig/config/Flags  ADVERT_BOOTING_ENABLE=1  AD_SWITCH_ENABLE=1
播放者：root 进程 /applications/bin/tvos
```

`/tvconfig` 只读、无 overlay、无 root → **改不了**。

## 6.5 网络层实测（2026-11-11 第二轮）

| 手段 | 结果 |
|---|---|
| 电视 → 本机 ping | ✅ 通（同网段 0% 丢包，2.4ms） |
| 电视 → 本机 TCP | ✅ 通（`toybox nc` 收到 HTTP 200） |
| `iptables` 封 IP | ❌ `Permission denied (you must be root)` |
| `ndc resolver setnetdns` | ❌ `Error connecting (Permission denied)` |
| `setprop net.dns1` | ❌ 无效，仍为 47.102.184.147 |
| `settings put global http_proxy` | ✅ 可写，且**系统代理对 Java 层生效** |
| 代理拦 `stargazer`/`dc`/`ark` | ✅ 成功 |
| 代理拦 `g3.letv.com` APK 下载 | ❌ native 下载不走代理 |
| `pm clear com.stv.bootadmanager` | ✅ Success，清掉应用私有缓存 |

当前 DNS：`47.102.184.147` / `223.6.6.6`（公网阿里 DNS，非路由器）。

## 7. 结论

1. 能清掉：桌面推荐流、预装娱乐应用、第三方广告 SDK、推送/上报。
2. 清不掉（设备侧）：固件开机视频、服务端下发的桌面推广位、静默回推的 AdManager。
3. 持久去广告只能在网关侧拦 `g3.letv.com` + `ota-scloud.cp21.ott.cibntv.net`。
4. 不要为了去广告卸守护服务 —— 会卡开机，且还原时容易踩"副本崩溃"的坑。

## 8. 还原

```bash
# 单个包（两步法，缺第二步会崩溃循环）
adb shell "pm install -r --user 0 /system/app/CommonService/CommonService.apk"
adb shell "pm uninstall com.stv.commonservice"
adb reboot
```

或 `tvops restore --last`。
