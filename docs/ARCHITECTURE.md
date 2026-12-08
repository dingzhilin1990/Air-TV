# 代码结构（重构后）

> 26 个模块 / 4647 行 Python + 1 个 21 KB 的 Android 桌面。
> 目标：**一条命令能追溯到底**——每个功能只在一处实现，设备命令只在一处拼装。

## 1. 分层

```mermaid
graph TD
    CLI["cli.py<br/>19 个命令装配"]

    subgraph 业务层
        RESKIN["workflows/reskin.py<br/>换桌面工作流"]
        APPLY["apply.py<br/>执行 + 门禁 + 回滚"]
        RESTORE["restore.py<br/>快照 / 恢复"]
        FOCUS["focus.py<br/>家长控制"]
        FOCUSWEB["focus_web.py<br/>手机答题 HTTP"]
        HANDOVER["handover.py<br/>收尾检查"]
        NETBLOCK["netblock.py / dns.py<br/>代理取证 / DNS"]
        GUARD["guard.py<br/>漂移检测"]
        ADBGUIDE["adbguide.py<br/>开 ADB 指南"]
    end

    subgraph 设备层
        RECON["recon.py<br/>设备读取 + adb 查询助手"]
        LAUNCHER["adapters/launcher.py<br/>桌面安装器"]
        GUARDPERM["guardperm.py<br/>无障碍授权"]
        SIG["sigcheck.py<br/>签名指纹"]
        INSTALL["install.py<br/>装 APK"]
    end

    ADB["adb.py<br/>命令执行 / 重试 / 状态解析"]
    RULES["risk.py 分级<br/>plan.py 计划<br/>model.py 数据结构<br/>paths.py 路径"]

    CLI --> RESKIN & APPLY & RESTORE & FOCUS & HANDOVER & NETBLOCK & GUARD & ADBGUIDE
    RESKIN --> LAUNCHER --> ADB
    RESKIN --> GUARDPERM
    APPLY --> ADB
    APPLY -.门禁.-> VERIFY["verify.py<br/>健康检查"]
    RESTORE --> RECON
    FOCUS --> FOCUSWEB
    FOCUS --> RECON
    LAUNCHER --> RECON
    LAUNCHER --> SIG
    RECON --> ADB
    APPLY --> RULES
    CLI --> RULES
```

## 2. 模块职责

| 层 | 模块 | 只做一件事 |
|---|---|---|
| 入口 | `cli.py` | 参数解析、命令分派、输出格式。**不含设备逻辑** |
| 业务 | `workflows/reskin.py` | 换桌面：预检 → 装 → 授权 → 验收 → 回滚 |
| 业务 | `apply.py` | 按批执行 disable/uninstall，批后跑健康门禁，失败回滚该批 |
| 业务 | `restore.py` | 快照落盘与"装回 + 删副本"两步恢复 |
| 业务 | `focus.py` | 家长控制的策略、状态、答题、解锁、自测 |
| 业务 | `focus_web.py` | 手机端答题页（HTTP + token） |
| 业务 | `console.py` | 手机控制台：状态聚合 / 体检 / 快照 / 回滚（HTTP + token） |
| 工具 | `qr.py` + `vendor/qrcodegen.py` | 二维码（终端 ANSI / SVG）；vendor 为 MIT 内联，无外部依赖 |
| 业务 | `handover.py` | 收尾：代理残留、ADB 开关、端口 |
| 业务 | `netblock.py` / `dns.py` | 代理拦截取证 / DNS 规则导出 |
| 业务 | `guard.py` | 漂移检测：`/data/app` 副本、谁装的 |
| 设备 | `recon.py` | **所有只读查询的唯一入口**（指纹、包清单、焦点、属性、日志） |
| 设备 | `adapters/launcher.py` | 桌面 APK 的下载、校验、安装、设 Home、验收、回滚 |
| 设备 | `guardperm.py` | 用 adb 写 secure settings，给 Guard 授权无障碍/通知 |
| 设备 | `sigcheck.py` / `install.py` | 签名指纹记录 / 通用装包 |
| 通信 | `adb.py` | 进程调用、超时、断连重试、`devices -l` 状态解析、截图 |
| 规则 | `risk.py` | 绿/黄/红/硬禁四级 + 前缀规则 |
| 规则 | `plan.py` | 由扫描结果生成分批计划 |
| 基础 | `model.py` / `paths.py` | 数据结构 / 路径解析 |

## 3. 三条主调用链

**① 清理**
`cli.scan` → `recon.build_entries` → `risk.classify`（分级）
`cli.apply` → `apply.apply` → 批内 `pm disable-user` → `verify.run` 门禁 → 失败则该批 `_restore_one`

**② 换桌面**
`cli.reskin` → `reskin.run` → `home_gate_error`（能否改 Home）→ `GenericLauncher.fetch/install`
→ `sigcheck.verify_or_record` → `guardperm.enable`（Guard 变体）或 `set_home`
→ `verify`（L1/L2/L3）→ 失败 `rollback`

**③ 家长控制**
`cli.focus` → `focus.unlock`（答题）/ `focus.selftest`（单包禁用→恢复）
→ `focus_web.build_server` 提供手机答题页

## 4. 本次重构（行为不变）

| # | 问题（证据） | 做法 | 收益 | 风险 |
|---|---|---|---|---|
| 1 | 同一 adb 命令散在 5 个模块：`dumpsys … mCurrentFocus` 5 处、`getprop sys.boot_completed` 3 处、`settings get global adb_enabled` 3 处、`http_proxy` 3 处 | `recon.current_focus / boot_completed / adb_enabled / http_proxy / installed_packages` | 厂商差异只需改一处；调用点 13 → 5 | 低 |
| 2 | 同一段 `pm list packages -d` 解析写了两遍（`focus._disabled` 与 `restore.disabled_packages`） | focus 委托 restore；`_installed` 委托 recon | 去掉一份实现 | 低 |
| 3 | `cli.py` 两处 12 行密码输入完全一样 | 抽 `_ask_password(label)` | 24 行 → 10 行，提示文案统一 | 低 |
| 4 | 死代码：`netblock.scan_seen` 零引用；6 处未用 import；2 处未用赋值（`guard.r1`、`focus_web.server_version`） | 删除 | 少 11 行噪音 | 无 |
| 5 | 自测里同一表达式连查两次 `pm list packages -d`（电视上每次约 1s） | 查一次存变量 | 每次自测少 1 次往返 | 无 |
| 6 | `guardperm` 每次调用重新编译同一个正则 | 模块级缓存 | 无重复编译 | 无 |
| 7 | **重构期间我漏补 import，造成 3 个模块 NameError，105 项测试全绿也没发现** | 新增 `TestModuleSmoke`：用假设备跑 recon/handover/verify 的主要入口 | 测试 105 → **109**，这类错下次会红 | 无 |

净变化：业务代码 **+79 / −44 行（净 +35）**，测试 +62 行。总行数 4612 → 4647。
**行数不是降的，重复是降的**——多出来的是统一入口，删掉的是 13 处重复命令与 2 份重复实现。

### 4.1 一条教训：测试全绿 ≠ 能跑

**发生了什么。** 这次重构把 `handover` / `adbguide` / `verify` 里的设备查询换成
`recon.current_focus()` 等助手，改了调用，却漏补 `from . import recon`。
三个模块各埋一个 `NameError`，而 `python tests/test_smoke.py` 依然 **105 项全绿**。

**为什么测试没拦住。** 现有测试几乎都在测纯函数：分级规则、计划分批、题库校验、
`parse_devices` 的解析、`guardperm` 的 settings 合并。这些用例不碰设备，
自然走不到 `handover.residue()` 里的那个 `recon`。**NameError 是调用期错误，
import 期不会报**——只要没人调用那一行，它就可以一直躺着。

**怎么发现的。** 收尾时手工用假 adb 调了一次 `handover.residue()`，当场炸出来。
靠的是运气，不是机制。

**现在怎么防。**

```python
class SmokeAdb:                      # 最小设备替身
    def shell(self, cmd, timeout=None, retry=True): return ""   # 可按关键字回指定值
    def prop(self, name): return ""
    def screencap(self, timeout=40): return b"\x89PNG" + b"0" * 30000
```

`TestModuleSmoke` 用它跑四条路径：

| 用例 | 覆盖 |
|---|---|
| `test_recon_helpers` | 5 个读取助手 + `probe()` 的组装 |
| `test_handover_residue` | 收尾检查的三个 Check |
| `test_verify_run` | 健康检查完整一轮（含截图分支） |
| `test_apply_and_restore_symbols` | 公共入口没被改名/删掉 |

**为什么这个模式有效。** 它不验证"结果对不对"（假设备给不出真结果），
只验证"这行代码能不能被执行到"。**冒烟测的是可达性，单测测的是正确性**，
两者缺一不可。

**以后怎么用。** 新增模块 → 加一条同款冒烟；改设备命令的收口 →
先跑 `TestModuleSmoke` 再跑全量。成本 5 分钟，能挡住"重构完一装就崩"。

## 5. 明确没做（附理由）

| 想法 | 为什么不做 |
|---|---|
| 把 `cli.py` 833 行拆成 `commands/` 子包 | 19 个 handler 彼此独立、无共享状态；拆包只增加 import 跳转成本，收益 < 风险 |
| 引入 pydantic 校验 plan/policy | 现有 dict + `validate_bank/validate_policy` 已覆盖，引依赖会让"零依赖"承诺失效 |
| 给 `adb.shell` 加结果缓存 | 设备状态随时变（禁用一个包就改一次 `pm list packages -d`），缓存会制造幽灵 bug |
| 把 `risk` 规则做成可配置 DSL | 规则是安全底线，代码化比配置化更难被误改 |
| 合并 `dns.py` / `netblock.py` | 一个导出规则、一个做拦截取证，职责不同，合并会变成第二个上帝模块 |

## 6. 下一步（若要继续压）

1. `apply.apply` 210 行里，`disable` 与 `uninstall` 两条分支的日志格式可以共用 `_log_batch()`。
2. `verify.py` 7 条检查的 `Check(fix=...)` 文案可抽常量表，便于国际化。
3. `adapters/launcher.py` 里 `fetch` 的镜像回退逻辑（GitHub → jsDelivr）可独立成 `mirror.py`，便于单测。
