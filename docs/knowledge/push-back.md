# 静默回推对抗

> 现象：清理完当天很干净，过几天（或重启几次）广告又回来了，内容还会变。
> 这不是"清理没生效"，而是**厂商的守护服务把包重新装回来了**。

## 1. 三个典型信号

在 `adb shell` 里任一条命中，基本可以确认存在回推：

```bash
# ① 包挂在了 /data/app（系统应用本该在 /system/app）
pm path com.stv.bootadmanager
# → package:/data/app/com.stv.bootadmanager-1/base.apk   ← 被"升级"过

# ② dumpsys 里出现 UPDATED_SYSTEM_APP
dumpsys package com.stv.bootadmanager | grep -E 'flags|versionName'
# → flags=[ SYSTEM HAS_CODE ALLOW_CLEAR_USER_DATA UPDATED_SYSTEM_APP ]
# → versionName=106.0.76        （系统原版可能是 3.0.00）

# ③ 卸载过的包，installed 又变回 true
dumpsys package com.stv.bootadmanager | grep 'User 0:'
# → installed=true
```

## 2. 抓现行（最可靠）

回推通常发生在**开机后 2–4 分钟**（等网络就绪）。用后台监控守在窗口内：

```bash
adb shell logcat -c                     # 清空
# 立刻重启，然后在 6 分钟内持续抓：
adb shell "logcat -d | grep -iE 'PatchUpdate|AdManager|bootad|vast'"
```

命中的典型日志（乐视 F55，2026-11-11 实测）：

```
E CommonService:  "package_name": "com.stv.bootadmanager",
E CommonService:  "package_url":
   "http://g3.letv.com/.../AdManager-LETV-v106.0.76-others-202507031...apk"
E CommonService:  "package_url_ip": "http://42.81.251.166/..."
E CommonService: [PatchUpdate][PatchUpdateDownTask]:mPackageName : com.stv.bootadmanager
```

四个关键信息一次拿全：**执行者（CommonService）→ 下载源（g3.letv.com）→ 备用 IP → 目标包**。

## 3. 归因方法

TVOps 的 `guard --explain` 按这个顺序推断：

| 步骤 | 线索 | 结论 |
|---|---|---|
| 1 | 谁的 PID 打印了 `PatchUpdate` / `mPackageName` | 执行者包名 |
| 2 | 同一行前后的 `package_url` | 下载域名 |
| 3 | `package_url_ip` | 备用直连 IP（DNS 拦不住） |
| 4 | 时间戳 vs 开机时长 | 触发窗口 |
| 5 | `pm path` 指向 `/data/app` | 确认是"更新副本"而非系统包 |

## 4. 三级对抗策略

### L1 重清（治标，5 秒）

```bash
pm uninstall <pkg>              # 删 /data/app 副本
pm uninstall --user 0 <pkg>     # 再对用户卸载
```

TVOps：`tvops guard --heal` 定期执行。缺点：每次开机都会被推一次。

### L1.5 本机 HTTP 代理（2026-11-11 实测有效，但只拦得住一部分）

当 DNS 改不了（`ndc` 权限被拒、`setprop net.dns1` 无效）时，这是**唯一不需要 root 的网络层手段**。

```bash
# 1. 电脑起代理（零依赖 Python，见 aerial/letv/tvproxy.py）
python tvproxy.py --mode block --port 8889

# 2. 电视指向代理（shell 有 WRITE_SECURE_SETTINGS，可写）
adb shell settings put global http_proxy 192.168.0.101:8889

# 3. 取消
adb shell settings put global http_proxy :0
```

**实测结果（乐视 F55）**：

| 域名 | 是否被拦 | 说明 |
|---|---|---|
| `stargazer-scloud.../promotion` | ✅ 拦到 5+ 次 | 桌面推广位接口 |
| `dc.cp21.ott.cibntv.net` | ✅ | 广告曝光上报（每 2 秒心跳） |
| `ark.cp21.ott.cibntv.net` | ✅ | VAST 广告请求 |
| `g3.letv.com` | ❌ 没抓到 | APK 下载走 **native socket**，不读系统代理 |
| 桌面内容推荐 | ❌ 拦不了 | 来自 `api-oeco-itv`，是业务主接口，拦了白屏 |

**三个硬限制**（决定了它无法根治）：

1. **native 下载不走代理**。`libLetvAdSDKBootAdManager.so` 用自己的网络栈，系统 `http_proxy`
   只对 `HttpURLConnection` / 部分 OkHttp 生效 → AdManager 仍被回推。
2. **本地缓存**。`/fastplay/shutdown/vast.json.cache`（root 权限）存着上次的 VAST，
   网络被拦也会播缓存。`pm clear com.stv.bootadmanager` 只能清应用私有目录，清不掉这个。
3. **桌面推荐内容走业务接口**，不能拦。

**结论**：代理能显著减少上报与推广位请求，让 `shouldPlayAd=false` 成为常态，
但**不能消除开机广告**（缓存 + 回推）。要彻底解决只能换桌面或网关侧拦截。

### L2 阻断下载源（治本，需网关权限）

在路由器 / AdGuard Home / Pi-hole 拦截：

```
g3.letv.com                      # APK 下载主域
ota-scloud.cp21.ott.cibntv.net   # OTA 清单
42.81.251.166                    # 备用直连 IP（需防火墙层，DNS 拦不住）
```

TVOps：`tvops dns --export adguard`。

### L3 换层（终极，改使用习惯）

- 用 HDMI 盒子（当贝 / Apple TV / Google TV）绕过电视系统
- 电视只当显示器，ADB 指向盒子

## 5. 为什么不能直接卸载守护服务

看名字会以为 `com.stv.commonservice` 是"公共云服务"，可以卸。**不能。**

实测（乐视 F55）：`pm uninstall --user 0` 掉 `commonservice` / `appdaemon` / `systemupgrade`
三个包后重启，电视**卡在开机动画** —— `sys.boot_completed` 持续为空、
`init.svc.bootanim=running` 超过 6 分钟，物理屏停在重启界面。

系统框架在启动阶段依赖它们，缺一个就卡住。

**结论**：这三个包进 `forbidden` 清单，程序层面拒绝卸载。对抗只能在 L1/L2 做。

## 6. 各厂商对照（持续补充）

| 厂商 | 守护/推送包 | 触发时机 | 下载域 | 可否卸载 |
|---|---|---|---|---|
| 乐视 EUI | `com.stv.commonservice`<br>`com.stv.appdaemon`<br>`com.stv.systemupgrade` | 开机 ~3 分钟 | `g3.letv.com` | ⛔ 不可，会卡开机 |
| 小米 PatchWall | `com.miui.systemAdSolution`<br>`com.mitv.*` 云控 | 开机 / 联网后 | `*.miui.com` / `*.xiaomi.com` | ⚠️ 部分可 disable |
| TCL / 雷鸟 | 待补 | 待补 | 待补 | 待补 |
| 海信 VIDAA | 待补 | 待补 | 待补 | 待补 |

> 贡献方式：`tvops scan --export` 生成 profile，附一段开机 6 分钟的 logcat 摘要即可。

## 7. 检测话术（给非技术用户）

> "清完不是永久生效。电视开机后会自己联网下载广告程序装回来。
> 我们能在网关拦掉它的下载地址，这样它永远装不回来 —— 但需要你路由器的管理权限。"

这句比"已经帮你清理干净了"诚实，也解释了为什么需要第二步。
