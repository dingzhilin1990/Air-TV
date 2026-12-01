# SmartTube 调研笔记

> 仓库：<https://github.com/yuliskov/SmartTube> · 站点：smarttubeapp.github.io
> 调研时间：2026-11-23 · 许可：GPL 系（README 引用 GPL 第 16 条责任限制，具体版本见仓库 LICENSE）

## 1. 它是什么

单人维护（Yurii / yuliskov）的 **Android TV / TV Box 媒体客户端**，
用来看"各种公开来源"的视频。不上任何应用商店，只发 F-Droid 与 GitHub Releases。

它**不是**去广告工具，但它的广告处理方式是整个生态里最彻底的一种。

## 2. 四层去广告：我们一直只做了两层

SmartTube 的存在证明了"去广告"其实有四个互不替代的层面：

| 层 | 做法 | 代表 | 代价 |
|---|---|---|---|
| ① 内容源 | 客户端**根本不请求广告** | SmartTube | 只能覆盖单一 App；要重写客户端 |
| ② 网络 | DNS / 代理 / 网关拦域名 | Air-TV `dns` / `netblock`、Pi-hole | 电脑或网关必须常在；IP 直连、本地缓存绕得过 |
| ③ 界面 | 换桌面，去掉推荐位/推广位 | CleanYourTV、Aerial、Tigris | 只去掉"桌面上的"，不改变 App 内广告 |
| ④ 设备 | 禁用/卸载广告组件 | Air-TV `apply` | 会被静默回推；有些包禁用会卡开机 |

关键结论（对用户解释时很有用）：

> **我们做不到"零广告"，只能做到"少一个入口"。**
> 真正彻底的是 ①，但那要重写每个 App——SmartTube 只覆盖一个。

它的原文立场更直接：

> SmartTube does not have any code to display ads.

也就是说：不是"拦截"，是"不实现"。没有广告代码，自然也没有"给某频道放行广告"的开关。

## 3. 吸收了什么

### ① 签名指纹：sha256 不够

SmartTube 公开过一次供应链事故：开发环境被恶意软件感染、**公钥可能已泄露**，
作者只能要求所有用户重新下载新版本和新公钥。

教训非常具体：

```
sha256 只能证明"文件没变"，
不能证明"还是同一个开发者签的"。
上游被入侵后重新签名打包，sha256 是全新的值，看起来完全正常。
```

落地：新增 `airtv/sigcheck.py`
- 从 `dumpsys package` 的 `PackageSignatures{[hash]}` 取签名指纹（不需要 apksigner）
- 首次见到记录到 `.airtv/signatures.json`，之后每次比对
- **指纹变了就停止设 Home**，不当成"通过"
- 也能提前发现"上游换了密钥"——那意味着以后没法覆盖安装

`airtv sig --package <pkg> [--expect <fp>]` 可单独核对。

### ② 自更新的硬边界：电视端 App 也不能静默升级

它的 FAQ 明确写了一件事，直接约束我们的 v0.3「电视端自愈 App」：

> Can updates be installed automatically? **No, this is technically not possible.**
> 只有预装应用管理器（Google Play / Amazon AppStore）才有 `REQUEST_INSTALL_PACKAGES` 所需权限，
> 其他应用只能弹出安装提示。

所以未来那个自愈 App：
- 可以自动**检测**、自动**下载**、自动**清理**
- 但不能自动**安装自己的更新**，只能弹 `PackageInstaller` 会话让用户点确认
- root 可绕过，但 SmartTube 自己也"尚未实现"——不要把它当默认路径

### ③ 变体/渠道区分

它有 `beta` 与 `stable` 两个通道，并明确建议"满意当前版就别更"。
我们的 `launchers.json` 已有 `variant`（standard / guard / lite），
这次补的认知是：**变体不只是"功能差异"，也可能是"兼容性绕行"**
（例如 Tigris 的 Guard 不声明 HOME，专门绕 TCL 的签名校验）。

### ④ "不要从第三方站点下载"

它的警告比我们写得狠：应用商店/APK 站/博客上的包都是别人上传的。
对应我们的规则：**只从官方 Releases 取，强制 sha256，缺失就告警**。

## 4. 明确不吸收

| 项 | 原因 |
|---|---|
| 播放器内核 / UI / SponsorBlock | 与治理无关 |
| 自建更新分发（F-Droid + Releases） | 我们命令行工具走 PyPI/Git 即可 |
| 语音搜索桥接、投屏 | 属桌面/客户端层 |
| root 相关绕过 | 与"无 root、全程可逆"的项目前提冲突 |

## 5. 它印证的两个边界

| 它的限制 | 与我们实测一致的地方 |
|---|---|
| 2025-10 起新 FireTV 用 VegaOS，不再兼容 | 平台边界是硬的，不要承诺"全平台" |
| 小米中国版固件会拦 beta 安装 | 国产固件的额外限制确实存在，得给 stable 兜底 |
| 部分倍速掉帧、AV01 无硬解 | 低配设备的解码能力是真瓶颈，`--mode lite` 思路成立 |

## 6. 许可证

GPL 系。**只读文档与行为，不复制代码。** 本次没有引入任何 SmartTube 源码，
新增的 `sigcheck.py` 是独立实现（读 `dumpsys` 文本，与播放器无关）。
