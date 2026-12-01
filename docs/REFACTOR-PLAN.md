# Air-TV 架构重构方案 v2

依据：9 个 Android TV 桌面项目 + 本项目现状（15 模块 / 2289 行 / 11 个 CLI 命令）。
目标：把「生态地图」变成「可复用模块」，让项目从"能跑的脚本"升级成"能长大的架构"。

---

## 一、现状诊断

### 1.1 规模数据

| 模块 | 行数 | 占比 | 问题 |
|---|---:|---:|---|
| `cli.py` | **516** | 22.5% | 承担 11 个命令的全部业务逻辑，已到临界点 |
| `netblock.py` | 229 | 10.0% | 能力与协议混在一起（代理 + 域名表） |
| `adb.py` | 190 | 8.3% | 干净 |
| `restore.py` | 164 | 7.2% | 快照 + 还原 + 预览三种职责 |
| `adbguide.py` | 164 | 7.2% | 纯数据 + 少量逻辑，合理 |
| `verify.py` | 160 | 7.0% | 检查 + 报告渲染两种职责 |
| 其余 9 个 | 866 | 37.8% | — |
| **合计** | **2289** | 100% | 15 模块 |

### 1.2 四个结构性问题

| # | 问题 | 证据 |
|---|---|---|
| 1 | **没有适配器层** | 9 个桌面项目只能靠文档推荐，代码里完全无法接入 |
| 2 | **CLI 承担业务** | `cli.py` 里 11 个 `cmd_*` 函数直接调 `recon`/`apply`，换入口（手机端/Agent）就得重写 |
| 3 | **能力与领域混层** | `netblock` 既管代理协议，又管域名黑名单；`restore` 兼快照、还原、预览 |
| 4 | **输出不统一** | 只有 `verify` 能出 Markdown 报告，其他命令都是自由文本，无法被上层消费 |

---

## 二、9 个桌面项目的优点提炼

### 2.1 功能设计

| 项目 | 可复用优点 | 落地形态 |
|---|---|---|
| CleanYourTV | 配置与代码分离（`config.json`）、插件契约（module-card） | `profiles/*.json` + `adapters/` 注册表 |
| Aerial TV | 分版策略（standard / guard / lite）对应不同固件限制 | `LauncherInfo.supports_guard` + `--mode lite` |
| UAD | 三/四级风险分级（Recommended/Advanced/Expert/Unsafe） | 已有 `risk.py` 三色，可扩第四级 |
| Free My TV | PROTECTED 分类保护、Watchdog 熔断、TV 内自连 ADB | 已有熔断；自愈 App 待做 |
| MarcoTV | 恢复前预览 + 可导出诊断 + 验证范围标注 | 已实现 `--preview` / `--report` |
| Tigris | 更新清单 + SHA256 校验 + 稳定/体验双渠道 | profile / 适配器版本化 |
| tvhome-zh | 免编译分发（373KB），列清"我没有上游的什么" | `LAUNCHERS.md` 明确各自短板 |
| weatherglass | Lite 模式（1GB 内存专门一套） | `--mode lite` |
| tv-detox | Prompt 即产品 | `docs/agent.md` |

### 2.2 交互体验

| 优点 | 出处 | 我们的缺口 |
|---|---|---|
| 扫码 + 电视端确认（无需装 App） | Free My TV / MarcoTV / Aerial | 无（只有 CLI） |
| 遥控器优先（D-pad 焦点、白框放大） | 全部 9 个 | 不适用（我们无 UI） |
| 一条提示词安装 | Tigris `AGENTS.md`、Aerial `agent.md` | 已有 `agent.md`，缺"一句话模板" |
| 操作前预览 / 恢复前预览 | MarcoTV | 已实现 `restore --preview` |
| 诚实标注未验证项 | tvhome-zh、Tigris | 已有 `VERIFICATION.md` |
| 低配模式一键切换 | weatherglass | 缺 |

### 2.3 架构组织

| 优点 | 出处 | 可借鉴点 |
|---|---|---|
| 插件契约（内核不依赖插件） | CleanYourTV | 适配器不得反向依赖 workflow |
| 机型笔记一机一文件 | Aerial `docs/devices/` | 已有 `docs/knowledge/letv-f55.md` |
| 配置驱动 + 运行时覆盖 | CleanYourTV `config.xml` + TV 端设置 | profile 三层覆盖：默认 → 机型 → 用户 |
| 文档即站点 | Tigris / MarcoTV `docs/` | 可后期做，不急 |
| 版本校验链 | Tigris `updates.json` + `SHA256SUMS` | 用于 profile 与 APK |

---

## 三、目标架构

### 3.1 分层（单向依赖，上层可调下层）

```
┌──────────────────────────────────────────────────────────┐
│ Interfaces   接口层                                       │
│   cli/  report/  agent/  (v0.3 手机端 HTTP)               │
├──────────────────────────────────────────────────────────┤
│ Workflows    编排层（可组合的业务流程）                     │
│   onboard  clean  reskin  rescue  guard                   │
├──────────────────────────────────────────────────────────┤
│ Domain       领域层（纯逻辑，可单测）                       │
│   risk  plan  apply  verify  drift                        │
├──────────────────────────────────────────────────────────┤
│ Adapters     适配层（对接外部世界，可插拔）                  │
│   launcher/{aerial,tigris,tvhome-zh,...}                  │
│   vendor/{letv,xiaomi,tcl,...}                            │
├──────────────────────────────────────────────────────────┤
│ Capabilities 能力层（原子能力，无业务流程）                  │
│   adb  netblock  dns  adbguide  snapshot  launcher-install│
├──────────────────────────────────────────────────────────┤
│ Model        模型层（数据结构唯一来源）                      │
│   DeviceProfile  PackageEntry  Plan  HealthReport  ...    │
└──────────────────────────────────────────────────────────┘
```

**规则**：
- 依赖只能向下，下层不得 import 上层。
- `adapters/` 不得 import `workflows/`（借鉴 CleanYourTV 的插件契约）。
- `domain/` 不碰 `adb`，只接收数据（可离线单测）。

### 3.2 目录变化

```
现在                              目标
airtv/                            airtv/
├── cli.py          516 行        ├── interfaces/
├── adb.py                        │   ├── cli.py        ≤200 行
├── recon.py                      │   └── report.py
├── risk.py                       ├── workflows/
├── plan.py                       │   ├── onboard.py
├── apply.py                      │   ├── clean.py
├── verify.py                     │   ├── reskin.py
├── restore.py                    │   └── rescue.py
├── guard.py                      ├── domain/
├── dns.py                        │   ├── risk.py  plan.py
├── netblock.py                   │   ├── apply.py verify.py
├── adbguide.py                   │   └── drift.py
├── model.py                      ├── adapters/
                                  │   ├── launcher/  (9+ 个)
                                  │   └── vendor/    (乐视/小米…)
                                  ├── capabilities/
                                  │   ├── adb.py  netblock.py
                                  │   ├── dns.py  adbguide.py
                                  │   └── snapshot.py
                                  └── model.py
```

---

## 四、模块划分（职责 / 边界 / 依赖 / 集成点）

| 模块 | 职责 | 边界（明确不做） | 依赖 | 集成点 |
|---|---|---|---|---|
| `capabilities/adb` | 连接、重连、shell、push/pull、截图 | 不做任何业务判断 | 无 | 全部 |
| `capabilities/snapshot` | 快照写读、双写设备、预览计算 | 不决定还原谁 | adb | clean / rescue / drift |
| `capabilities/netblock` | HTTP 代理、域名+IP 拦截、流量记录 | 不改 DNS、不改路由器 | adb（仅 apply/revert） | guard / rescue |
| `capabilities/dns` | 规则导出（AdGuard/hosts/router/json） | 不去配置网关 | 无 | onboard / rescue |
| `capabilities/adbguide` | 开启路径数据、救援通道检查 | 不提权、不破解 | adb | onboard |
| `capabilities/launcher-install` | APK 下载、SHA256 校验、安装、设 Home | 不做清理 | adb | reskin |
| `domain/risk` | 三色分级、禁卸规则 | 不执行 | model | plan |
| `domain/plan` | 编译可执行计划（纯函数） | 不改设备 | model / risk | clean |
| `domain/apply` | 分批执行、批间门禁、熔断、回滚 | 不判断该不该做 | verify / snapshot | clean |
| `domain/verify` | 健康判据、打分 | 不修复 | capabilities/adb | apply / rescue / guard |
| `domain/drift` | 期望态 vs 实际态 diff、归因 | 不自动改（除 heal） | snapshot / adb | guard |
| `adapters/launcher/*` | 单个桌面项目的检测/安装/接管/验证/回滚 | **不做清理、不改 profile** | launcher-install / verify | reskin |
| `adapters/vendor/*` | 厂商特化（乐视回推、小米 PatchWall） | 不做通用逻辑 | risk / adb | plan / guard |
| `workflows/onboard` | doctor + adb-guide + probe + 首份快照 | 不执行清理 | adbguide / verify / snapshot | cli / agent |
| `workflows/clean` | scan → plan → apply → verify → snapshot | 不换桌面 | plan / apply / snapshot | cli / agent |
| `workflows/reskin` | 选桌面 → 安装 → 设 Home → 三层验收 | 不清理包 | adapters/launcher | cli / agent |
| `workflows/rescue` | verify → ensure-adb → restore → 复验 | 不做新变更 | verify / snapshot / adbguide | cli |
| `interfaces/cli` | 参数解析、输出格式、退出码 | **零业务逻辑** | workflows | 用户 |
| `interfaces/report` | 三层验收报告（L1/L2/L3）、JSON/Markdown | 不执行 | model | cli / agent |

---

## 五、核心契约

### 5.1 LauncherAdapter（最重要）

```python
# adapters/launcher/base.py
@dataclass(frozen=True)
class LauncherInfo:
    key: str                 # "tigris"
    name: str                # "Tigris"
    package: str             # "org.tigris.launcher"
    repo: str                # GitHub 仓库
    apk_url: str             # 具体版本直链
    apk_sha256: str          # 校验值，空则跳过校验（不推荐）
    min_sdk: int             # 24
    has_guard: bool          # 是否有"不声明 HOME"的兼容版
    notes: str               # 已知限制，会显示给用户

class LauncherAdapter(Protocol):
    info: LauncherInfo

    def check_prereq(self, adb) -> list[Check]:
        """SDK 版本、ABI、固件是否拒绝第三方桌面。不通过就不要继续。"""

    def fetch(self, cache_dir: str) -> str:
        """下载 + 校验 SHA256，返回本地 APK 路径。校验失败必须抛错，不许降级。"""

    def install(self, adb, apk: str) -> str:
        """adb install -r。遇 INSTALL_FAILED_VERIFICATION_FAILURE 时给出可操作建议。"""

    def set_home(self, adb) -> str:
        """API>=24 用 cmd package set-home-activity；API<24 返回"需用户手动按主页键"。"""

    def verify(self, adb) -> list[Check]:
        """L1 安装 / L2 生效 / L3 持久（重启后是否保持）。"""

    def rollback(self, adb, original_home: str) -> str:
        """恢复原桌面。必须在 set_home 之前记录 original_home。"""
```

**9 个适配器的差异化字段**（从各项目 README 提取）：

| key | package 来源 | 特殊点 |
|---|---|---|
| `aerial` | `app.orchard.tv` | 分 standard/guard/lite；需无障碍 + 通知监听 |
| `tigris` | 见 Release | 有 Guard 版（不声明 HOME）；Android 9+ |
| `tvhome-zh` | `com.gathin.tvhome` | 373KB；需 `pm grant ACCESS_FINE_LOCATION` |
| `freemytv` | `io.freemytv` | 需 TCL `appops set AUTO_START allow` |
| `cleanyourtv` | 见仓库 | 需 JDK+SDK 自行构建（无预编译包） |
| `marcotv` | `com.pilipala.tvhome` | 需 WRITE_SECURE_SETTINGS 一次 |
| `weatherglass` | 见仓库 | 有 Lite 主题；Android 9+ |
| `tv-detox` | 自研启动器 | 无预编译包 |
| `androidtvlauncher` | 见仓库 | 老盒子基线 |

### 5.2 Profile（三层覆盖）

```yaml
# 优先级：default < device < user
version: "2026-11-23"
sha256: "..."                # 用于 update 校验
device:
  brand: Letv
  model: F55
  sdk: 23
launcher: com.stv.deskplatform
keep: [...]                  # 禁卸
disable: [...]               # 明确可卸
optional: [...]
setup:                       # 新增：ADB 开启方式（对应 adb-guide）
  guide_key: letv
  notes: "persist.adb.tcp.port=5555 常开"
```

### 5.3 Report（三层验收）

```python
@dataclass
class LayerResult:
    layer: str        # "L1" | "L2" | "L3"
    name: str         # "执行" | "生效" | "持久"
    passed: bool
    detail: str

class Report:
    device: DeviceProfile
    action: str                  # clean / reskin / rescue
    layers: list[LayerResult]
    checks: list[Check]
    to_markdown() -> str
    to_json() -> dict
```

---

## 六、架构调整方向（6 条）

1. **cli 瘦身到 200 行以内**。业务逻辑全部搬到 `workflows/`，CLI 只做参数解析 + 调 workflow + 输出。
2. **新增适配器层**。9 个桌面项目各自一个文件，注册表驱动，`airtv reskin --launcher tigris` 即可用。
3. **能力层归拢**。`netblock` 拆成"代理协议"与"域名表"；`restore` 拆成"快照"与"还原策略"。
4. **领域层显式化**。`domain/` 不依赖 adb，可离线单测（现在 `risk`/`plan` 已经接近这个状态）。
5. **契约先行**。先定 `LauncherAdapter` / `Profile` / `Report` 三个契约，再填实现。
6. **输出标准化**。所有命令支持 `--report`（Markdown）与 `--json`，供 Agent / 手机端消费。

---

## 七、重构优先级

| 优先级 | 内容 | 工作量 | ROI | 理由 |
|---|---|---|---|---|
| **P0** | `adapters/launcher/` + 3 个适配器（aerial/tigris/tvhome-zh）+ `airtv reskin` | 1.5 天 | ★★★★★ | 把生态地图变现，用户最想要；纯新增，不动现有代码 |
| **P1** | 抽 `workflows/`，cli 从 516 行降到 ≤200 | 1 天 | ★★★★ | 已到临界点，再堆命令会失控；行为不变，风险可控 |
| **P2** | profile 版本化 + `--mode lite` | 0.5 天 | ★★★ | 存量升级便利；低配电视可用 |
| **P3** | `interfaces/report` 三层验收 + `guard --watch` | 1 天 | ★★★ | 可观测性；为手机端做准备 |

**总工作量约 4 天**（按单人节奏）。

---

## 八、分阶段实施

### 阶段 1：适配器层（P0，不改现有代码）✅ 已完成（2026-11-23）

**实际落地**：`profiles/launchers.json`（7 桌面 + 2 工具）、`adapters/launcher.py`、
`workflows/reskin.py`、`airtv reskin list/install`、测试 17→24 项。
未做真机验证（无可用设备）。

**交付**：
- `adapters/launcher/base.py`（契约）
- `adapters/launcher/{aerial,tigris,tvhome_zh}.py`
- `adapters/launcher/__init__.py`（注册表）
- `workflows/reskin.py`
- `airtv reskin list` / `--launcher <key>` / `--dry-run`

**验收**：
1. `airtv reskin list` 能列出 9 个候选及各自限制
2. `airtv reskin --launcher tvhome-zh --dry-run` 输出将执行的完整步骤
3. 真机上装一个桌面并接管 Home，`verify` 三层全绿
4. 失败能回滚原 Home

### 阶段 2：工作流抽取（P1，行为不变）

**交付**：
- `workflows/{onboard,clean,rescue}.py`
- `interfaces/cli.py` 瘦身
- 保持 11 个命令的参数与前缀完全兼容

**验收**：
1. `cli.py` ≤ 200 行
2. 所有现有命令输出与重构前**逐字一致**
3. 17 项冒烟测试 + 新增 3 个 workflow 集成测试通过

### 阶段 3：配置与模式（P2）

**交付**：
- profile 加 `version`/`sha256`/`setup`
- `airtv profile update`（拉最新 + 校验 + 备份旧版）
- `--mode lite`（跳过截图、缩短超时、减少检查项）

**验收**：
1. 篡改过的 profile 会被校验拒绝
2. lite 模式在低配设备上总耗时降低 ≥40%
3. 报告里明确标注"lite 模式，部分检查已跳过"

### 阶段 4：可观测（P3）

**交付**：
- `interfaces/report.py`（L1/L2/L3）
- `guard --watch`（常驻轮询 + 漂移告警）
- 所有命令 `--report` / `--json`

**验收**：
1. 任一命令都能产出统一格式报告
2. `guard --watch` 连续运行 24h 无内存泄漏
3. 发现漂移时输出"谁装的 + 从哪下的 + 什么时间"

---

## 九、潜在风险与缓解

| # | 风险 | 影响 | 缓解 |
|---|---|---|---|
| 1 | **APK 供应链**：适配器要从网络下载第三方 APK | 恶意包 = 直接受害 | 只从官方 GitHub Releases；强制 SHA256 校验；校验缺失时拒绝安装而非降级 |
| 2 | **reskin 变砖**：改 Home 可能黑屏 | 高 | set_home 前记录 original_home；三层验收；失败自动 rollback；保留原桌面不卸 |
| 3 | **重构回归**：cli 拆分可能改变行为 | 中 | 阶段 2 要求"输出逐字一致"；先加集成测试再动代码 |
| 4 | **上游漂移**：9 个项目半年就变 | 中 | 适配器 URL/版本外置到 `profiles/launchers.json`，改配置不改代码 |
| 5 | **安全（手机端）**：未来扫码 HTTP 服务 | 中 | 直接抄 Free My TV 的 Host/Origin/SOAPAction 校验 + 端上确认，不自己设计 |
| 6 | **lite 掩盖问题**：低配模式少检查 | 低 | 默认关闭；报告强制标注"lite"；关键硬指标不跳过 |
| 7 | **适配器反向依赖**：图省事让 adapter 调 workflow | 中 | CI 加一条 import 检查（参考 CleanYourTV `test_addons.py`） |

---

## 十、明确不做

| 不做 | 原因 |
|---|---|
| 自研桌面 APK | 做第 12 个桌面项目，违背定位 |
| 内容聚合（TMDB/天气/行情） | 桌面层的事，与治理无关 |
| 重造 Java 版 ADB 客户端 | 已有 Python 版 |
| webOS / Tizen 适配 | 没有 ADB，够不着 |
| 云端账号体系 | 隐私红线 |
| 手机端 App（先做网页） | 网页可覆盖 90% 场景，成本 1/10 |

---

## 十一、一句话结论

> 现有代码的**能力**已经够了，缺的是**结构**：
> 9 个桌面项目进不来（没适配器）、11 个命令粘在 CLI（没工作流）、
> 5 种能力平铺（没分层）。
> 重构不是重写——P0/P1 都是**加法 + 搬家**，行为不变，风险可控。
