# Android TV 开源生态地图（2026-11）

来源：两篇公众号调研文章 + 各自仓库核实。星数为 2026-11-23 快照。

---

## 1. 全景表

| 项目 | 星 | 层 | 一句话 | 与我们的关系 |
|---|---|---|---|---|
| [CleanYourTV](https://github.com/Gathin23/cleanyourtv) | 56K | 清理+桌面 | 466 机型包清单 + 572KB 启动器 + 30 插件 | 包清单方法论来源 |
| [Aerial TV](https://github.com/pengchujin/aerial-tv) | 11.8K | 桌面 | tvOS 风格 + Apple 航拍屏保 + 本地视频屏保 | 桌面接管参考 |
| [UAD](https://github.com/0x192/universal-android-debloater) | 20K | 清理 | Rust GUI，社区分级清单 | 三色分级来源 |
| [Free My TV](https://github.com/simbasjungles/free-my-tv) | 6.3K | 桌面 | 跨 Android/LG/Samsung，**TV 内自连 ADB** | Watchdog + 保护列表 |
| [MarcoTV](https://github.com/Pilipala9919/MarcoTV) | 53 | 桌面 | Java，备份预览 + 诊断导出 | 恢复预览 + 验证范围 |
| [Tigris](https://github.com/lesnolie/Tigris) | 681 | 桌面 | tvOS 27 风格，Liquid Glass，**AGENTS.md 规范** | Agent 协议范本 |
| [tvhome-zh](https://github.com/mclhm8182/tvhome-zh) | 341 | 桌面 | CleanYourTV 中文预编译版，**373KB 免编译** | 免编译分发思路 |
| [weatherglass-tv](https://github.com/faizaldjoo/weatherglass-tv) | 49 | 桌面 | Free My TV 改装，天空跟随真实天气 | 无（纯视觉） |
| [tv-detox](https://github.com/Ansub/tv-detox) | 1.7K | 清理 | AI 提示词驱动 + 极简启动器 | 无（AI 路径） |
| [android-tv-developer-enabler](https://github.com/BuddhaYi/android-tv-developer-enabler) | — | 通道 | 12KB APK，**9 种**打开开发者选项 | ✅ 已吸收 |
| [z7x-adb](https://github.com/code-ant/z7x-adb) | — | 通道 | 极米系列，属性开网络 ADB | ✅ 已吸收 |
| **Air-TV** | — | **运维** | 计划 / 验证 / 守护 / 回滚 / 取证 | — |

---

## 2. 三个结构性发现

### 2.1 生态只有三层，运维层是空的

```
通道层  怎么把 ADB 打开          ← android-tv-developer-enabler, z7x-adb
清理层  怎么把包关掉             ← CleanYourTV, UAD, tv-detox
桌面层  怎么把界面换掉           ← Aerial, Tigris, tvhome-zh, Free My TV, MarcoTV, weatherglass
─────────────────────────────────────────────
运维层  怎么保证长期不出事        ← 只有 Air-TV
```

11 个项目里 9 个在桌面层。这不是巧合——**做桌面有视觉冲击，容易传播；做运维没有**。
但也意味着运维层的问题（回推、变砖、漂移）几乎没人系统解决。

### 2.2 Agent 安装已成标配，但规范参差

| 项目 | Agent 文件 | 完整度 |
|---|---|---|
| Tigris | `AGENTS.md` | ★★★★★ 最完整 |
| Aerial | `agent.md` | ★★★★ |
| CleanYourTV | `PROMPT.md` | ★★★ |
| Free My TV | README 内嵌提示词 | ★★★ |
| tv-detox | Prompt 为核心 | ★★★ |
| tvhome-zh | 无 | — |

**Tigris 的 AGENTS.md 是标杆**，它把"给 Agent 的约束"写成了协议：

- "请先完整阅读安装说明，再在我的电脑上亲自运行命令，**不要只把步骤告诉我**"
- "不要未经确认重启、待机、关机、卸载旧版、清空配置或停用原厂桌面"
- "签名不匹配时先寻找原签名密钥，**不要自动卸载**"
- "**没有实际测过的项目不要写成通过**"
- "最后把命令的原始输出贴给我"

这五条已经吸收进我们的 `docs/agent.md`。

### 2.3 中文生态在爆发，但都在做同一件事

`Aerial 11.8K` / `tvhome-zh 341` / `CleanYourTV 56K` —— 中文项目的共同点：
**先把"换桌面"做透，再去广告靠禁用包**。

结果是：用户装完桌面很爽，过几天广告又回来了（厂商静默回推），没人管。
这正是我们踩过的坑，也是 Air-TV 存在的理由。

---

## 3. 各项目最值得学的一点

| 项目 | 最值得学 |
|---|---|
| CleanYourTV | 分机型包清单的组织方式（`examples/<brand-model>/debloat.txt`） |
| Aerial | 机型笔记（`docs/devices/*.md`）——每台电视一个文件，记录限制与解法 |
| UAD | 社区分级：Recommended / Advanced / Expert / Unsafe |
| Free My TV | **TV 内自连 `127.0.0.1:5555`**，摆脱电脑依赖 |
| MarcoTV | **恢复前预览** + 诊断报告导出 + 验证范围标注 |
| Tigris | **AGENTS.md 协议** + Guard 版（不声明 HOME，规避签名校验） |
| tvhome-zh | 373KB 免编译分发 + 明确列出"我没有上游的什么" |
| weatherglass | 低配模式（1GB 内存专门做 Lite 主题） |
| android-tv-developer-enabler | 把"入口被藏"拆成 9 条可枚举路径 |
| z7x-adb | 承认边界："未验证的型号标 ⏳，不宣称支持" |

---

## 4. 我们的取舍

**吸收**（已落地）：
- 三色分级 ← UAD
- 恢复预览、诊断报告、验证范围 ← MarcoTV
- Watchdog 熔断、保护列表、快照双写 ← Free My TV
- 9 种开发选项路径、救援通道 ← developer-enabler / z7x-adb
- Agent 协议 ← Tigris

**不吸收**：
- 桌面 UI / 屏保 / 天气 / 内容聚合 —— 全是桌面层的事，做了就是第 12 个桌面项目
- 重造 ADB 客户端（Java 版）—— 我们已有 Python 版
- 自研启动器 —— 集成现有项目即可

**仍缺**（记入路线图）：
- TV 内自愈 App（`127.0.0.1:5555`）
- 手机端（扫码 + 端上确认）
- profile / 规则热更新 + 校验

---

## 5. 一句话总结

> 桌面层已经很卷了，运维层还没人做。
> Air-TV 的机会不在"更好看"，而在"三年后电视还在正常用"。
