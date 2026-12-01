# Focus 儿童模式：限时 + 答题解锁

> 目标：把"看电视要先做完事"这条家规变成自动执行，而不是靠吼。
> 形态：**纯 ADB + 手机网页**，不装任何电视端 App，不 root，全程可逆。

## 1. 它怎么工作

```
到点/额度用尽  →  禁用娱乐 App（pm disable-user）  →  视频中断，回到桌面
孩子要接着看   →  手机打开网页答 3 道题           →  答对 2 道 → pm enable，放行 20 分钟
20 分钟到      →  再次禁用                        →  回到第一步
```

三条判定，按优先级：

| 优先级 | 条件 | 结果 |
|---|---|---|
| 1 | 还在答题放行期内 | 放行，**不扣配额**（答题换的是额外时间） |
| 2 | 不在允许时段 | 按 `outside_window`：`allow` 不限制也不计时；`block` 直接限制 |
| 3 | 今日配额用完 | 限制，提示可答题（还剩 N 次） |

每日解锁有上限（默认 3 次），防止"无限刷题换时间"。

## 2. 与 PoHW 的差异（先把丑话说完）

| | PoHW | Air-TV Focus |
|---|---|---|
| 电视端 | 装一个 2.3MB App | **不装** |
| 拦截方式 | 悬浮窗盖在视频上弹题 | 直接禁用 App，**视频会被中断** |
| 答题位置 | 电视遥控器 | 手机浏览器（同一 Wi-Fi） |
| 题库 | 内置 9544 题 | 自建，示例 24 题 |
| 依赖 | 只需电视 | **需要一台电脑常开**（跑 `focus watch`） |
| 能否中途弹题 | 能 | **不能**，只能到点踢出 |

**做不到的三件事，别当成 bug：**

1. **不能暂停视频再弹题**——安卓没有强制暂停第三方播放器的公开 API（PoHW 也只能"尽力而为"）。
2. **不能防止孩子手动卸载/强制停止**——这本质是"把规矩自动化"，不是监狱门禁。
3. **不能脱离电脑**——`watch` 跑在电脑上。要脱离，得做电视端 App（见第 8 节）。

## 3. 快速开始

```bash
# 1. 连上电视，生成策略（会自动扫出疑似娱乐应用）
python -m airtv connect 192.168.1.20
python -m airtv focus init --grade 3

# 2. 看一眼判定是否符合预期
python -m airtv focus status

# 3. 手动试一次上锁（随时可恢复）
python -m airtv focus lock --yes
python -m airtv focus reset --yes

# 4. 起答题页，手机在同一 Wi-Fi 打开打印出来的网址
python -m airtv focus serve

# 5. 另开一个窗口，起守护（到点自动上锁）
python -m airtv focus watch --interval 30
```

`focus init` 会：扫出疑似娱乐包 → 生成 `.airtv/focus.json` → 让你设 4 位以上家长密码
（PBKDF2-SHA256 + 随机盐，20 万次迭代）。

**安装完必须先核对 `targets`**：自动识别只是关键词匹配，误判/漏判都要人工改。

## 4. 命令

| 命令 | 作用 |
|---|---|
| `focus init --grade N` | 生成策略（扫设备、设密码） |
| `focus status` | 阶段、剩余时长、是否在时段、下次时段 |
| `focus lock --yes` | 立即上锁（家长用） |
| `focus unlock` | 终端答题，通过即放行 |
| `focus serve` | 手机答题页（带 token，仅局域网） |
| `focus watch` | 常驻：计时、到点上锁、放行到期再上锁 |
| `focus reset --yes` | 恢复全部被禁用的应用并清零今日状态 |
| `focus selftest --yes` | **真机自检**：禁用 → 复读 → 查系统 → 恢复（只动一个包） |
| `focus bank` | 校验题库格式 |
| `focus password` | 改家长密码 |

## 5. 策略字段

```json
{
  "child": { "name": "", "grade": 3 },
  "windows": [
    { "days": ["mon","tue","wed","thu","fri"], "start": "16:00", "end": "22:00" },
    { "days": ["sat","sun"], "start": "09:00", "end": "21:00" }
  ],
  "daily_budget_minutes": 60,
  "unlock_minutes": 20,
  "max_unlocks_per_day": 3,
  "quiz": { "questions": 3, "pass_ratio": 0.6, "bank": "profiles/focus-bank.sample.jsonl" },
  "targets": ["com.example.video.one"],
  "always_allow": ["com.android.settings", "com.android.tv.settings", "com.android.systemui"],
  "outside_window": "allow"
}
```

| 字段 | 说明 |
|---|---|
| `windows` | 允许时段，支持跨零点（`22:00`–`01:00`）。不在时段内按 `outside_window` 处理 |
| `daily_budget_minutes` | 时段内累计可看分钟数 |
| `unlock_minutes` | 每次答题换来的额外分钟数 |
| `max_unlocks_per_day` | 每日解锁次数上限（防无限刷题） |
| `quiz.questions` / `pass_ratio` | 抽几题、答对多少比例算过 |
| `targets` | 要限制的包。**不能放系统包、桌面、白名单里的包**（校验会拦） |
| `always_allow` | 永不限制 |
| `password_hash` | 由 `focus init` / `focus password` 生成，不要手写 |

## 6. 自建题库

格式 JSONL，每行一题（示例见 `profiles/focus-bank.sample.jsonl`，24 题全部自写）：

```json
{"id":"m3-001","grade":3,"subject":"math","q":"48 ÷ 6 = ?","options":["6","7","8","9"],"answer":2,"explain":"48÷6=8"}
```

- `answer` 是 `options` 的 **0 基下标**
- `grade` 1–6，抽题只会抽 ≤ 孩子年级的
- `id` 必须唯一
- 改完跑 `python -m airtv focus bank` 校验

> 我们没有内置大题库，这是有意的：题库内容有版权，而且"自家出的题"才有针对性。
> 想批量加题，写个脚本生成 JSONL 即可。

## 7. 安全模型

| 风险 | 处理 |
|---|---|
| 误把系统包禁了 | `validate_policy` + `_refuse` 双重拦截：硬禁清单、禁卸前缀、桌面、白名单 |
| 孩子关掉守护 | 守护跑在电脑上；电视侧没有可点的开关 |
| 手机页被乱用 | 每进程随机 token、校验 Host（防 DNS rebinding）、只绑定局域网网卡 |
| 家长忘了密码 | `focus reset --yes` 直接恢复（不需要密码，需要在电脑前操作） |
| 无限刷题 | `max_unlocks_per_day` 上限 |
| 忘记恢复就拔电脑 | 被禁用的包**不会自动恢复**；跑一次 `focus reset` 或 `pm enable` |

> `focus reset` 故意不需要密码：防止"密码忘了，电视变砖"。
> 它的代价是"谁摸到电脑谁就能解"，这一点请自己权衡。

## 8. 为什么不做电视端 App

试过评估，结论是不做，理由是三条硬约束（见 [`knowledge/pohw-notes.md`](knowledge/pohw-notes.md)）：

1. 悬浮窗权限会在部分品牌重启后被撤销（海信 VIDAA、TCL 部分型号）
2. 后台会被 ROM 杀，需要自启动/电池优化白名单
3. 无法强制暂停第三方播放器，只能"尽力而为"

而且我们**没有 Android 构建链**（无 aapt2/d8），装上去也无法验证。
所以 v0.1 走"电脑 + 手机网页"，把不可靠的部分留在我们能把控的地方。
未来若做 TV 端 App，验收标准必须是：重启后仍生效、被杀后自恢复。

**2026-11-26 决策（已确认）**：采用方案 A —— 保持"电脑 + 手机网页"，不做 TV 端 App。
先决条件是 `focus selftest --yes` 在真机上通过（尤其是第 ③ 步"系统还正常"）。
若将来重启该议题，先看这条前提是否已变（有无构建链、有无真机验证手段）。

## 9. 验收清单

### 9.1 先跑自检（推荐的第一步）

```bash
python -m airtv focus selftest --yes
```

它会挑一个 target，执行下面五步并逐条给结论，**无论成败都会恢复**：

```
① 下发禁用      pm disable-user --user 0 <pkg>   期望 new state: disabled-user
② 复读生效      pm list packages -d              期望包含该包
③ 系统还正常    boot_completed=1 且 mCurrentFocus 有值
④ 下发恢复      pm enable <pkg>                  期望 new state: enabled
⑤ 复读恢复      pm list packages -d              期望不含该包
```

第 ③ 步是重点：**如果禁用娱乐 App 会让桌面异常，这条路就不能用**，得立刻停。

### 9.2 手工三层验收

```
L1 执行  → focus lock 后 pm list packages -d 能看到 targets
L2 生效  → 电视上点娱乐 App 打不开，桌面和其它应用正常
L3 持久  → 关掉电脑 1 小时后再开，状态文件和实际禁用状态一致
回滚     → focus reset 后所有目标应用能正常打开
```

**L3 是重点**：`focus watch` 停了之后，禁用状态不会自动解除——这是设计，不是故障。
