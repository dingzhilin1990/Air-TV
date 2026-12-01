# 安全模型与防变砖

> 本文件里的每一条，都来自真实事故，不是理论推演。

## 1. 四条铁律

1. **优先禁用，不要卸载。** 默认动作是 `pm disable-user --user 0`，还原只需 `pm enable`。
   `pm uninstall` 只在"禁用无效"时才用，且要明白它的代价（第 4 节）。
   —— 这条来自乐视事故：我们当时用 uninstall，才需要装回、才产生 `/data/app` 副本、才崩溃循环。
2. **不删系统文件。** 只用 `pm disable-user`、`pm uninstall --user 0`、`settings put`。
   系统分区只读、APK 从未被删除。
3. **不碰守护类系统服务。** 详见第 3 节禁卸清单。这类包名字平平无奇，卸了直接卡开机。
4. **每批变更后必须过健康门禁。** 不过就回滚该批，绝不带着半死状态继续下一步。

## 2. 三色风险分级

| 等级 | 含义 | 默认行为 |
|---|---|---|
| 🟢 green | 明确的广告/推荐/遥测/预装娱乐应用 | 默认加入计划 |
| 🟡 yellow | 功能类预装（日历、音乐、投屏），删了少个功能 | 需 `--include-yellow` |
| 🔴 red | 可能影响系统功能，需逐项确认 | 需 `--force` 且逐个 `y/N` |
| ⛔ forbidden | 硬编码禁卸，任何参数都不执行 | 直接跳过并告警 |

**red 与 forbidden 的区别**：red 是"你不一定需要，但删了可能有副作用"，用户可自行决定；
forbidden 是"删了电视会坏"，程序层面拒绝，不给绕过的口子。

## 3. ⛔ 禁卸清单（硬编码）

### 通用（任何 Android TV）

```
com.android.systemui            系统 UI，卸了黑屏
com.android.settings            设置
com.android.packageinstaller    安装器
com.android.providers.*         系统 Provider
com.google.android.gms          有 GMS 的机型，卸了全线崩
```

**补齐版（吸收自 CleanYourTV 的 #884 事故清单）**——缺这些，Android 可能根本起不来：

```
android                             框架本体
android.ext.services / .shared      扩展服务（裸名）
com.android.ext.services / .shared  扩展服务
com.android.permissioncontroller    权限控制器
com.google.android.permissioncontroller
com.android.phone                   通信栈
com.android.shell / .systemui / .settings / .tv.settings
com.google.android.overlay.modules.* RRO 覆盖模块
```

> 为什么单独列出来：这些包的**名字都不像系统包**，关键词启发式会把它们判成 yellow，
> 而它们恰恰属于"卸了起不来"那一类。所以必须硬编码，不能靠猜。

### 🏭 工厂 / 测试包：连"点开看看"都不行

```
com.cvte.tv.hkcfac          CVTE 工厂测试
mediatek.factorymenu.ui     MTK 工厂菜单
```

这两个包的危害不是"占内存"，而是**启动即翻转工厂模式标志**，
之后 shell 层无法撤销，只能恢复出厂。所以：

- 永不执行（连 `am start` 都不行）
- 不看、不试、不"确认一下用途"

### 🖥 CVTE 板卡的原厂桌面

```
com.cvte.tv.launcher.*      禁用后可能没有 Home
```

CVTE 板卡（任何 `com.cvte.*` 包存在即判定）上，原厂桌面**默认保留**。
换桌面走 `cmd package set-home-activity`，然后**重启一次**确认 Home 和 ADB 都回来，
再继续别的操作。`airtv reskin` 已内置这条：检测到 CVTE 时强制要求 `--reboot-verify`。

### 乐视 EUI（实战确认）

| 包 | 后果 |
|---|---|
| `com.stv.commonservice` | **卡在开机动画**。`sys.boot_completed` 持续为空，超 6 分钟不完成启动。 |
| `com.stv.appdaemon` | 同上风险；且它是"应用守护"，负责拉起其它系统服务。 |
| `com.stv.systemupgrade` | OTA 服务，卸载可能让系统升级流程阻塞。 |
| `com.stv.deskplatform` | 桌面本体，卸了没有 Home。 |
| `com.stv.systemui` | 系统 UI。 |

> 这三个服务恰好也是**广告回推的执行者**。所以乐视 F55 的正解不是"卸掉它们"，
> 而是"保留它们 + 网关侧阻断域名"。这是能力边界，不要硬刚。

### 小米 PatchWall

```
com.mitv.tvhome         PatchWall 桌面本体（换 Aerial 后可保留，不要卸）
com.mitv.codec.update   解码器更新
com.mitv.cloudcontrol   云控
```

## 4. 还原的两条路径（重要）

### 路径 A：被禁用 → `pm enable`（默认，推荐）

```bash
pm disable-user --user 0 com.stv.bootadmanager   # 关掉
pm enable com.stv.bootadmanager                  # 恢复
```

- 一步到位，不需要知道 APK 路径
- 不产生 `/data/app` 副本，不会有 `oat/lib` 缺失导致的崩溃循环
- **Android 6 也能用**（`install-existing` 在 Android 6 不存在，这条才是通用解）

`airtv apply` 默认就走这条；`airtv restore` 会先查 `pm list packages -d`，
发现包还在只是被禁用，就直接 `pm enable`，不会去重装 APK。

> ⚠️ 陷阱：包被 disable 后 `pm path` **仍然有输出**。
> 所以不能用"路径存在"判断"已还原"，否则会得到假成功的结论。

### 路径 B：被卸载 → 两步装回（有代价）

只有在"禁用不管用"时才走这里（例如包仍在后台被拉起、或必须让包彻底消失）。

**错误做法**（我们踩过）：

```bash
pm install -r --user 0 /system/app/StvAppDaemon/StvAppDaemon.apk
```

`pm install -r` 会把系统 APK **复制到 `/data/app`**，形成 `UPDATED_SYSTEM_APP`。
这个副本**不带 `oat/` 与 `lib/`**，实测导致 `StvAppDaemon` 反复
`FATAL EXCEPTION`，电视弹出「守护服务已停止运行」。

**正确做法**：

```bash
# ① 装回 user0
pm install -r --user 0 /system/app/StvAppDaemon/StvAppDaemon.apk
# ② 立刻删掉刚生成的副本，回到系统原版
pm uninstall com.stv.appdaemon          # 注意：不带 --user 0
```

执行后应满足：

```
pm path com.stv.appdaemon   →  /system/app/StvAppDaemon/StvAppDaemon.apk
dumpsys package | User 0:    →  installed=true
```

`airtv restore` 已内置这两步；手工操作时务必记住。

> 补充：Android 6 **没有** `pm install-existing`（实测 `unknown command`）。
> 需要还原只能用上面的两步法。

## 4.5 动手前：确认救援通道

清理最怕的不是卸错包，是**卸完之后连不上**。

ADB 一旦被关掉或端口不再监听，你就失去唯一的远程救援手段，只剩恢复出厂一条路。

所以每次 `apply` 之前先跑：

```bash
airtv doctor --ensure-adb
```

它检查三项并尽量写回：

| 项 | 期望值 | 作用 |
|---|---|---|
| `settings get global adb_enabled` | `1` | ADB 总开关 |
| `persist.adb.tcp.port` | `5555` | 网络 ADB 端口，重启后保留 |
| `ro.adb.secure` | `1`（正常） | `0` 表示免授权，不安全 |

**写不进去怎么办**：普通电视通常会拒绝 `settings put`。这时不要硬上，
先手动在开发者选项里确认「USB 调试」开着，再开始清理；否则中途出问题无法救援。

> 完整开启方法（含入口被厂商隐藏时的 9 种路径）见 [`ADB-ENABLE.md`](ADB-ENABLE.md)。

## 5. 健康门禁

`apply` 每批执行后立即跑 `verify`，硬指标不过就回滚该批：

```
硬指标（任一失败 → 回滚）
  ├─ sys.boot_completed == 1
  ├─ init.svc.bootanim == stopped
  └─ 桌面进程存在

软指标（扣分，score < 60 → 建议回滚）
  ├─ 焦点不是崩溃对话框
  ├─ FATAL EXCEPTION 计数 <= 3
  ├─ 截图 > 20KB（非黑屏）
  └─ 默认网关可达
```

**回滚批次粒度 = 执行批次**，所以 `--batch` 不要设太大。默认 5，低配电视建议 3。

### 回滚后复验 + 熔断（借鉴 Free My TV 的 Watchdog）

回滚本身也可能失败。所以 `apply` 在回滚一批之后会**再 verify 一次**：

| 复验结果 | 动作 |
|---|---|
| 恢复正常 | 继续下一批；连续失败计数清零 |
| 仍不健康 | **立即中止**，提示 `airtv restore --last` |
| 连续 2 批失败 | **熔断中止**，不再继续尝试 |

这条规则来自一个现实：**"我回滚了"不等于"回滚成功了"**。
只有复验通过才算数，否则就是在赌。

## 5.5 ⚠️ 代理的二次故障：电视断网

`settings put global http_proxy` 是**持久设置**，重启不丢。这意味着：

```
代理进程停了  →  电视所有 HTTP 请求失败  →  表面症状是"电视连不上网"
```

**实测记录（2026-11-11）**：测试期间电视离线 1 小时，`ping` 与 `5555` 全部不可达，
无法远程清除设置，只能等它重新上线后由守候脚本执行 `settings put global http_proxy :0`。

**唯一正确的操作顺序**：

```
1. proxy serve 启动并确认端口可连
2. proxy apply 设置电视代理
3. ……观察 / 测试……
4. proxy revert 清除电视代理     ← 必须先清
5. 再停 proxy serve              ← 后停
```

反了就是"电视断网"，而且人不在电视旁边时无法自救。

**兜底措施**：任何 apply 之后，立刻起一个守候脚本，电视一上线就清代理：

```bash
python auto_revert_proxy.py    # 轮询 6 小时，连上即 revert
```

**判断原则**：如果用户不能保证这台电脑一直开着，**不要用代理方案**。

## 5.6 Home guard：什么时候才能动原桌面

原桌面**不是"装好新桌面"就能禁用的**。判据只有一个：

```bash
dumpsys activity activities | grep mFocusedApp
```

输出必须是新桌面的组件（`<pkg>/<activity>`）。只看"安装成功"或"resolver 有记录"都不算。

顺序（`airtv reskin` 已内置）：

```
记录原 Home → 装新桌面 → 核对签名 → set-home-activity
→ 复核 mFocusedApp →（CVTE）重启一次再复核 → 这时才允许考虑禁用原桌面
```

两个必须知道的例外：

**① Google TV 的 `setupwraith`**
禁用前先查它有没有持有已保存的 Wi-Fi：

```bash
dumpsys wifi | grep cname=
```

如果 `cname=setupwraith` 出现，**禁用它 = 同时失去 Wi-Fi 和 ADB**，这台电视就再也连不上了。

**② 遥控按键助手不要和换桌面同一轮做**
CleanYourTV 有过这样的现场：换桌面 + 启用遥控按键助手一起做，重启后卡在开机动画且 ADB 消失。
一轮只做一件事。

## 5.7 收尾：先清残留，再关 ADB
我们自己撞过两次：

1. `http_proxy` 写进电视后忘了清 → 代理一停，电视直接断网
2. ADB 一直开着 → 5555 明文端口留在局域网上

顺序**绝对不能反**：

```bash
airtv handover                # 只读检查：代理、ADB 开关、网络端口、无线调试
airtv handover --close-adb --yes
```

`handover` 在代理没清干净时会**拒绝**关 ADB，并给出修复命令。
理由很直接：先关 ADB，你就没有远程手段去清代理了。

## 5.8 儿童模式（focus）的额外风险

Focus 会**主动禁用应用**，比清理更需要白名单意识：

- `targets` 只能放娱乐类第三方应用。系统包、禁卸前缀、桌面、`always_allow` 一律被校验拦下
  （`validate_policy` 与 `_refuse` 双重拦截）
- 不在 `windows` 内时默认不限制（`outside_window: "allow"`），避免白天老人看不了电视
- `focus watch` 停了之后，禁用状态**不会自动解除**——这是设计，不是故障；
  恢复用 `focus reset --yes`
- 家长密码用 PBKDF2-SHA256（随机盐 + 20 万次迭代）。但 `reset` **故意不需要密码**，
  防止"密码忘了电视就不能用"。代价是"谁摸到电脑谁就能解"，自己权衡
- 答题页只绑局域网网卡、每进程随机 token、校验 Host（防 DNS rebinding）。
  不要把带 token 的链接发到群里
- 不要在校验失败时强行改 JSON 绕过：`focus status` 会明确列出哪条不对

## 6. 事故复盘：乐视 F55 卡开机

| 阶段 | 发生了什么 |
|---|---|
| 动机 | 想根治开机广告，怀疑 `commonservice` 是回推源头 |
| 操作 | `pm uninstall --user 0` 卸掉 `commonservice` / `appdaemon` / `systemupgrade` |
| 结果 | 重启后卡在开机动画，`boot_completed` 空超 6 分钟，物理屏停在重启界面 |
| 救援 | ADB 仍可用 → 用系统分区 APK 装回三个包 → 删掉副本 → 重启 |
| 二次故障 | 只做了 `pm install -r`，产生缺 `oat/lib` 的副本 → 「守护服务已停止运行」崩溃循环 |
| 最终修复 | 再执行 `pm uninstall <pkg>` 删副本 → 三个包回到 `/system/app` 原版 → 桌面恢复 |
| 教训 | ① 守护服务不能卸 ② 还原必须两步 ③ 卸完必须验证启动 |

**Air-TV 把这三条教训分别固化成了 `forbidden` 规则、`restore` 两步法、`verify` 硬门禁。**

## 7. 回滚决策树

```
电视异常
├─ ADB 还能连？
│  ├─ 能 ──► airtv verify
│  │        ├─ boot_completed=1 ──► 桌面/包级问题 ──► airtv restore --last
│  │        └─ boot_completed 空 ──► 启动被卡 ──► 手动装回守护服务（见第 4 节）
│  └─ 不能 ──► 冷启动：拔电源 30 秒
│              ├─ 能进桌面 ──► 重开 ADB ──► airtv restore --last
│              └─ 仍卡 ──► 恢复出厂（最后手段，会丢数据）
```

## 8. 隐私与合规

- 不采集、不上传任何设备数据；所有日志留在本地 `.airtv/`。
- 不绕过 DRM、不修改固件、不包含厂商 APK。
- 网络 ADB（5555）是明文，用完后 `airtv adb-off` 关闭并撤销授权。

## 9. 免责

修改电视软件可能影响保修。本工具按 MIT "as is" 提供，使用风险自负。
建议先在一台不重要的设备上跑通 `scan → plan → apply` 全流程。
