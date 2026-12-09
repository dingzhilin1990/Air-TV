# 更新日志

本项目遵循语义化版本：`MAJOR.MINOR.PATCH`。
`MINOR` 用于新增命令或改变默认行为，`PATCH` 用于修复。

## [0.6.6] — 2026-12-09

补 `restore` 的测试：这是"可逆"承诺的最后一环，之前只有 28%。

### 新增测试（+11）

- 快照：生成/落盘字段、镜像推送到 `/sdcard/.airtv`、镜像失败不影响本地产出
- 读取：`list_all` / `latest_path` / `load`；目录不存在、坏 JSON 都跳过不抛
- 预演：装回 / 启用 / 跳过 / 一致 四种状态各一条
- 恢复：只用 `pm enable`；启用失败如实上报；已装跳过；找不到系统 APK；
  装回成功后删 `/data/app` 副本；装回失败上报；`--only` 过滤；`dry-run` 不动设备

### 覆盖率

| 文件 | 之前 | 之后 |
|---|---|---|
| `airtv/apply.py` | 100% | 100% |
| `airtv/restore.py` | 28% | **100%** |
| 整体 | 65% | **73%** |

测试 133 → 150。下一块：`reskin.py` 35%。

## [0.6.5] — 2026-12-09

补 apply 回滚分支的测试，并首次量出覆盖率。

### 新增测试（+12）

- 回滚三条路：门禁失败→回滚→复验、复验仍坏→中止、连续 2 批失败→熔断
- 卸载回滚走"系统 APK 装回"，无 APK 时不硬装
- dry-run 计划带 `--yes` 才执行；非法 action 抛 ValueError
- 禁用/卸载的 skip 与 fail 分支；门禁通过时计数器归零
- 落盘成功写 `apply-*.json`；目录不可写时异常被吞掉、不影响执行结果

### 覆盖率

| 文件 | 之前 | 之后 |
|---|---|---|
| `airtv/apply.py` | 85% | **100%** |
| `airtv/restore.py` | 28% | 28%（下一块要补的） |

CI 增加"覆盖率报告"步骤：**只报不拦**——现在整体 65%，设阈值等于自欺。

测试 121 → 133。

## [0.6.4] — 2026-12-08

加 mypy 门禁，与 ruff 并列。

### 配置

`python_version=3.10`、`check_untyped_defs`、`no_implicit_optional`、
`warn_unused_ignores`、`warn_redundant_casts`；`airtv/vendor` 用 override 跳过。

### 首轮 37 → 0，其中 5 处是真问题

| 位置 | 问题 | 修法 |
|---|---|---|
| `cli.py:385` | `r["before"].items()`，返回值注解写窄了 | `ensure_rescue` 改 `Dict[str, Any]` |
| `adbguide.py:101` | 循环变量 `s` 与前面的字符串同名 | 改 `sp` |
| `adb.py:250` | `["-s", self.serial, ...]` 把 None 塞进列表 | 新增 `argv()` 统一拼参数（顺带去掉三处重复） |
| `focus.py` / `handover.py` | 结果字典被推断成 `Dict[str, object]` | 显式 `Dict[str, Any]` |
| `qr.py` | `ansi: bool = None` 违反 no_implicit_optional | 改 `Optional[bool]` |

## [0.6.3] — 2026-12-08

加 ruff 门禁，风格问题不再靠人肉查。

### 新增

- CI 加 `lint` job（ubuntu + Python 3.12，`ruff check .`）
- `[tool.ruff]`：`line-length=100`、`target-version=py310`、
  规则集 `E,F,W,I,B`，忽略 `E501`；**`airtv/vendor` 排除**（内联第三方不整改）
- `dev` 可选依赖：`pip install -e '.[dev]'`

### 首轮清理（47 → 0）

- 35 处 import 排序、4 处一行多 import、3 处未用 import（自动修复）
- 3 处 `l` 作变量名（E741）→ `line`
- 2 处 `raise` 未带 `from`（B904）→ 补上原始异常

测试 121 全绿，CLI 冒烟（version / reskin list / focus bank / dns export）通过。

## [0.6.2] — 2026-12-08

修一个**只有 pip 安装后才会炸**的打包问题：二维码库没进包。

### 修复

- `pyproject.toml` 的 `packages` 漏了 `airtv.vendor` → pip 装完 `import airtv.qr` 直接崩。
  补上，并用 wheel 实测：`airtv/vendor/qrcodegen.py` 已入包（39.6 KB），
  装到临时目录后 `qr.svg()` 正常输出
- 新增可选依赖 `air-tv[qr]`：装了就用 PyPI 版（便于跟进修复），
  不装则回退到内联版，**基础安装仍是零依赖**
- 顺带修 `[project.optional-dependencies]` 插错位置导致 `classifiers` 被并进依赖表、
  元数据生成失败的问题

### 为什么之前没发现

`python -m airtv` 跑的是源码目录，vendor 一直在那儿；只有 `pip install` 后
按 `packages` 列表收集文件时才会漏。测试 118 → 121（新增 3 条打包断言）。

## [0.6.1] — 2026-12-08

手机控制台支持**扫码进**，不用手输 token。

### 新增

- `airtv serve` 启动时在终端打印二维码（ANSI 白/黑底块，深色终端不会反相）
- `GET /qr.svg?t=…`：浏览器打开即扫码大图（需 token，403 拦截）
- `airtv/qr.py` + `airtv/vendor/qrcodegen.py`：内联 nayuki 的 MIT 实现（1.8.0），
  **不引 PyPI 依赖**，离线可用

### 为什么自己画二维码

手机系统相机扫的是"黑块白底"。终端若用字符块，深色主题下会变成"白块黑底"，
扫描器直接失效。所以终端输出用 ANSI 背景色，SVG 用于浏览器大图。

测试 113 → 118。

## [0.6.0] — 2026-12-08

新增**手机控制台**：同一 Wi-Fi，手机浏览器即用，不装 App。

### 为什么是网页不是 APK

手机要直连电视的 ADB，得自己实现 ADB 协议栈（RSA 握手 + 配对 + 传输）。
网页方案复用 PC 上已调好的 adb，iOS/安卓通吃，也不用签名分发。

### 新增

- `airtv serve`：`console.py`（ThreadingHTTPServer + token）
  - `GET /api/status`：设备、健康分、包分级计数、最近快照
  - `POST /api/verify` / `POST /api/snapshot` / `POST /api/restore`（必须 `confirm`）
  - token 走 URL 参数，错误一律 403；日志不记 token
- 界面沿用「深空蓝 · 玻璃冷光」，健康分用 conic-gradient 环，按钮最小 56px 触控高度
- `docs/console-preview.html`：内嵌 mock 的静态演示页（不连设备也能看）

测试 109 → 113。

## [0.5.1] — 2026-12-08

桌面支持**双皮肤**，菜单键切换。

- `applyTheme(light)` 一套结构两套 token：DARK（深空蓝玻璃）/ LIGHT（浅色玻璃）
- 遥控器 `KEYCODE_MENU` 切换，写入 `SharedPreferences("home")`，重启保持
- 背景、玻璃面板、焦点态、点阵、HUD 角线全部跟随主题
- 预览 `preview.html` 右下角加「切换深空 / 浅色」按钮，对应真机的菜单键

## [0.5.0] — 2026-12-08

桌面视觉对齐 **zhilinainovel** 的设计语言（深空蓝 · 玻璃冷光）。

### 变更

- 取 token 自 `zhilinainovel/src/ui/theme.py`：
  `--bg-0 #050D19` / `--bg-1 #08182B` / `--glass rgba(24,54,86,.55)` /
  `--hair rgba(126,182,246,.16)` / `--ink #EAF3FF` / `--seal #4FA8F5`
- 背景改为三层径向光晕 + 线性深海渐变 + 低对比点阵 + 四角 HUD 线（`Backdrop` 自绘）
- 时间改 **衬线 76sp**（写作工具的气质，不是仪表盘）
- 图标改为**玻璃面板**：渐变底 + 1px 冷光边 + 顶部内高光，不再压纯色块
- 焦点态：玻璃变亮 + 1px seal 描边 + 冷光投影
- 强调色收敛为单一 `#4FA8F5`

## [0.4.3] — 2026-12-08

桌面改「全蓝阶 + 科技感」。

- 图标底统一蓝系，只靠明度分档（`#3D93FF → #0A54B4`），不换色相
- 新增点阵背景（26dp，向右下渐隐）、四角 HUD 线、标题下 1dp 渐隐蓝线、日期前蓝色小方块
- 焦点改「白卡 + 2dp 蓝边 + 蓝色投影」
- 说明：真机图标来自各 App 自身（不能改色），蓝阶作用于背景、装饰线与焦点态

## [0.4.2] — 2026-12-08

桌面图标改为**矢量图形**，不再用汉字占位。

- 预览 `preview.html`：12 个图标全部换成内联 SVG（齿轮 / 盾牌 / 手提袋 / 胶片 / 播放 / 投屏 / 笑脸 / 手柄 / 文件夹 / 音符 / 日历 / 太阳），1.8px 白描边
- 应用图标 `ic_launcher.xml`：字母 "A" → **蓝底 + 投屏弧线**的图形标
- APK 内的应用图标仍由 `PackageManager` 取真实图标并裁圆角（从未用文字）

## [0.4.1] — 2026-12-08

桌面改版：深色 → **Flyme 明亮版**。

- 背景改为 `#EDF4FF → #FBFCFE → #FFFFFF` 渐变 + 右上淡蓝光晕
- 时间 72sp `sans-serif-thin`，正文墨色 `#12161C`、次要 `#7A8494`
- 图标 64dp / 圆角 18dp；焦点态改为**白卡片 + 2dp 蓝边（#0A84FF）+ 10dp 抬升**
- `preview.html` 同步为明亮版

## [0.4.0] — 2026-12-08

新增 **Air-TV 桌面**（`launcher/`，独立 APK 0.1.0），Flyme 风格。

### 新增

- `launcher/`：单 Activity 桌面 + `GuardService`（无障碍接管，给不能改默认桌面的机型）
- 构建不依赖 Gradle：`aapt2 → javac → d8 → zipalign → apksigner`，`bash launcher/build.sh`
- 设计：大时钟（64sp）、6 列圆角图标（56dp / r16，图标裁圆角而非贴方框）、
  深色渐变 + 淡光晕、焦点 1.08 缩放，无推荐位无广告
- `launcher/preview.html`：与代码同尺寸的设计预览

### 构建踩坑（已固化）

javac 21 + build-tools 34 的 d8 在内部类 / `Comparator` 实现上抛
`NullPointerException: String.length()`。解法：辅助类全部提为同文件顶层类，
并手写插入排序替代 `Comparator`。

### 状态

APK 构建通过、签名校验通过、manifest 含 `CATEGORY_HOME`；
**真机未安装**（电视离线），设计预览见 `launcher/preview.html`。

## [0.3.7] — 2026-12-08

横向研究 12 个电视桌面项目后，补上它们共同的空白：**Guard 授权要手动去电视菜单点**。

### 新增

- `guardperm.py`：用 adb 直接给 Guard 版桌面授权无障碍与通知监听
  （解析 `dumpsys package` 找服务组件 → 幂等写入 secure settings）。
  Android 6 也可用，不依赖 `cmd`
- `reskin` 支持 Guard 变体：无 `cmd` 的机型不再一刀切拒绝，
  而是放行 `--variant guard` 并在装完后自动授权
- 非 Guard 变体在无 `cmd` 机型上，报错直接给出 Guard 命令

### 文档

- 新增 `docs/knowledge/twelve-launchers-2026-12.md`：12 项目横向对照、
  三个卡点的行业解法、采纳/不采纳清单

测试 99 → 105。

## [0.3.6] — 2026-12-05

小米电视 4A 整体状态检查中发现：**该机没有 `cmd` 命令**（Android 6 MIUI 只有 `pm`）。

### 改进

- `reskin` 新增 `home_capable()` 预检：检测 `cmd` 是否可用，
  不可用则**在做任何改动前**中止并说明原因（此前会装完桌面才发现切不过去）
- 机型档案修正：屏保实际是 `com.xiaomi.tv.gallery`（相册屏保），不是 `com.mitv.screensaver`
- 记录该机不可用的能力：`set-home-activity`、`install-existing`

测试 96 → 99。

## [0.3.5] — 2026-12-05

小米电视 4A 完成"卸载 → 装回"闭环实测，修正 0.3.4 的结论。

### 实测结论

- `pm disable-user` / `disable` / `hide` 都被固件拒绝（不变）
- **但 `/system` 下的包可闭环清理**：`uninstall --user 0` → `pm install -r <系统APK>`
  → `pm uninstall`（清 update）。终点 `flags` / `versionCode` / 健康分与实验前逐字相同
- Android 6 没有 `install-existing`，恢复必须走系统 APK 重装
- 仅 `/data/app` 的包需先 `adb pull` 备份 APK，装回后为用户应用（签名相同、数据丢失）

### 文档

- 重写 `docs/knowledge/xiaomi-mitv4a-ansm0.md`：三步命令与每步输出、可逆边界表
- `profiles/xiaomi-mitv4a.json` 增加 `uninstall_reversible: true`

## [0.3.4] — 2026-12-05

小米电视 4A 真机：禁用被固件拒绝，把结论固化下来。

### 改进

- `apply` 识别 `attempt to change component state` 时给出**原因级**提示
  （MIUI 摘掉了 shell 的 `CHANGE_COMPONENT_ENABLED_STATE`；并提醒 `--action uninstall`
  在 Android 6 上无法用 `install-existing` 回滚）
- `profiles/xiaomi-mitv4a.json` 增加 `disable_blocked` 与 `device_note`
- 新增 `docs/knowledge/xiaomi-mitv4a-ansm0.md`（三条实测结论 + 为什么不做 uninstall）

### 实测

该机 `pm disable-user` / `pm disable` / `pm hide` 全部被 `SecurityException` 拒绝，
**未做任何改动**；健康分保持 85。测试 95 → 96。

## [0.3.3] — 2026-12-05

真机验证（小米电视 4A / Android 6.0.1）暴露的问题。

### 修复

- **截图判定失效**：小米固件在执行 `screencap -p` 前会往 stdout 打一行 `argc: 2`，
  我们只检查首 4 字节 `\x89PNG` → 判成 0 字节 → `verify` 误报"可能黑屏"。
  改为在输出里**查找 PNG 签名**再截取
- **网关"未识别"文案**：该机只有 on-link 路由、没有默认网关（静态 IP 没填网关），
  这不是识别失败。改为明确写"未配置默认路由"

### 真机结果

小米电视 4A（MiTV4-ANSM0 / Android 6.0.1 / 固件 22.10.20.3354）：
74 个包（🟢10 / 🟡36 / 🔴15 / ⛔13），健康分 70 → **85**（截图修复后）。

测试 92 → 95。

## [0.3.2] — 2026-12-02

把 0.3.1 的 reboot-verify 修复**验到底**，又挖出两处会掩盖错误的写法。

### 修复

- **重启复验忽略了等待结果**：`wait_for_device()` 返回 False（设备没回来）时，
  代码仍会去读 `boot_completed`，旧连接一答"1"就误判成功。现在必须等到了才检查
- **探测失败仍继续执行**：`reskin` 读不到设备信息时 `sdk=0` 还会往下走，
  前置检查会拿错误版本做结论。现在直接中止（此时尚未做任何改动）
- **兜底恢复静默失败**：`focus selftest` 的 `finally` 里 `except Exception: pass`，
  恢复失败也不留痕。改为打印手动恢复命令

### 新增护栏

- 静态测试：全仓 `adb.xxx()` 调用必须是 `Adb` 上真实存在的方法 ——
  0.3.0 的 `ensure_connected` 就是这类拼写错误，被 `except` 吞掉
- 重启复验三条路径：成功 / 设备不回来（限时退出不挂死）/ **假重启**（boot_completed=1
  但开机时长没重置，必须判失败）

测试 89 → 92。

## [0.3.1] — 2026-12-02

修 ADB 层的"报错不说人话"，外加一个从没成功过的功能。

### 新增 / 改进

- `adb devices -l` 的**原始状态**（`unauthorized` / `offline` / `no permissions`）不再被丢弃，
  每种状态给一句可执行提示（`parse_devices` / `describe_state`，纯函数可单测）
- 设备选择策略改为：指定 serial 就用它；没指定时**只有恰好一台在线**才自动选；
  多台则要求 `--serial` 并列出；一台没有则给三步排查
- `doctor` 显示每台设备的状态与建议，不再只列序列号
- `push` / `pull` 超时 60s → 300s（慢 Wi-Fi 推大 APK 不再假超时）

### 修复

- **`reskin --reboot-verify` 从未成功过**：代码调了不存在的 `adb.ensure_connected()`，
  异常被 `except Exception` 吞掉，永远判定"超时未见开机完成"。改用
  `wait_for_device()`（adb 原生 `wait-for-device`），并补回归测试

### 验证

测试 82 → **89**，新增：状态解析、三种失败文案、多设备拒绝、重启复验循环。

## [0.3.0] — 2026-12-01

项目更名为 **Air-TV**（原名 TVOps）。

### 破坏性变更

| 旧 | 新 |
|---|---|
| 仓库 `tvops` | `Air-TV` |
| 命令 `tvops ...` | `airtv ...` |
| pip 包 / 模块 `tvops` | `air-tv` / `import airtv` |
| 状态目录 `.tvops/` | `.airtv/` |
| 环境变量 `TVOPS_SERIAL` / `TVOPS_DATA` / `TVOPS_LAUNCHERS` | `AIRTV_` 前缀 |
| 内置机型 `profiles/*.json` | `airtv/data/profiles/*.json`（随包） |

**不提供 `tvops` 别名**：发布不足一小时、无外部用户，保留别名只会让文档和排障分叉。
需要用旧名的可检出 tag `v0.2.2`。

### 功能

无变化。19 个命令、82 项测试、行为与 0.2.2 一致，仅是命名。

## [0.2.2] — 2026-12-01

修复 0.2.1 没修干净的那件事。

### 根因

0.2.1 用 `isatty()` 决定要不要切编码。但 Windows 上 `> NUL` 重定向时，
NUL 是**字符设备**，`isatty()` 返回 `True`，守卫被跳过，仍然用 cp1252 写 emoji → 崩。
CI 的 `python -m airtv dns --export adguard > /dev/null` 正好踩中。

### 修复

- 不再猜"是不是控制台"，改成**探测当前编码能不能写出 `▶✅⛔`**：
  能写就不动（正常 UTF-8 终端零副作用），不能写才切 UTF-8；
  连 `reconfigure` 都不支持时退到 `errors="replace"`，保证永不抛异常
- 新增回归测试：用假 stream 验证"只切写不出 emoji 的那一个，不动 UTF-8 流"

### 验证

`PYTHONIOENCODING=cp1252` 下分别重定向到 NUL / 普通文件，`dns`、`reskin list`、
81 项测试全部通过。

## [0.2.1] — 2026-12-01

> ⚠️ 该版本的修复不完整（依赖 `isatty()`），Windows CI 仍红。请用 0.2.2。


修复第一次跑 CI 暴露的两个发布问题。

### 修复

- **Windows 下输出 emoji 崩溃**：管道/重定向时默认编码是 cp936/cp1252，
  打印 `▶ ✅ ⛔` 会抛 `UnicodeEncodeError`。0.2.0 只在 CLI 入口加了守卫，
  库调用和测试没保护。改为在包导入时把**非交互**输出切到 UTF-8（`errors="replace"`），
  覆盖 CLI / 库 / 测试三条入口
- **CI 矩阵去掉 3.9**：ubuntu 26.04 没有 Python 3.9 预编译包导致 setup-python 失败。
  `requires-python` 同步改为 `>=3.10`

### 验证

本地用 `PYTHONIOENCODING=cp1252 python tests/test_smoke.py` 复现失败，
修复后 81 项全绿；CI 的打包作业（wheel → 干净 venv → 任意目录运行）在 0.2.0 已通过。

## [0.2.0] — 2026-12-01

首个可公开的版本。相对 0.1.0 的变化较大，按"能力"归类。

### 新增命令

- `reskin`：装桌面 → 核对签名 → 设 Home → 三层验收 → 失败回滚；
  检测 CVTE 板卡、`setupwraith` 持有 Wi-Fi、创维/酷开/TCL/小米的 HOME 限制
- `sig`：签名指纹核对（从 `dumpsys` 取 `PackageSignatures`，首次记录、之后比对）
- `handover`：收尾检查（代理/ADB/网络端口），代理未清时拒绝关 ADB
- `install`：通用 APK 安装，失败码翻译成动作
- `focus`：儿童模式（时段 + 每日配额 + 答题解锁 + 手机答题页 + 真机自检）
- `adb-guide`：开发者选项被隐藏时的 9 条路径 + 分品牌步骤
- `doctor --ensure-adb`：清理前确认救援通道

### 行为变更（重要）

- **`apply` 默认改为 `disable`**（`pm disable-user`），回滚是 `pm enable` 一步；
  `--action uninstall` 降为可选。原因见 `docs/SAFETY.md` 第 1、4 节
- `restore` 识别"包还在但被禁用"的状态，走 `pm enable`，不再误判为"已安装，跳过"
- `risk` 补齐硬禁清单：`permissioncontroller`、`android.ext.*`、
  `com.google.android.overlay.modules.*`、工厂包、CVTE 原厂桌面

### 安全

- 硬禁清单在 `apply` 内做纵深防御：即使计划文件被改坏也拒绝执行
- `focus` 的 `targets` 双重校验（策略校验 + 执行前 `_refuse`）
- 手机答题页：随机 token、Host 校验、只绑局域网、POST 限长
- 非交互输出强制 UTF-8，避免 Windows 重定向时 emoji 抛 `UnicodeEncodeError`

### 打包与分发

- 新增 `pyproject.toml` + `MANIFEST.in`：`pip install .` / `pipx install` 可用，
  生成 `airtv` 命令；已在一台干净 venv 里装过并验证 `--version` / `reskin list` / `focus bank`
- 机型档案从仓库根 `profiles/` 移入包内 `airtv/data/profiles/`，随 wheel 分发
- 新增 `airtv/paths.py` 统一定位数据：支持 `letv-f55`、`letv-f55.json`、
  `profiles/letv-f55.json` 三种写法，旧文档不用改
- 可用 `AIRTV_DATA` / `AIRTV_LAUNCHERS` 覆盖数据目录，放自己的机型库

### 文档

- 新增 `docs/FOCUS.md`、`docs/ADB-ENABLE.md`、`docs/ONBOARDING.md`、`docs/VERIFICATION.md`
- 新增 `docs/knowledge/`：回推对抗、广告链路、代理实测、乐视 F55、
  CleanYourTV / SmartTube / PoHW / Quiet TV 调研、HOME 接管三种解法
- 明确"验证范围"：哪些真机测过、哪些没有（`docs/VERIFICATION.md`）

### 已知限制

- 未提供 pip/pipx 安装包；需 clone 后在目录内 `python -m airtv`
- 真机验证不完整：`apply`、`install`、`focus`、`handover --close-adb` 均未在真机跑全链路
- 无 root 时设备侧无法根治开机广告（能力边界，见 `docs/knowledge/push-back.md`）

## [0.1.0] — 2026-11-11

初始版本：`discover` / `connect` / `probe` / `scan` / `plan` / `apply` / `verify` /
`snapshot` / `restore` / `guard` / `dns` / `proxy` / `doctor`，以及三个机型 profile。
