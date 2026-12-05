# 验证范围

> 这份文档回答一个问题：**Air-TV 的每个功能，到底在哪台设备上真实验证过？**
>
> 借鉴 MarcoTV 的 `验证范围.md` 做法：把"真机验证 / 离线验证 / 未验证"分开写，
> 不用"应该可以"含糊过去。

最后更新：2026-11-11

---

## 1. 真机验证

### 1.1 乐视 F55（EUI 8.0 / Android 6 / 无 root）

设备 `<tv-ip>`，MStar mooney，1920×1080。

| 能力 | 验证情况 | 证据 |
|---|---|---|
| `discover` / `connect` / `probe` | ✅ | 型号 F55、Android 6、桌面 deskplatform 均正确读出 |
| `scan` 包分级 | ✅ | 73+ 包正确分类，禁卸包标为 forbidden |
| `snapshot create` | ⏳ | 代码路径已跑，未在真机产出完整快照 |
| `apply` 完整流程 | ⚠️ **部分** | 单包 `pm uninstall --user 0` 已验证成功；**分批 + 门禁 + 自动回滚未端到端跑完**（设备中途离线） |
| `verify` 健康检查 | ✅ | 正确识别 `boot_completed`、`bootanim`、桌面进程、崩溃计数 |
| `restore` 两步法 | ✅ | 装回 + 删副本后，`pm path` 回到 `/system/app`、`installed=true`、崩溃停止 |
| `guard` 漂移检测 | ⚠️ **部分** | 能识别 `/data/app` 副本；归因（谁装的）只靠 logcat 关键词，未做全链路 |
| `dns` 导出 | ✅ | 三种格式输出正确 |
| `proxy` observe | ✅ | 抓到 `stargazer` / `dc` / `ark` / `upgrade-hdtv` / `42.81.254.79` 真实请求 |
| `proxy` block | ✅ | `stargazer` 拦 20+ 次、`dc` 拦多次、`ark` 每 5 秒被拒 |
| 开机广告消除 | ❌ **未达成** | 代理拦截后仍播（本地缓存 + APK 回推），详见 `knowledge/proxy-field-test.md` |

**关键教训**：`apply` 的分批 + 门禁 + 回滚是设计核心，但**没有在真机上完整跑通一轮**。
这是当前最大的验证缺口。

### 1.2 小米电视 4A（Android 6.0.1）

| 能力 | 验证情况 |
|---|---|
| `probe` / `scan` | ✅ 型号与包清单正确 |
| 包分级 | ✅ 小米 PatchWall 相关包被正确标为 keep |
| Aerial 桌面接管 | ✅ 已安装并前台运行（另一项目） |
| Air-TV `apply` | ❌ 未执行（用户选择只盘点不卸载） |

---

## 2. 离线验证（不需要设备）

`tests/test_smoke.py`，**81 项**，全部通过：

| 模块 | 覆盖点 |
|---|---|
| `risk` | 禁卸硬编码、Provider 前缀、关键词分级、profile 覆盖、allowed 矩阵、工厂包禁令、CVTE 桌面、固件包判红 |
| `plan` | 分批边界、禁卸排除、yellow/red 开关、序列化往返、渲染标记 |
| `apply` | `pm disable-user` 输出解析（ok/skip/fail）、默认动作是 disable、计划被改坏也拒绝硬禁包 |
| `sigcheck` | 指纹解析、四种裁决、记录后复验、上游换密钥被识别为 changed |
| `handover` | 代理残留判为硬失败、有残留时拒绝关 ADB、dry-run 不写入 |
| `install` | 五种失败码翻译、缺文件/非 APK 拒绝 |
| `focus` | 时段判定（含跨零点）、配额/解锁次数/放行期优先级、跨天重置、按年级抽题不重复、判分、密码哈希、策略校验（硬禁包/重叠/非法时间）、题库校验 |
| `focus_web` | 真起 HTTP 服务：无 token 返回 403、带 token 出首页、POST /start 跳转到第 1 题 |
| `reskin.preflight` | 厂商 HOME 风险识别（创维/酷开、TCL、小米），纯 Android 机型不误报 |
| 小米电视 4A（MiTV4-ANSM0 / Android 6） | 真机：ADB 授权、扫描 74 包、verify 85 分、截图修复生效；**禁用被固件拒绝**；
`statistic` 完成卸载→装回→清 update 闭环，终点 flags/version/健康分与实验前一致（详见 `docs/knowledge/xiaomi-mitv4a-ansm0.md`） |
| `adb` 设备层 | `devices -l` 状态解析（device/unauthorized/offline/no permissions）、三种失败文案、多设备拒绝、重启复验循环（假 adb） |

**打包与安装（2026-12-01 实测）**：`python -m pip wheel .` 产出
`airtv-0.2.0-py3-none-any.whl`；在干净 venv 里 `pip install` 后，从**任意目录**
执行 `airtv --version` / `airtv reskin list` / `airtv focus bank` 均正常，
说明 `airtv/data/profiles/` 已随包分发且路径解析不依赖仓库结构。
| `dns` | AdGuard / hosts / router / json 四种格式、禁拦域名不生成规则 |
| `model` | DeviceProfile slug、未知字段容错 |

这层验证的是**逻辑正确性**，不验证设备行为。

---

## 3. 完全未验证

| 项 | 风险 |
|---|---|
| `profiles/generic-androidtv.json` | 只做了关键词推导，未在任何通用 Android TV 上跑过 |
| TCL / 海信 / 创维 / 索尼 / 华为等品牌 | 无设备，无数据 |
| **`apply --action disable`（新默认）** | 逻辑与解析已测，但**未在真机跑过**；乐视上 `disable-user` 是否被系统接受未知 |
| **`sigcheck` 在真机的指纹格式** | 只按 `PackageSignatures{[hash]}` 解析，不同 ROM 排版可能有差异 |
| **`handover --close-adb`** | 未真机执行（关掉就无法远程复核，需要人在电视旁） |
| **`install`（通用 APK 安装）** | 失败码翻译已测，但**未真机装过任何 APK** |
| **`focus lock/unlock`（儿童模式）** | 判定与路由已测，**未在真机上禁用/启用过任何应用** |
| **`focus selftest`** | 已用假设备验证全绿/拒绝分支；**未在真机跑过**——这是下一步唯一的必做项 |
| **`focus watch` 长时间运行** | 未跑过 24 小时，内存与状态漂移未知 |
| **手机答题页真机体验** | 只在 127.0.0.1 上验证过路由；手机浏览器渲染与手感未验证 |
| **CVTE 板卡的 `--reboot-verify`** | 无 CVTE 设备 |
| `apply --batch` 的自动回滚分支 | 代码写了，**从未触发过**（没遇到健康检查失败） |
| `guard --heal` | 未在真机执行 |
| `proxy` 在非乐视设备上的表现 | 未知 |
| 手机端 / 单文件发布 | 尚未开发（路线图 v0.3） |
| macOS / Linux 上的 adb 路径处理 | 只在 Windows Git Bash 下跑过 |

---

## 4. 已知未解决问题

| 问题 | 状态 | 说明 |
|---|---|---|
| 乐视开机广告无法根除 | ❌ 未解 | 无 root，守护服务不能卸，回推 + 本地缓存绕不过 |
| 代理依赖电脑常开 | ⚠️ 设计限制 | 代理停止会导致电视断网，见 `SAFETY.md` 5.5 |
| `/fastplay` 缓存无法清除 | ❌ 权限 | root 属主，shell 不可读不可删 |
| 桌面内容推荐无法消除 | ❌ 设计限制 | 走业务主接口，拦了白屏 |
| `apply` 端到端未验证 | ⏳ 待补 | 需要在有设备时完整跑一轮 |
| 广告"彻底消除"不可达 | ⚠️ 事实边界 | 只有"客户端不请求"（如 SmartTube）才彻底；我们做的是网络层+界面层，见 `knowledge/smarttube-notes.md` 第 2 节 |

---

## 5. 如何补充验证

如果你有设备，按这个顺序跑，就能把上表的 ⏳ 变成 ✅：

```bash
# 1. 只读，零风险
airtv doctor
airtv probe
airtv scan --profile profiles/<你的机型>.json

# 2. 生成计划，人工复核
airtv plan --profile profiles/<你的机型>.json --batch 3

# 3. 先拿一个绿色包试单发
airtv apply --plan .airtv/plan-xxx.json --yes    # batch 调小到 1-2

# 4. 验证 + 留快照
airtv verify --report
airtv snapshot create --profile profiles/<你的机型>.json

# 5. 测回滚（关键）
airtv restore --preview --last
airtv restore --last
airtv verify
```

把结果（尤其失败项）提 Issue，附 `airtv verify --report` 生成的 Markdown。
报告里不含 MAC / 序列号，可以直接贴。

---

## 6. 声明原则

1. **没跑过的不写"支持"**，写"未验证"。
2. **跑了一半的写清楚跑到哪一步**（如 `apply` 只验证了单包）。
3. **失败的也写**（如开机广告未消除），失败信息比成功信息更有价值。
4. 所有结论必须能追溯到某次命令输出或日志，不接受"应该没问题"。
