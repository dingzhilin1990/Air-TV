# 功能矩阵与生态定位

调研时间：2026-11-11。星数为当时快照，会变动。

## 1. 参评项目

| 项目 | 定位 | 技术栈 | 许可 |
|---|---|---|---|
| [CleanYourTV](https://github.com/Gathin23/cleanyourtv) | 去臃肿 + 自研启动器 | Java + Python 工具链 | MIT |
| [Aerial TV](https://github.com/pengchujin/aerial-tv) | tvOS 风桌面 + 航拍/本地视频屏保 | Kotlin | MIT |
| [UAD](https://github.com/0x192/universal-android-debloater) | 通用 Android 去包 GUI | Rust | GPL-3.0 |
| [Free My TV](https://github.com/simbasjungles/free-my-tv) | 无广告主页，覆盖 webOS/Tizen | — | MIT |
| [TV Detox](https://github.com/Ansub/tv-detox) | AI 提示词驱动清理 | Prompt + Java | MIT |
| [TidyTV](https://github.com/jolan94/tidytv) | 手机端一键清理 | Kotlin | MIT |
| [couch-tv](https://github.com/Seagey/couch-tv) | 自定义主页 + 手机遥控 + AI 助手 | Python | MIT |
| **Air-TV** | **治理编排 + 守护 + 知识库** | Python（零依赖） | MIT |

## 2. 逐项能力对比

图例：✅ 完整　⚠️ 部分　❌ 无　🔗 通过集成

| # | 能力 | CleanYourTV | Aerial | UAD | FreeMyTV | TVDetox | TidyTV | **Air-TV** |
|---|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| 1 | 分品牌包清单 | ✅ 466 机型 | ❌ | ✅ | ❌ | ⚠️ AI 生成 | ✅ | ✅ |
| 2 | 包用途说明 | ✅ | ❌ | ✅ | ❌ | ⚠️ | ⚠️ | ✅ |
| 3 | 三色风险分级 | ⚠️ | ❌ | ✅ | ❌ | ❌ | ⚠️ | ✅ |
| 4 | 硬编码禁卸清单 | ⚠️ | ❌ | ✅ | ❌ | ❌ | ⚠️ | ✅ |
| 5 | 默认 dry-run | ❌ | ✅ | ✅ | ❌ | ⚠️ | ✅ | ✅ |
| 6 | 分批执行 | ⚠️ | ❌ | ✅ | ❌ | ✅ | ⚠️ | ✅ |
| 7 | 批间健康门禁 | ❌ | ⚠️ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 8 | 失败自动回滚该批 | ❌ | ❌ | ❌ | ❌ | ⚠️ | ⚠️ | ✅ |
| 9 | 快照 | ✅ | ⚠️ | ⚠️ | ✅ | ❌ | ✅ | ✅ |
| 10 | 两步还原（防副本崩溃） | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 11 | 启动健康检查 | ⚠️ | ✅ selftest | ❌ | ❌ | ❌ | ❌ | ✅ |
| 12 | 崩溃/ANR 检测 | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 13 | 配置漂移检测 | ⚠️ check.py | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 14 | **回推包检测** | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 15 | **回推自愈** | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 16 | **回推归因（谁装的）** | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 17 | 广告链路取证 | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 18 | DNS/hosts 方案导出 | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 19 | 该拦/禁拦域名区分 | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 20 | 干净启动器 | ✅ | ✅ | ❌ | ✅ | ✅ | ❌ | 🔗 |
| 21 | 航拍屏保 | ❌ | ✅ | ❌ | ❌ | ❌ | ❌ | 🔗 |
| 22 | 本地视频屏保 | ❌ | ✅ | ❌ | ❌ | ❌ | ❌ | 🔗 |
| 23 | 主题/壁纸 | ✅ 29 套 | ✅ | ❌ | ⚠️ | ❌ | ❌ | 🔗 |
| 24 | 多设备管理 | ⚠️ | ❌ | ✅ | ❌ | ❌ | ❌ | ✅ |
| 25 | 局域网发现 | ❌ | ❌ | ✅ | ❌ | ❌ | ⚠️ | ✅ |
| 26 | 机型知识库 | ✅ examples | ✅ docs/devices | ⚠️ | ❌ | ❌ | ✅ | ✅ |
| 27 | 中文优先 | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 28 | Agent 提示词 | ✅ | ✅ | ❌ | ⚠️ | ✅ | ❌ | ✅ |
| 29 | 手机端 | ✅ 社区版 | ❌ | ❌ | ❌ | ❌ | ✅ | ⏳ v0.3 |
| 30 | 零依赖运行 | ❌ | ✅ sh | ❌ | ❌ | ⚠️ | ❌ | ✅ |
| 31 | 插件/扩展机制 | ✅ addons | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ profile |
| 32 | 固件更新后复核 | ⚠️ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| 33 | **本机代理拦截 / 流量取证** | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |

## 3. 能力空白分析

把 32 项里"所有项目都是 ❌"的挑出来，就是真正的机会：

| 空白 | 为什么重要 | Air-TV 怎么解 |
|---|---|---|
| 回推检测（14） | 用户最大抱怨："清完几天又回来了" | manifest 期望态 + 定期 diff |
| 回推自愈（15） | 手艺人不可能天天手动重清 | `guard --heal` + 开机钩子 |
| 回推归因（16） | 不知道该怪谁，就没法根治 | 关联 logcat `PatchUpdate` / 下载域名 |
| 两步还原（10） | 还原本身会把电视搞崩 | 装回 + 删副本，固化进命令 |
| 批间门禁（7） | 一次卸 20 个，坏了不知道是哪个 | 每批 5 个 + verify |
| DNS 方案导出（18/19） | 设备侧无解时的唯一出路 | 生成 AdGuard/hosts/路由器规则 |
| **代理拦截/取证（33）** | 网关权限也拿不到时，最后一条不改系统的路 | `airtv proxy`，observe 模式先看清流量 |

**结论：Air-TV 不与任何现有项目正面竞争，而是补它们的运维层。**

## 4. 推荐组合用法

| 你的情况 | 推荐组合 |
|---|---|
| 只想快点干净 | CleanYourTV 一站式 |
| 想要 Apple TV 那种质感 | Aerial TV 换桌面，不管清理 |
| **想要长期稳定、不反复** | **CleanYourTV 的清单 + Aerial 的桌面 + Air-TV 的守护** |
| 只有手机 | TidyTV / Clean Your TV app |
| 电视是 LG/Samsung | Free My TV（ADB 工具够不着） |
| 老电视 1GB 内存 | TV Detox 的极简启动器 + Air-TV 精简清单 |

## 5. 与 CleanYourTV 的具体差异（最常被拿来比）

| 维度 | CleanYourTV | Air-TV |
|---|---|---|
| 交互 | 一键脚本 / AI 助手 | 先 scan→plan，再分批 apply |
| 安全性 | 依赖清单正确性 | 清单 + 门禁 + 自动回滚 |
| 失效后 | 用户自己发现 | `guard` 主动告警 |
| 覆盖 | Android/Google TV | 同上 + 国产电视回推链 |
| 扩展 | 改 Java / 加 addon | 加一个 JSON profile |
| 桌面 | 自带 | 集成 Aerial / CleanYourTV |

一句话：**CleanYourTV 是"清理工具"，Air-TV 是"清理之后的运维系统"。**

## 6. 默认动作之争：disable 还是 uninstall（2026-11-23 修订）

这是本轮调研最重要的一次自我修正。

| | `pm uninstall --user 0` | `pm disable-user --user 0` |
|---|---|---|
| 效果 | 对 user 0 卸载 | 包保留，标记禁用，不能启动 |
| 还原 | 需要系统 APK + **两步**（装回→删副本） | `pm enable`，一步 |
| 副作用 | 产生 `/data/app` 副本，缺 `oat/lib` 会崩溃循环 | 无副本 |
| Android 6 | 可用，但还原麻烦 | 可用 |
| 残留风险 | 装回后忘记删副本 = 崩溃循环 | 无 |

**结论**：`disable` 严格优于 `uninstall`，除了一种情况——包在被禁用后仍被别的服务拉起
（乐视的 `commonservice` 回推就是这种模式，但它回推的是"安装"，禁用状态会被覆盖，
所以最终靠网络层而不是卸载解决）。

Air-TV 从 v0.1 起默认 `uninstall`，是照着 UAD / CleanYourTV 的清单习惯写的，
但**没有照抄它们的执行方式**（CleanYourTV 恰恰是 `disable`）。这次已改为默认 `disable`：

```bash
airtv apply --plan p.json --yes                 # 默认 disable
airtv apply --plan p.json --action uninstall    # 需要时才用
```

CleanYourTV 的原话：

> **Disable, never uninstall.** `pm disable-user --user 0`, one package per shell call.

## 7. 供应链与收尾：两个只有我们做的维度

| 能力 | 说明 | 谁有 |
|---|---|---|
| 签名指纹钉定 | `dumpsys` 取 `PackageSignatures`，首次记录、之后比对；变了就停 | 仅 Air-TV |
| 残留检查 + 关 ADB | 代理/端口/无线调试一次性核查，代理没清就拒绝关 ADB | CleanYourTV（脚本级） |

签名这一项来自 SmartTube 的公开事故：开发环境被感染、公钥泄露，用户只能重装。
教训是 **sha256 证明不了"还是同一个人签的"**。

## 8. 儿童模式：与 PoHW / 题了个题 的定位差异

这两款是**内容管控**，不是设备治理，本来不在同一张表里。但需求真实存在
（PoHW 21 天 120★，0 未关闭 Issue），所以单独列一节说明我们的取舍。

| | PoHW | 题了个题 | Air-TV focus |
|---|---|---|---|
| 电视端 | 装 App（2.3MB） | 装 App | **不装** |
| 拦截方式 | 悬浮窗盖视频 | 悬浮窗/闯关 | `pm disable-user` 禁用应用 |
| 答题位置 | 电视遥控器 | 电视 | 手机浏览器 |
| 题库 | 内置 9544 题 | 50 题 + AI 出题 | 自建 JSONL（示例 24 题） |
| 时段/配额 | 有 | 有 | 有 |
| 需要电脑 | 否 | 否 | **是**（跑 `focus watch`） |
| 能否中途弹题 | 能 | 能 | **不能**，只能到点中断 |

一句话：**它俩是"电视里的监工"，我们是"电视外的规矩执行器"。**
优势是不用在电视上装东西、不碰权限、所有动作 `pm enable` 就能还原；
劣势是依赖电脑、做不到视频中途弹题。取舍写在 [`FOCUS.md`](FOCUS.md) 第 2 节。
