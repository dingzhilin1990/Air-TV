# 架构设计

## 1. 分层

```
┌──────────────────────────────────────────────────────────────┐
│  Surfaces   CLI · Agent Prompt · (v0.3) 手机端 · (v1.0) GUI   │
├──────────────────────────────────────────────────────────────┤
│  Workflow   plan → apply → verify → guard → restore           │
├──────────────────────────────────────────────────────────────┤
│  Domain     risk · health · snapshot · diff · dns             │
├──────────────────────────────────────────────────────────────┤
│  Model      DeviceProfile · PackageEntry · Plan · HealthReport│
├──────────────────────────────────────────────────────────────┤
│  Recon      fingerprint · packages · processes · props · logs │
├──────────────────────────────────────────────────────────────┤
│  Transport  adb (connect / shell / push / pull / screencap)   │
└──────────────────────────────────────────────────────────────┘
```

**依赖方向严格单向**：上层可调下层，下层不知道上层存在。
`Transport` 与 `Recon` 不含任何业务判断，方便单测与替换（比如换成 libusb 直连）。

## 2. 模块职责

| 模块 | 负责 | 不负责 |
|---|---|---|
| `adb.py` | 连接、重连、超时、命令拼接、二进制传输 | 业务语义、风险判断 |
| `recon.py` | 采集设备事实：型号/版本/包/进程/属性/日志 | 决定动谁 |
| `risk.py` | 三色分级、禁卸规则、依赖冲突 | 执行 |
| `plan.py` | 把 profile + 扫描结果编译成可执行计划 | 改设备 |
| `apply.py` | 分批执行、批间门禁、失败回滚该批 | 判断该不该做 |
| `verify.py` | 健康判据、打分、给出修复建议 | 执行修复 |
| `restore.py` | 快照读写、两步还原 | 决定还原哪些 |
| `guard.py` | 期望状态 vs 实际状态 diff、回推归因 | 自动改（除非 `--heal`） |
| `dns.py` | 域名清单 → AdGuard / hosts / 路由器格式 | 真的去改路由器 |

## 3. 数据流

```
discover ──► connect ──► probe ──► scan ──► plan ──► apply ──► verify
                                      │                  │
                                      ▼                  ▼
                                 snapshot            guard(diff)
```

- `scan` 产出的 `PackageEntry` 是后续一切判断的原子单位。
- `plan` 是**纯函数**：`(profile, scan_result) → Plan`，同一输入必得同一计划，便于 review 和复现。
- `apply` 只认 `Plan`，不认 profile；这样手工编辑过的计划也能执行（高级用法）。

## 4. 核心数据结构

```python
PackageEntry:
    name: str            # com.stv.bootadmanager
    label: str           # 开机广告管理器
    purpose: str         # 人类可读用途
    risk: str            # green | yellow | red | forbidden
    code_path: str       # /system/app/AdManager 或 /data/app/xxx-1
    updated_system_app: bool
    reason: str          # 为什么是这个风险等级
    depends_on: list[str]
    rollback: str        # 对应回滚命令

Plan:
    device: DeviceProfile
    profile: str
    steps: list[Step]    # Step = {action, packages[], batch_no, gate}
    created_at: str
    dry_run: bool

Snapshot:
    id: str              # 时间戳 + 设备短哈希
    device: DeviceProfile
    packages: list[PackageEntry]
    settings: dict
    created_at: str

HealthReport:
    ok: bool
    score: int           # 0-100
    checks: list[Check]  # 每项含 name / passed / detail / fix
```

## 5. 健康判据（`verify`）

按"能不能正常看电视"排序，任一硬指标失败即 `ok=False`：

| 级别 | 判据 | 说明 |
|---|---|---|
| 硬 | `sys.boot_completed == 1` | 系统完成启动 |
| 硬 | `init.svc.bootanim == stopped` | 没卡在开机动画 |
| 硬 | 桌面进程存在 | `com.stv.deskplatform` / 厂商 launcher |
| 软 | `mCurrentFocus` 非崩溃对话框 | 不含 `Application Error` / `ANR` |
| 软 | 近 200 行 `FATAL EXCEPTION` 计数 | 0 为佳，>3 警告 |
| 软 | 屏幕截图可获取且 > 20KB | 排除黑屏 |
| 软 | 默认网关可达 | 排除网络被改坏 |

打分：硬指标失败直接 0；软指标每项扣分。**score < 60 触发自动回滚建议。**

## 6. 扩展点

### 加一台新电视

1. 跑 `airtv scan --export > /tmp/<brand-model>.json`
2. 人工复核红/黄项，补 `purpose` 与 `reason`
3. 在 `docs/knowledge/<brand-model>.md` 记一条机型档案
4. 放进 `airtv/data/profiles/`（随包分发）；不想改包就放到任意目录，
   用 `--profile /abs/path/x.json` 或 `AIRTV_DATA=<dir>` 指定

> v0.2.0 起机型档案从仓库根 `profiles/` 移入 `airtv/data/profiles/`，
> 以便 `pip install` 后仍能读到。旧写法 `--profile profiles/x.json` 仍兼容。

### 加一种新的清理动作

在 `apply.py` 的 `ACTIONS` 注册表加一个函数：

```python
@action("uninstall_user0")
def _uninstall_user0(adb, pkg): ...
```

要求：必须实现 `rollback` 与 `verify_hint` 两个配套字段。

### 加一种 DNS 导出格式

在 `dns.py` 的 `EXPORTERS` 注册表加函数，输入 `(allow, block)` 两个域名集合。

## 7. 为什么零依赖

- 电视清理常常在**别人的电脑**上临时跑（帮父母/同事），装 pip 包是最大摩擦点。
- 只用标准库 → 单文件可拷走、可被 Agent 直接 `python -m airtv` 调用。
- profile 用 JSON 而非 YAML，避免引入 PyYAML。

## 8. 与现有项目的关系

Air-TV **不包含**启动器与屏保 APK，这两块通过"集成适配器"调用：

```
airtv reskin --launcher aerial      # 下载并安装 Aerial，设置默认 Home
airtv reskin --launcher cleanyourtv # 或 CleanYourTV 的启动器
airtv screensaver --source aerial   # 航拍屏保
airtv screensaver --videos ./clips  # 本地 MP4/MOV（参考 Aerial 视频屏保实现）
```

适配器只负责：下载校验 → `adb install` → 授权（`WRITE_SECURE_SETTINGS` / 通知监听 / 无障碍）→ 验证 Home 是否切换成功。
这样上游项目升级时，Air-TV 不需要跟着改代码，只改版本号。
