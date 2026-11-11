# 广告链路图谱

以乐视 F55（EUI 8.0 / Android 6）为样本，逆向 APK + 抓日志得出。
其它厂商结构类似，包名与域名不同。

## 1. 开机广告的完整链路

```
开机
 │
 ├─ TVos（root 原生进程）
 │   └─ /tvconfig/video.ts  ← 固件内置 MPEG-TS 品牌视频（只读，无 root 改不了）
 │
 ├─ AdManager (com.stv.bootadmanager, system uid)
 │   ├─ 读 ro.letv.ado=1 判断广告总开关
 │   ├─ 写系统属性：
 │   │    boot.letv.desktop.ad     ← 广告数据（JSON）
 │   │    boot.letv.ad.playinfo    ← 播放信息
 │   │    boot.video.finish=1      ← 固件视频已播完
 │   └─ libLetvAdSDKBootAdManager.so
 │        ├─ VASTDataParse::jsonParseAd / xmlParseAd
 │        ├─ AdService::vastFromNetworkMime
 │        ├─ AdService::TvDefaultBootVastGen
 │        └─ AdReqParam::isDisableAd（VIP 免广告分支）
 │
 ├─ deskplatform (桌面 Launcher)
 │   ├─ BootAdHelper: desktopBootAd-sendIntentToAdmanager
 │   ├─ 轮询 300ms 读 boot.letv.desktop.ad / boot.letv.ad.playinfo
 │   └─ 拿到数据 → 绘制广告浮层；等不到 → shouldPlayAd=false
 │
 └─ 网络
      ├─ ark.cp21.ott.cibntv.net        ← VAST 广告请求
      ├─ dc.cp21.ott.cibntv.net         ← 曝光上报
      └─ g3.letv.com                    ← AdManager APK 静默下载（回推）
```

**关键点**：广告是**桌面 Launcher 内绘制的浮层**，不是独立 Activity。
所以 `dumpsys window | grep mCurrentFocus` 永远显示 `com.stv.deskplatform/.Launcher`，
靠"抓前台 Activity"找不到广告 —— 必须看系统属性与日志。

## 2. 桌面推广位（与开机广告不同）

```
DesktopLocationRequest → http://stargazer-scloud.cp21.ott.cibntv.net
                          /proxy/api/v1/promotion?mac=<MAC>&posid=desktop_location
响应 → {"type":"promotion", "desktop_name":"com.stv.template.dibble", ...}
渲染 → 桌面顶部"VIP 年卡"入口 / 推荐榜
```

这是**服务端下发**的，卸载任何包都去不掉，只能 DNS 拦或换桌面。

## 3. 第三方 SDK 广告

| 包 | SDK | 特征 |
|---|---|---|
| `com.letv.unityplayer` | `com.mgtv.tv.sdk.ad` | `GetVodAdRequest`、`DetailAdSpaceLayout`，贴片广告 |
| `sina.mobile.tianqitongstv` | `cn.dx.mobileads` | 内置微博广告 SDK，`wbad://closead`、`延迟创建webview` |
| `com.kuyun.stv.androidtv` | 酷云 | 开机自启、数据上报 |

## 4. 域名清单（可直接用于网关拦截）

### ✅ 建议拦截

| 域名 | 用途 | 拦截影响 |
|---|---|---|
| `g3.letv.com` | AdManager APK 静默下载 | 无（只是装不上广告包） |
| `ota-scloud.cp21.ott.cibntv.net` | OTA 升级清单 | 无（不自动升级） |
| `ark.cp21.ott.cibntv.net` | VAST 广告请求 | 广告不加载 |
| `ark.le.com` / `ark.letv.com` | 同上（旧域） | 同上 |
| `ark-letv.yysh.mgtv.com` | 芒果系 VAST | 同上 |
| `ark.vmoters.com` | 第三方 VAST | 同上 |
| `ark.letv-epg.wasu.tv` | 华数系 VAST | 同上 |
| `dc.cp21.ott.cibntv.net` | 广告曝光上报 | 无 |
| `dc.letv.com` / `dev.dc.letv.com` | 同上 | 无 |
| `stargazer-scloud.cp21.ott.cibntv.net` | 桌面推广位 | 顶部推广入口消失 |
| `g3com.cp21.ott.cibntv.net` | 广告素材 CDN | 广告图/视频空 |

### ⛔ 绝对不能拦

| 域名 | 原因 |
|---|---|
| `api-oeco-itv.cp21.ott.cibntv.net` | 动态配置与业务主接口，拦了桌面会异常/白屏 |
| `accounts-scloud.cp21.ott.cibntv.net` | 账号登录 |
| `d-live-itv.cp21.ott.cibntv.net` | 直播源 |
| `membership-scloud.*` / `vip.open.*` | 会员鉴权（拦了会影响已购会员使用） |

### ⚠️ DNS 拦不住

`42.81.251.166`、`101.236.15.233` 等**备用直连 IP**。
设备拿到 `package_url_ip` 后会绕过 DNS，需要在路由器**防火墙/静态路由**层封，
或只在 DNS 层拦（能挡掉大部分，挡不住直连兜底）。

## 5. 取证命令速查

```bash
# 谁在写广告属性
adb shell getprop | grep -iE 'boot.letv|ado|advert'

# 广告 SDK 在不在跑
adb shell ps | grep -iE 'bootad|admanager|adlib'

# 广告域名是否在请求（需电视有日志权限）
adb shell "logcat -d | grep -iE 'cp21.ott|g3.letv|stargazer|vast'"

# 桌面判定结果（最关键的一行）
adb shell "logcat -d | grep -iE 'shouldPlayAd|desktopBootAd'"
# → desktopBootAd-shouldPlayAd = false   ← 说明这次没播广告
```

## 6. 通用方法论（换到别的厂商也能用）

1. **先判断层级**：固件视频？系统服务？桌面浮层？第三方 App？
2. **桌面浮层看属性**，不看 Activity。
3. **固件视频看 `/tvconfig`**（通常只读，无 root 无解）。
4. **回推看 logcat 的下载日志**，不要猜。
5. **域名从 APK 里挖**：`strings classes.dex | grep -E 'https?://'`，
   比抓包稳，且能拿到备用 IP。
