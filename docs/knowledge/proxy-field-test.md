# 网络层拦截实测报告

**设备**：乐视 F55（EUI 8.0 / Android 6 / 无 root）
**时间**：2026-11-11
**目的**：在设备侧无法卸载守护服务的前提下，尝试从网络层阻断开机广告

---

## 1. 先测"哪些网络手段可用"

| 手段 | 结果 | 原始输出 |
|---|---|---|
| `iptables -L` | ❌ | `can't initialize iptables table 'filter': Permission denied (you must be root)` |
| `iptables -A OUTPUT -j DROP` | ❌ | 同上，exit=3 |
| `ndc resolver setnetdns 100 '' 192.168.0.101` | ❌ | `Error connecting (Permission denied)` |
| `setprop net.dns1 192.168.0.101` | ❌ | 执行成功但读回仍是 `47.102.184.147` |
| 改 `/system/etc/hosts` | ❌ | 只读分区 |
| `settings put global http_proxy` | ✅ | 可写，且**系统代理对 Java 层生效** |

**前置条件验证**（很重要，之前因跨网段失败过）：

```
电视 ping 本机 192.168.0.101  → 0% packet loss, rtt 2.4ms   ✅
电视 toybox nc 本机 8889      → HTTP/1.1 200 OK ... TVOPS     ✅
```

同网段下 IP 层和 TCP 都通，Windows 防火墙未拦截。

---

## 2. 代理方案实测

### 设置

```bash
# 电脑
python tvproxy.py --mode block --port 8889
# 电视
adb shell settings put global http_proxy 192.168.0.101:8889
```

### 拦截结果（真实日志）

| 域名 | 请求次数 | 是否拦截 | 性质 |
|---|---|---|---|
| `stargazer-scloud.cp21.ott.cibntv.net` | 20+ | ✅ | 桌面推广位接口 |
| `dc.cp21.ott.cibntv.net` | 每 2 秒 1 次 | ✅ | 广告曝光上报心跳 |
| `ark.cp21.ott.cibntv.net` | 每 5 秒 1 次（连续 3 分钟） | ✅ | VAST 广告请求 |
| `upgrade-hdtv.cp21.ott.cibntv.net` | 3 | ❌ **当时未拦** | **APK 升级真实通道** |
| `g3cn.cp21.ott.cibntv.net` | 1 | ❌ **当时未拦** | 升级 CDN |
| `42.81.254.79` | 3 | ❌ **当时未拦** | **IP 直连，绕过域名规则** |
| `g3.letv.com` | 0 | — | 本机从未出现该域名请求 |

### 关键发现

1. **`ark` 每 5 秒重试一次**，连续 3 分钟 —— 直接证明广告请求被掐断、SDK 在死循环重试。
2. **`g3.letv.com` 从未出现**，真正的 APK 下载走的是 `upgrade-hdtv.cp21.ott.cibntv.net`
   和 IP 直连 `42.81.254.79`。**只拦 `g3.letv.com` 完全无效**，这是之前失败的根因。
3. **`stargazer` 被拦 20+ 次**，但桌面顶部"VIP 年卡"入口仍然显示 —— 桌面用了本地缓存渲染。

---

## 3. 为什么仍然没彻底解决

### 硬限制一：本地缓存

```
/fastplay -> /data/fastplay
/fastplay/shutdown: Permission denied
```

`vast.json.cache` 存在这里，属主 root。网络被拦后，AdManager 播上一次缓存的广告。
`pm clear com.stv.bootadmanager` 只能清 `/data/data/<pkg>/`，清不到 `/fastplay`。

### 硬限制二：APK 回推拦不全

即使补上 `upgrade-hdtv` + IP 直连，仍存在：

- `pm path` 显示 `/data/app/com.stv.bootadmanager-1`，说明副本被重新安装
- 回推走 `com.stv.commonservice` 的 `PatchUpdate`，域名可能轮换
- IP 直连可随时新增，域名规则追不上

### 硬限制三：代理依赖电脑常开

`http_proxy` 是持久设置。代理进程一旦停止，电视**所有 HTTP 请求失败**，
表现为无法联网、桌面加载不出内容。

实测期间电视离线 1 小时，ADB 与 ping 全部不可达，无法远程清除设置 ——
只能等它上线后由守候脚本自动 `settings put global http_proxy :0`。

---

## 4. 结论

| 判断 | 内容 |
|---|---|
| 代理能做什么 | 显著减少广告请求、上报、推广位接口访问；让 `shouldPlayAd=false` 成为常态 |
| 代理不能做什么 | 清除本地缓存、彻底阻断 APK 回推、消除桌面内容推荐 |
| 是否推荐日常使用 | **不推荐**。依赖电脑常开，且代理故障会导致电视断网 |
| 推荐场景 | 短期取证（observe 模式看清电视在请求什么）、配合换桌面使用 |

**一句话**：网络层拦截是"减少广告"的有效手段，但不是"根除广告"的方案。
无 root 的国产电视，要彻底干净只有两条路：**换桌面** 或 **网关侧拦截**。

---

## 5. 复现步骤

```bash
# 1. 观察模式：先看清电视在请求什么（安全，不拦截）
tvops proxy serve --mode observe --port 8889
tvops proxy apply --host-ip 192.168.0.101 --port 8889
# 等待 2-3 分钟，看终端输出的域名列表
tvops proxy revert        # ★ 用完立刻清，否则电视断网

# 2. 拦截模式
tvops proxy serve --mode block --port 8889
tvops proxy apply --host-ip 192.168.0.101 --port 8889
# 验证完
tvops proxy revert
```

⚠️ **顺序不能反**：必须先 `apply`（设代理）→ 保持 `serve` 运行 → 最后 `revert`（清代理）→ 再停 `serve`。
反了就会让电视断网。

---

## 6. 给后续开发者的建议

1. **不要用 `g3.letv.com` 当唯一拦截目标**，那是错的。
2. 拦截列表要同时包含**域名 + IP**，IP 直连是绕过域名规则的常用手法。
3. `observe` 模式比 `block` 模式更有价值——先取证，再决策。
4. 任何改动前先把 `http_proxy` 清空逻辑写好，否则会制造"电视断网"的二次故障。
