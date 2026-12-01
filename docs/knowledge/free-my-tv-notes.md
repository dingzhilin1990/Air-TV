# Free My TV 调研笔记

**调研对象**：[simbasjungles/free-my-tv](https://github.com/simbasjungles/free-my-tv)
**调研时间**：2026-11-12
**项目属性**：MIT / 6.3K★ / 纯 Android 应用（无 Gradle、约 2MB APK）+ webOS/Tizen Web 应用

---

## 1. 它是什么

一个**跨平台的干净电视主屏**：

| 平台 | 实现 | 安装方式 |
|---|---|---|
| Google TV / Android TV (8+) | 原生 APK | `adb install` |
| LG webOS (3+) | HTML/CSS/JS `.ipk` | LG Developer Mode |
| Samsung Tizen (2015+) | `.wgt` | TizenBrew |

**与 Air-TV 的关系：又一个"桌面层"项目，但它的三个工程手法值得直接抄。**

---

## 2. ⭐ 三个最有价值的启发

### 2.1 TV 内自连 ADB：`127.0.0.1:5555`

Free My TV 的 APK **不用电脑**，它在电视内部连自己的 adbd：

> "It uses the TV's own ADB, from inside the TV."

连接的地址是 `127.0.0.1:5555`，用的是 App 自己的密钥（会触发一次「允许 USB 调试」弹窗）。
执行的都是标准命令：`cmd package set-home-activity`、`settings put secure screensaver_components`、
`pm disable-user`、`dumpsys activity recents`、`am force-stop`……

**为什么这条对我们最重要**：

Air-TV 现在所有能力都依赖**电脑跑 adb**。这就是为什么：
- `guard --watch` 需要电脑常开
- `proxy` 方案一停电脑，电视就断网
- 用户出差/关机时，回推的包没人清

如果做一个**极小的电视端 App**（只需 `Runtime.exec("adb connect 127.0.0.1:5555")` + 跑几条 shell），
就能实现**电视自愈守护**：开机后自己检查包有没有被装回、自己重清、自己上报。

这是把 `guard` 从"需要电脑"变成"电视自己管自己"的唯一路径，已记入路线图 v0.3。

### 2.2 `cmd package set-home-activity`：换桌面的正确姿势

我们在乐视文档里写过"Android 6 无 `cmd package set-home-activity`"，这是对的（Android 7+ 才有）。
但 Free My TV 证明：**只要系统 ≥ 7，这是设置默认 Home 的最可靠方式**，比让用户按主页键选「始终」稳定得多。

配套的还有：
```bash
settings put secure screensaver_components <组件名>   # 设屏保
pm disable-user --user 0 <原厂桌面>                   # 关闭而非卸载原桌面
```

我们的 `reskin` 适配器（路线图 v0.4）应该按这个顺序做，并**先检测 API 版本**：
API ≥ 24 用 `cmd package set-home-activity`，API < 24 退回"引导用户按主页键"。

### 2.3 Watchdog：5 分钟 3 次崩溃自动回退

Free My TV 有一个**独立进程**的 Watchdog：5 分钟内崩溃 3 次，自动切回原厂主页。

我们的对应缺陷：
- `apply` 只在**每批执行后**检查健康，但**没有检查"回滚本身是否成功"**
- 没有"连续失败计数"的熔断

改进方向（已落地一部分）：
1. 一批失败 → 回滚该批 → **回滚后再 verify 一次**
2. 回滚后仍不健康 → 立即中止，提示 `airtv restore --last`
3. 连续 2 批失败 → 中止，不再继续

---

## 3. 其他可吸收点

| 做法 | 说明 | 我们的落地 |
|---|---|---|
| **关闭状态表存在 TV 侧** | `pm disable-user` 的状态记在 TV 的 settings 里，重装 App 后仍能恢复 | snapshot 双写：本地 JSON + 设备 `/sdcard/.airtv/`，换电脑也能恢复 |
| **PROTECTED 保护列表** | 画面、声音、输入、遥控配对、Google 服务、Play Store、系统组件、工厂菜单**永不关闭** | 补进 `risk.py` 的 forbidden 清单 |
| **TCL 后台限制的解法** | `appops set <pkg> AUTO_START allow` / `APP_AUTO_START allow` | 写入机型知识库（TCL 章节） |
| **保护列表按类别组织** | 不是一堆包名，而是"画面/声音/输入/遥控…"分类 | forbidden 清单也按类别注释 |
| **一键撤销在 TV 上** | 不用电脑，电视里就能恢复 | 属于 2.1 的延伸（需要电视端 App） |
| **i18n 28 种语言** | `assets/i18n/<lang>.json` | 我们只有中文，可先补英文 README |
| **`docs/` 即官网** | GitHub Pages 托管文档 | 优先级低 |
| **敏感 token 不入 APK** | `tools/send_key.py` 单独推送 | 我们无 token 需求，但快照里可能含 MAC，导出时需脱敏 |

---

## 4. 明确不吸收

| 不吸收 | 原因 |
|---|---|
| 主屏 UI / 60fps Canvas 绘制 | 我们不做桌面 |
| TMDB / 天气 / 加密行情 / Plex / Trakt / Home Assistant | 全是内容聚合，与治理无关 |
| webOS / Tizen 适配 | 非 Android，ADB 够不着 |
| 屏保 / 照片 / 昼夜主题 | 桌面层功能 |
| 重造 ADB 客户端 | 我们已经有了（`adb.py`），不需要 Java 版 |

---

## 5. 平台限制的对照（互相印证）

Free My TV 列的限制，和我们的实测高度一致：

| 它的说法 | 我们的实测 |
|---|---|
| "较新系统可能限制后台启动、网络 ADB" | 乐视 Android 6 的 ADB 常开靠 `persist.adb.tcp.port` |
| "Android 14 Play Protect 拦截侧载，必须用 adb 安装" | 未验证（无该设备） |
| "Chromecast Android 14 重启后 5555 关闭，需重开 `adb tcpip 5555`" | 未验证 |
| "TCL 默认阻止后台运行" | 未验证（无 TCL 设备） |
| "Huawei HarmonyOS 切换后失联，需恢复出厂" | 与我们"Aerial 不建议"的判断一致 |

**结论**：不同项目独立得出相同的"能力边界"，说明这些边界是真实的，不是我们没做到。

---

## 6. 许可证

**MIT**，可自由借鉴甚至复用代码（与本项目的 MIT 兼容）。

但当前实现**未使用其任何代码**，仅借鉴设计。如果将来复用，需在 NOTICE 中注明来源。

---

## 7. 结论

1. Free My TV 是**桌面**，我们是**治理**，仍是互补关系。
2. **TV 内自连 ADB** 是解决"电脑必须常开"的关键钥匙，值得单独做一期。
3. **Watchdog + 回滚后复验**是防变砖的最后一道闸，已落地一部分。
4. **PROTECTED 分类**让禁卸清单更可读，已补进代码。
5. MIT 许可友好，未来可以放心复用具体实现。
