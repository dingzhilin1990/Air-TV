# Air-TV — Android TV 治理控制台

[![CI](https://github.com/dingzhilin1990/Air-TV/actions/workflows/ci.yml/badge.svg)](https://github.com/dingzhilin1990/Air-TV/actions/workflows/ci.yml) [![PyPI](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/dingzhilin1990/Air-TV) [![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

> 把「去广告 / 去臃肿 / 换桌面 / 屏保美化」串成一条可计划、可验证、可回滚、可自愈的流水线。
> **不 root、不刷机、不删系统文件**，所有变更都能一键还原。

---

## 一、为什么要做这个项目

2026 年 10 月的开源电视清理浪潮里，已经有一批很成熟的项目：

| 项目 | ★ | 强项 | 明显缺口 |
|---|---|---|---|
| [CleanYourTV](https://github.com/Gathin23/cleanyourtv) | 56K | 466 机型包清单、自研 572KB 启动器、30+ 插件 | 只 `pm disable-user`，**不管包被厂商静默装回** |
| [Aerial TV](https://github.com/pengchujin/aerial-tv) | 7.4K | tvOS 风格桌面、航拍屏保、无障碍接管主页键 | **只是启动器**，不处理后台臃肿与广告链路 |
| [UAD](https://github.com/0x192/universal-android-debloater) | 20K | Rust GUI、社区分级清单 | 面向手机/通用设备，无电视场景编排 |
| [Free My TV](https://github.com/simbasjungles/free-my-tv) | 6.3K | 覆盖 LG webOS / Samsung Tizen | 以换主页为主，清理深度有限 |
| [TV Detox](https://github.com/Ansub/tv-detox) | 1.7K | AI 提示词驱动，适配陌生机型 | 依赖 AI 订阅，无验证/守护 |
| [TidyTV](https://github.com/jolan94/tidytv) | — | 纯手机端操作 | 无 PC 侧能力，无知识库 |

**它们共同缺三件事**，而这三件事恰好是实战里最容易翻车的地方：

1. **厂商会把删掉的包装回来。** 我们在乐视 F55 上实测：`com.stv.commonservice` 在开机约 3 分钟后
   从 `g3.letv.com` 静默下载 `AdManager-v106.0.76` 装进 `/data/app`，把 `pm uninstall --user 0`
   的状态直接覆盖。没有项目检测这件事，用户只会觉得"清完过几天又回来了"。
2. **没人做健康检查。** 卸错一个系统服务，电视就卡在开机动画。现有工具都是"执行完就退出"，
   不验证系统还能不能起来。
3. **清理和美化是割裂的。** 用户要装两个项目、跑两套流程，还不知道先装桌面还是先卸包。

TIOps 就是补这三块：**不重写启动器，把现有优秀项目编排起来，并加上守护与验证。**

---

## 二、五个核心差异

### 1. 🛡 Guard — 回推对抗（现有项目都没有）

```
airtv guard --watch        # 持续监控，包被装回立刻发现
airtv guard --heal         # 自动重清 + 记录审计日志
airtv guard --boot-hook    # 开机自愈（配合手机端/路由器脚本）
```

- 记录"清理后的期望状态"（manifest），定期比对实际状态
- 发现 `UPDATED_SYSTEM_APP` 回推 → 定位来源包 → 按策略重清或告警
- 输出**回推链图谱**：谁下载的、从哪个域名、什么时间窗

### 2. 🩺 Verify — 健康检查与自动回滚（防变砖）

```
airtv verify               # 启动完成度 / 桌面进程 / 焦点 / 崩溃 / 网络
airtv apply --batch 5      # 每批 5 个包，批后自动 verify，失败即刻回滚该批
```

判据来自真实事故：`sys.boot_completed`、`init.svc.bootanim`、桌面进程、`FATAL EXCEPTION` 计数。
**任何一批不过 → 自动回滚该批，绝不让电视留在半死状态。**

### 3. 🧭 Plan — 先出计划再动手（默认 dry-run）

```
airtv scan                  # 包清单 + 三色风险分级
airtv plan --profile letv-f55
```

计划里每个包都带：用途、风险等级、依赖的其它包、回滚命令、**禁止卸载原因**。
危险项（如厂商守护服务）直接标红并锁定，必须 `--force` 二次确认。

### 4. 🌐 DNS — 设备侧治不了就换层（知识变现）

无 root 时，有些广告（尤其静默回推）设备侧无解。Air-TV 不硬刚，直接产出**网关侧阻断方案**：

```
airtv dns --export adguard    # AdGuard Home 规则
airtv dns --export hosts      # hosts 格式
airtv dns --export router     # 通用路由器域名黑名单
```

并且区分**该拦**与**绝不能拦**（例如 `api-oeco-itv.cp21.ott.cibntv.net` 是业务主接口，
拦了整个桌面会异常）——这些边界来自实战，不是猜的。

### 5. 🛰 Proxy — 网关动不了时，在本机拦（2026-11-11 新增）

设备无 root 时，`iptables` / `ndc` / 改 DNS 全被拒。唯一不改系统的办法：**让电视走本机代理**。

```bash
airtv proxy serve --mode observe --port 8889   # 先取证：看清电视在请求什么
airtv proxy apply --host-ip <pc-ip>      # 让电视走代理
airtv proxy revert                             # 用完立刻清（否则电视断网）
```

实测能拦住 `stargazer`（推广位）、`dc`（上报）、`ark`（VAST 广告请求），
并发现 `g3.letv.com` **根本不是**真实的 APK 下载通道 —— 真实通道是
`upgrade-hdtv.cp21.ott.cibntv.net` 和 IP 直连 `42.81.254.79`。

完整实测数据见 [`docs/knowledge/proxy-field-test.md`](docs/knowledge/proxy-field-test.md)。

> ⚠️ 代理依赖电脑常开，代理挂了电视会断网。这是"取证工具"和"短期减广告"，
> 不是长期方案。长期方案只有一个：换桌面 + 网关拦截。

---

## 三、功能全景

| 能力 | CleanYourTV | Aerial | UAD | Free My TV | **Air-TV** |
|---|:--:|:--:|:--:|:--:|:--:|
| 机型包清单 | ✅ 466 | ❌ | ✅ | ❌ | ✅ 继承 + 扩展 |
| 三色风险分级 | ⚠️ | ❌ | ✅ | ❌ | ✅ |
| 批量禁用 / 分批执行 | ✅ | ❌ | ✅ | ❌ | ✅ |
| 任意 APK 安装（非桌面）+ 失败码翻译 | ✅ install.sh | ❌ | ⚠️ | ❌ | ✅ |
| **儿童模式（限时 + 答题解锁，不装 TV 端 App）** | ❌ | ❌ | ❌ | ❌ | **✅ ★** |
| 快照 + 一键还原 | ✅ | ✅ | ⚠️ | ✅ | ✅ |
| 干净启动器 | ✅ 自研 | ✅ 自研 | ❌ | ✅ | 🔗 集成 |
| 航拍 / 本地视频屏保 | ❌ | ✅ | ❌ | ❌ | 🔗 集成 |
| 多设备管理 | ⚠️ | ❌ | ✅ | ❌ | ✅ |
| **回推检测 / 自愈** | ❌ | ❌ | ❌ | ❌ | **✅ ★** |
| **健康检查 / 自动回滚** | ⚠️ | ✅ 自检 | ❌ | ❌ | **✅ ★** |
| **广告链路取证** | ❌ | ❌ | ❌ | ❌ | **✅ ★** |
| **DNS / 网关方案生成** | ❌ | ❌ | ❌ | ❌ | **✅ ★** |
| **本机代理拦截 / 流量取证** | ❌ | ❌ | ❌ | ❌ | **✅ ★** |
| **ADB 开启引导 / 救援通道** | ❌ | ⚠️ 仅文档 | ❌ | ❌ | **✅ ★** |
| **默认 disable（`pm enable` 秒回滚）** | ✅ | ❌ | ⚠️ | ❌ | **✅ ★** |
| **Home guard（`mFocusedApp` 复核）** | ✅ | ⚠️ | ❌ | ❌ | **✅ ★** |
| **签名指纹 / 防上游换密钥** | ❌ | ❌ | ❌ | ❌ | **✅ ★** |
| **收尾检查 + 关 ADB** | ✅ 脚本 | ❌ | ❌ | ❌ | **✅ ★** |
| 配置漂移检测 | ⚠️ check.py | ❌ | ❌ | ❌ | ✅ |
| 中文机型知识库 | ✅ | ✅ | ⚠️ | ❌ | ✅ |
| 零依赖 CLI | ❌ | ✅ sh | ❌ | ❌ | ✅ 纯标准库 |
| Agent 提示词 | ✅ | ✅ | ❌ | ⚠️ | ✅ |

★ = 差异化核心；🔗 = 调用现有开源方案，不重复造轮子。

---

## 四、快速开始

### 安装

```bash
pipx install airtv          # 或：pip install --user airtv
airtv --version
```

从源码装：

```bash
git clone https://github.com/dingzhilin1990/Air-TV.git
cd airtv
python -m pip install .
```

零第三方依赖，Python 3.10+。不想装也行：clone 后在目录内用 `python -m airtv`，
与 `airtv` 完全等价（下文示例统一写 `airtv`）。

运行产物都在**当前目录**的 `.airtv/`（快照、计划、报告、状态），已加入 `.gitignore`。

### 环境

- Python **3.10+**（零第三方依赖）
- `adb`（Android platform-tools），或在配置里指定绝对路径
- 电视与电脑同一局域网，已开启 ADB 调试

### 三步

```bash
# 1. 发现设备并识别型号
python -m airtv discover
python -m airtv connect 192.168.1.20
python -m airtv probe

# ★ 先确保救援通道：ADB 一旦被关就再也连不上
python -m airtv doctor --ensure-adb

# 2. 扫描并生成计划（不会改动电视）
python -m airtv scan
python -m airtv plan --profile letv-f55 --batch 5

# 3. 执行（分批 + 每批健康检查 + 自动回滚）
#    默认 disable：可 pm enable 秒回滚，不产生 /data/app 副本
python -m airtv apply --plan .airtv/plan-letv-f55.json --yes
python -m airtv verify

# 4. 收尾：确认没有遗留，再决定是否关 ADB
python -m airtv handover
python -m airtv handover --close-adb --yes   # 关掉之后就不能远程操作了
```

> 只有"禁用不管用"时才加 `--action uninstall`。它更彻底，但还原要装回 APK，
> 且会生成 `/data/app` 副本——这是乐视崩溃循环的成因（见 `docs/SAFETY.md` 第 4 节）。

### 命令一览

| 命令 | 作用 | 需要设备 |
|---|---|:--:|
| `discover` | 扫局域网内开放 ADB 的电视 | — |
| `connect` | 连接指定 IP | — |
| `probe` | 读设备指纹与广告属性 | ✅ |
| `doctor` | 环境自检；`--ensure-adb` 保住救援通道 | 可选 |
| `scan` | 扫描包并按三色分级（只读） | ✅ |
| `plan` | 生成变更计划（默认 dry-run） | ✅ |
| `apply` | 执行计划（默认 disable，分批 + 门禁 + 回滚） | ✅ |
| `verify` | 健康检查；`--report` 导出 Markdown | ✅ |
| `snapshot` | 快照（`--mirror` 双写到电视） | ✅ |
| `restore` | 还原（禁用走 enable，卸载走两步装回） | ✅ |
| `guard` | 检测/处理包被静默装回（`--explain` 归因） | ✅ |
| `reskin` | 换桌面：装 → 签名 → 设 Home → 三层验收 | ✅ |
| `install` | 装任意 APK，失败码翻译 | ✅ |
| `focus` | 儿童模式：限时 + 答题解锁 + 真机自检 | ✅ |
| `proxy` | 本机 HTTP 代理：取证 / 拦截 | ✅ |
| `dns` | 导出网关阻断规则（AdGuard/hosts/router） | — |
| `sig` | 签名指纹核对 | ✅ |
| `handover` | 收尾：残留检查，必要时关 ADB | ✅ |
| `adb-guide` | 开 ADB 的 9 条路径 + 分品牌步骤 | 可选 |

### 管住看电视（可选，儿童模式）

```bash
python -m airtv focus init --grade 3     # 扫出娱乐应用 + 设家长密码
python -m airtv focus selftest --yes     # 先自检：禁用→查系统→恢复（只动一个包）
python -m airtv focus status             # 再确认判定符不符合预期
python -m airtv focus serve              # 起答题页，手机同一 Wi-Fi 打开
python -m airtv focus watch              # 另开窗口常驻：到点自动上锁
```

不装电视端 App，全靠 `pm disable-user` / `pm enable`。代价说清楚：
**电脑要开着**，且**视频会被中断**而不是"弹题"。边界与验收见 [`docs/FOCUS.md`](docs/FOCUS.md)。

### 装一个非桌面的 App

```bash
python -m airtv install --apk PoHW-v1.3.5.apk    # 儿童防沉迷 / 播放器 / 投屏接收端
```

装完自动记录签名指纹，并提醒开悬浮窗/后台权限、收工前跑 `handover`。
失败会翻译成动作：老电视要换 `legacy` 包、固件签名校验怎么绕过、存储不足怎么办。

### 加一层网络拦截（可选，设备侧治不了时）
```bash
# 先取证：看清电视到底在请求什么
python -m airtv proxy serve --mode observe --port 8889
python -m airtv proxy apply --host-ip <pc-ip>
python -m airtv proxy revert          # ★ 用完立刻清，否则电视断网

# 再拦截
python -m airtv proxy serve --mode block  --port 8889
```

### 出问题了

```bash
python -m airtv snapshot list
python -m airtv restore --snapshot <id>     # 两步还原：装回 + 删副本
python -m airtv doctor                      # 环境/连接自检
```

> **还原的两步法很关键**：只 `pm install -r` 会生成缺 `oat/lib` 的 `/data/app` 副本，
> 实测会导致「守护服务已停止运行」崩溃循环；必须紧接 `pm uninstall <pkg>` 删副本回系统原版。
> 这个坑已经固化进 `restore` 命令，详见 `docs/SAFETY.md`。

---

## 五、项目结构

```
airtv/
├── README.md
├── docs/
│   ├── DESIGN.md           # 分层架构与模块边界
│   ├── FEATURE-MATRIX.md   # 与 7 个同类项目的逐项对比
│   ├── SAFETY.md           # 安全模型、禁卸清单、防变砖
│   ├── ONBOARDING.md       # 从零到验收：上手 + 三层验收 + 一键撤销
│   ├── ADB-ENABLE.md       # ADB 开启指南（含入口被隐藏时的 9 种路径）
│   ├── FOCUS.md            # 儿童模式：限时 + 答题解锁（不装 TV 端 App）
│   ├── VERIFICATION.md     # 验证范围：哪些真机测过、哪些没有
│   ├── REFACTOR-PLAN.md    # 架构重构 v2：适配器层 / 工作流 / 模块划分
│   ├── ROADMAP.md          # 路线图
│   └── knowledge/
│       ├── push-back.md        # 静默回推对抗（乐视实战）
│       ├── ad-chains.md        # 广告链路图谱
│       ├── proxy-field-test.md # 网络层拦截实测报告
│       ├── marco-tv-notes.md   # MarcoTV 调研：备份预览 / 诊断报告 / 三层验收
│       ├── free-my-tv-notes.md # Free My TV 调研：TV 内自连 ADB / Watchdog
│       ├── cleanyourtv-notes.md # CleanYourTV 调研：disable-first / Home guard / 收尾关 ADB
│       ├── smarttube-notes.md  # SmartTube 调研：四层去广告 / 签名指纹 / 自更新边界
│       ├── pohw-notes.md       # PoHW 调研：电视端 App 的三条硬约束（权限撤销/被杀/无 API）
│       ├── quiet-tv-notes.md   # Quiet TV 调研：桌面层 vs 运维层、两套儿童模式对比
│       ├── launcher-home-shims.md # 第三方桌面接管 HOME 的三种解法（set-home/Guard/shim）
│       └── letv-f55.md         # 机型档案
├── airtv/
│   ├── cli.py              # 命令入口
│   ├── adb.py              # 传输层（自动重连 / 端口探测）
│   ├── recon.py            # 侦察：指纹 / 包 / 进程 / 属性 / 日志
│   ├── risk.py             # 三色分级与禁卸规则
│   ├── plan.py             # 计划生成
│   ├── apply.py            # 分批执行 + 健康门禁（默认 disable，可 pm enable 回滚）
│   ├── verify.py           # 健康检查
│   ├── restore.py          # 快照与还原（禁用走 enable，卸载走两步装回）
│   ├── guard.py            # 漂移检测 / 自愈
│   ├── dns.py              # 阻断方案导出
│   ├── netblock.py         # 本机 HTTP 代理：拦截 / 取证
│   ├── adbguide.py         # ADB 开启指南与救援通道
│   ├── sigcheck.py         # 签名指纹：防上游换密钥 / 防换包
│   ├── install.py          # 通用 APK 安装 + 失败码翻译
│   ├── focus.py            # 儿童模式：时段/配额判定、题库、上锁与解锁
│   ├── focus_web.py        # 手机答题页（局域网 HTTP，token + Host 校验）
│   ├── handover.py         # 收尾：残留检查，必要时关 ADB
│   ├── adapters/
│   │   └── launcher.py     # 桌面适配器（元数据驱动，10 个项目统一接入）
│   ├── workflows/
│   │   └── reskin.py       # 换桌面：装 → 签名核对 → 设 Home → 复核 → 重启复验
│   └── data/profiles/      # 随包分发的机型档案（pip 安装后也能读到）
│       ├── launchers.json      # 10 个桌面/工具项目的元数据
│       ├── focus.sample.json   # 儿童模式示例策略
│       ├── focus-bank.sample.jsonl # 示例题库（24 题，自写）
│       ├── letv-f55.json
│       ├── xiaomi-mitv4a.json
│       └── generic-androidtv.json
└── scripts/
    ├── airtv.sh
    └── airtv.ps1
```

---

## 六、设计原则

1. **默认不动手。** 所有命令默认 dry-run，必须 `--yes` 才执行。
2. **先验证再前进。** 每批变更后必须通过健康门禁，否则回滚该批。
3. **优先禁用，不要卸载。** 默认 `pm disable-user --user 0`，回滚是 `pm enable`（一步）。
   `pm uninstall` 只在禁用无效时用——它会带来"装回 + 删副本"的连锁风险，我们在乐视上付过学费。
4. **不重造轮子。** 启动器与屏保直接集成 Aerial / CleanYourTV / Tigris，Air-TV 只做编排与守护。
5. **知识即代码。** 每台电视的坑写成 profile 与 knowledge 文档，可复用到同型号。
6. **失败要可解释。** 每个失败都输出"为什么 + 怎么修 + 怎么还原"。

---

## 七、验证范围（不说"应该可以"）

| 状态 | 内容 |
|---|---|
| **真机验证** | 乐视 F55（EUI 8.0 / Android 6）：`probe` / `scan` / `verify` / `restore` / `guard` / `proxy` ✅；`apply` 仅验证单包，分批+回滚未端到端跑完 |
| **真机验证** | 小米 4A（Android 6.0.1）：`probe` / `scan` ✅；`apply` 未执行 |
| **离线测试** | `tests/test_smoke.py` 81 项全通过（分级、分批、disable 语义、签名指纹、收尾守卫、安装失败码、儿童模式判定与禁用路径、答题页路由、真机自检、厂商 HOME 风险识别） |
| **未验证** | 通用 profile、TCL/海信/创维/索尼等品牌、`apply` 自动回滚分支、`guard --heal`、手机端 |

完整清单与**失败项**（如乐视开机广告未消除）见 [`docs/VERIFICATION.md`](docs/VERIFICATION.md)。

### 三层验收（别把 L1 当 L3）

```
L1 执行  → 包真的被禁用/卸载了吗   airtv scan
L2 生效  → 电视还能正常用吗        airtv verify --report
L3 持久  → 重启后还保持吗          airtv guard
```

**最容易翻车的是 L3。** 乐视的广告就是典型的"L1 通过、L3 失败"——
卸载成功，重启后被厂商静默装回。

## 八、许可与致谢

MIT。设计与包清单参考并致谢：

- [Gathin23/cleanyourtv](https://github.com/Gathin23/cleanyourtv) — **disable-first 原则**、
  完整硬禁清单（`#884` 事故）、工厂包禁令、Home guard、CVTE 板卡规则、收尾关 ADB。
  MIT 许可，详见 [`docs/knowledge/cleanyourtv-notes.md`](docs/knowledge/cleanyourtv-notes.md)
- [yuliskov/SmartTube](https://github.com/yuliskov/SmartTube) — 四层去广告的边界认知、
  自更新不可行的技术原因、**签名指纹**防上游换密钥（GPL 系，仅读文档与行为，未复制代码，见
  [`docs/knowledge/smarttube-notes.md`](docs/knowledge/smarttube-notes.md)）
- [pengchujin/aerial-tv](https://github.com/pengchujin/aerial-tv) — 桌面接管与屏保能力
- [0x192/universal-android-debloater](https://github.com/0x192/universal-android-debloater) — 分级清单方法论
- [Pilipala9919/MarcoTV](https://github.com/Pilipala9919/MarcoTV) — 恢复前预览、可导出诊断报告、
  验证范围标注、三层验收方法论。**仅借鉴设计思路，未使用其任何代码**（GPL-3.0-only，
  详见 [`docs/knowledge/marco-tv-notes.md`](docs/knowledge/marco-tv-notes.md) 第 5 节）
- [simbasjungles/free-my-tv](https://github.com/simbasjungles/free-my-tv) — TV 内自连 ADB 思路、
  Watchdog 崩溃熔断、回滚后复验、PROTECTED 分类、快照双写电视侧（MIT，详见
  [`docs/knowledge/free-my-tv-notes.md`](docs/knowledge/free-my-tv-notes.md)）
- [BuddhaYi/android-tv-developer-enabler](https://github.com/BuddhaYi/android-tv-developer-enabler) —
  开发者选项入口被隐藏时的 9 种导航路径（MIT）
- [code-ant/z7x-adb](https://github.com/code-ant/z7x-adb) — 通过系统属性开启网络 ADB 的思路（MIT）
- [jagerzhang/PoHW](https://github.com/jagerzhang/PoHW) — **电视端常驻 App 的三条硬约束**
  （悬浮窗权限重启后被撤销、后台被杀、无强制暂停 API）。仅借鉴其踩坑记录，未使用代码或题库；
  见 [`docs/knowledge/pohw-notes.md`](docs/knowledge/pohw-notes.md)
- [BeatsAD/quiet-tv](https://github.com/BeatsAD/quiet-tv) — **厂商 HOME 限制的三种解法**
  （`home-proxy` / `coocaa-home-shim` / `xiaomi-home-helper` / relay 构建），以及"儿童模式属于桌面标配"
  的产品判断。已加入桌面注册表并钉 sha256；仅借鉴工程认知，未使用其代码或素材，
  见 [`docs/knowledge/quiet-tv-notes.md`](docs/knowledge/quiet-tv-notes.md)

本仓库不含任何厂商固件或 APK，仅使用电视自身开放的调试接口。
