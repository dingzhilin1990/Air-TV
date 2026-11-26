# 路线图

> 架构层面的调整见 [`REFACTOR-PLAN.md`](REFACTOR-PLAN.md)：适配器层、工作流抽取、
> 模块边界与分阶段实施（P0–P3，约 4 天）。本文只列产品功能节奏。

## v0.1 — MVP：能扫、能计划、能安全执行（当前）

**目标**：一台电视，从连接到验证跑通闭环，任何一步失败都能还原。

交付：

- [x] `discover` / `connect` / `probe` — 设备发现与指纹
- [x] `scan` — 包清单 + 三色分级 + 禁卸规则
- [x] `plan` — 生成 JSON 计划，默认 dry-run
- [x] `apply` — 分批执行 + 批间健康门禁 + 失败回滚该批
- [x] `verify` — 启动/桌面/崩溃/截图四类检查，0-100 打分
- [x] `snapshot` / `restore` — 快照 + 两步还原
- [x] `guard` — 期望态 vs 实际态 diff
- [x] `dns` — AdGuard / hosts / router 三种导出
- [x] 3 个 profile：`letv-f55` / `xiaomi-mitv4a` / `generic-androidtv`

验收标准：

1. 在任意 Android TV 上 `scan → plan` 不改动设备
2. `apply --batch 5` 中途拔网线，重连后能续跑或回滚
3. 卸错一个 yellow 包后 `restore --last` 能恢复且不产生崩溃副本
4. `verify` 对"卡开机动画"和"正常桌面"两种状态判断正确

## v0.2 — 守护与归因

- [x] `proxy serve/apply/revert` 本机代理拦截与流量取证
- [ ] `proxy --guard`：apply 后自动挂守护，检测到代理进程异常立即 revert
- [ ] 代理规则热更新（域名轮换时不用重启进程）
- [ ] `guard --watch` 常驻轮询（默认 10 分钟）
- [ ] 回推归因：把 `pm path` 变化关联到 logcat 的下载/安装记录
- [ ] 回推链图谱：输出"谁 → 从哪 → 装了什么 → 什么时间"
- [ ] `apply --resume` 断点续跑
- [ ] `diff` 两台同型号电视的配置差异
- [ ] 固件更新后自动复核（`verify --after-ota`）

## v0.2.1 — 儿童模式（2026-11-26 已落地）

- [x] `focus`：时段 + 每日配额 + 答题解锁，纯 ADB，不装 TV 端 App
- [x] 手机答题页（局域网 HTTP，token + Host 校验）
- [x] 每日解锁次数上限（防无限刷题）
- [x] 自建题库格式 + 校验命令
- [ ] `focus watch` 开机自启（Windows 计划任务 / systemd 单元模板）
- [ ] 多孩子档案（同屏切换用不同年级与配额）
- [ ] 周报：本周观看时长、答题通过率、解锁次数

## v0.3 — 多端

- [ ] **电视端自愈 App（最高优先）**：在电视内部 `adb connect 127.0.0.1:5555`，
      开机后自查包是否被静默装回、自动重清、必要时回退。
      这是把 `guard` 从"需要电脑常开"变成"电视自己管自己"的唯一路径。
      思路来自 [free-my-tv](https://github.com/simbasjungles/free-my-tv) 的"TV 内自连 ADB"。
      **前置约束（来自 PoHW 的实测踩坑，见 [knowledge/pohw-notes.md](knowledge/pohw-notes.md) 第 3 节）**：
      - 权限会被撤销：海信 VIDAA / TCL 部分型号重启后撤销悬浮窗授权 → **每次开机必须复检**
      - 后台会被杀 → 自愈动作必须**幂等**，状态落盘，重启后再跑结果一致
      - 没有强制暂停第三方 App 的公开 API → 涉及别人的 App 只能"尽力而为"，不承诺
      - 验收标准必须是 **L3 持久**（重启后仍生效 + 被杀后自恢复），不是"装上了能跑"
- [ ] 手机端（Android）：扫码连接 + 一键 apply + 通知告警
- [ ] 单文件发布：`tvops.pyz`，双击即用
- [ ] Agent 提示词包：给 WorkBuddy / Claude Code / Codex 的标准流程
- [ ] Telegram / 企业微信告警（guard 发现回推时推送）

## v0.4 — 集成层

- [ ] `reskin --launcher aerial|cleanyourtv|freemytv`
- [ ] `screensaver --source aerial|local|photos`
- [ ] 主题推送（复用 CleanYourTV `theme.sh` 的 config.json 契约）
- [ ] 视频屏保本地导入（参考 Aerial `SCREENSAVER_VIDEOS.md` 的分片上传与容量校验）

## v1.0 — 知识库与社区

- [ ] 机型档案 50+，每份含"禁卸项 / 回推链 / DNS 建议"
- [ ] 社区贡献流程：`tvops scan --export` 直接生成可提交的 profile
- [ ] Profile 校验 CI：禁卸包不得出现在 green
- [ ] 事故库：每类失败附复现步骤与修复命令

## 不做的事

| 不做 | 原因 |
|---|---|
| 自研启动器 | Aerial / CleanYourTV 已经很好，重造是浪费 |
| 内置厂商 APK | 版权与合规风险 |
| 一键 root / 刷机 | 风险不可控，与"可逆"原则冲突 |
| 绕过 DRM / 锁 | 越界 |
| 云端收集设备数据 | 隐私 |

## 里程碑判据

v0.1 能否发布，只看一条：**在一台"卸错就卡开机"的国产电视上，能否 10 分钟内救回来。**
乐视 F55 是现成的试金石。
