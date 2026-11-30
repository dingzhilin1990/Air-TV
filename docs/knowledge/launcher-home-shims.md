# 第三方桌面接管 HOME 的三种解法

> 这是把 Quiet TV 的厂商适配拆开看之后，整理出的通用工程知识。
> 代码没抄，结论来自它的模块划分（`home-proxy` / `coocaa-home-shim` / `xiaomi-home-helper` /
> `relay` 构建模式）+ 我们在乐视 F55 上的部分实测。

## 1. 现象

装好第三方桌面、`cmd package set-home-activity` 也返回成功，**按遥控器 HOME 键却回到原桌面**。
重启后更明显：直接进厂商桌面。

## 2. 原因（三层，逐层收紧）

| 层 | 机制 | 表现 |
|---|---|---|
| ① Android 解析 | HOME 是普通 intent，最终选谁由 PreferredActivity / 默认优先级决定 | `set-home-activity` 能改，但可能被固件重置 |
| ② 厂商固件 | 只接受**自家签名**的 HOME 声明，或把默认 HOME 写死在系统服务里 | TCL 上第三方桌面声明 HOME 会被忽略（Tigris 因此出 Guard 版） |
| ③ HOME 键被劫持 | 遥控器 HOME 不走系统 intent，而是厂商服务自己处理 | 桌面在前台，按 HOME 仍跳回厂商界面 |

只解决 ① 是不够的。这也是为什么"装完能用一会儿，重启就回去了"。

## 3. 三种解法

### 解法 A：`set-home-activity`（最干净，覆盖 ①）

```bash
cmd package set-home-activity <pkg>/<activity>     # Android 7.0+（API 24）
```

- 优点：不需要额外权限，不装额外组件
- 缺点：**Android 6 及以下没有这个命令**；对 ②③ 无效
- 配套：改完重启一次，确认 HOME 和 ADB 都回来（CVTE 板卡尤其）

### 解法 B：不声明 HOME + 前台守护（绕开 ②）

桌面 APK 不声明 `CATEGORY_HOME`，改用无障碍/前台服务在 HOME 被按下后把自己顶回前台。

- 代表：Aerial 的 Guard 版、Tigris 的 `guard` 变体（其 README 明说：TCL 只接受自家签名的 HOME 声明）
- 优点：不受签名校验限制
- 缺点：依赖无障碍授权（部分固件会撤销）、有被杀风险、按 HOME 时会有一次可见跳转
- 我们的注册表已用 `variant: guard` 表达这种"兼容性降级"，不是功能差异

### 解法 C：HOME 中转 / shim（同时解决 ②③）

装一个**极小的、能通过厂商校验的壳**，它声明 HOME；收到 HOME 后立刻把目标桌面拉到前台。

- Quiet TV 的做法：`relay` 构建模式 + `home-proxy`，另有 `coocaa-home-shim`（创维/酷开）、
  `xiaomi-home-helper`（小米），并把厂商包名直接编进构建（`com.coocaa.quiettv`、`com.ts.launcher`）
- 优点：在固件把 HOME 绑死给"自家包名"的机型上，这是唯一可行的路
- 缺点：多一个常驻组件；壳被杀 = HOME 失效；每个厂商要单独适配

## 4. 代价对比

| | A set-home | B 不声明 HOME | C shim |
|---|---|---|---|
| 额外组件 | 无 | 无 | 有（壳） |
| 额外权限 | 无 | 无障碍 | 视固件 |
| Android 6 | ❌ 无命令 | ✅ | ✅ |
| 绕过签名校验 | ❌ | ✅ | ✅（厂商包名） |
| 被杀风险 | 无 | 中 | 中 |
| 可逆 | 一条命令 | 卸桌面即可 | 要连壳一起卸 |

## 5. 怎么判断自己属于哪种情况

```bash
# ① 按 HOME 之前
adb shell dumpsys activity activities | grep mFocusedApp

# ② 按一下遥控器 HOME（或在电脑上 input keyevent 3）
adb shell input keyevent 3

# ③ 再查一次
adb shell dumpsys activity activities | grep mFocusedApp

# ④ 看当前默认 HOME 解析到谁
adb shell cmd package resolve-activity --brief -a android.intent.action.MAIN \
  -c android.intent.category.HOME
```

- 前后都是新桌面 → 已接管，不用管
- 前后都是厂商桌面 → 属于 ② 或 ③，需要 Guard 或 shim
- `resolve-activity` 指向新桌面但实际回到厂商 → 属于 ③（HOME 键被劫持）

## 6. 我们已做 / 未做

**已做**

- `reskin preflight` 检测创维/酷开（`com.coocaa.*`、`com.skyworth.*`）、TCL、小米
  （`com.mitv.*`、`com.xiaomi.*`、`com.miui.*`），装桌前给出警告
- `reskin install` 已支持 `--variant guard`，并在签名校验失败时直接提示换 Guard
- CVTE 板卡强制 `--reboot-verify`：重启后复核 Home 与 ADB

**未做**

- shim（解法 C）需要构建 APK，本机无 Android SDK，做了也无法验证
- 各厂商的具体包名/版本差异没有真机数据

## 7. 未验证声明

- TCL、创维/酷开、小米的具体限制**来自 Quiet TV 的代码结构与文档，以及 Tigris 的 README**，
  我们**没有在这三类机型上真机验证过**
- 乐视 F55 上验证过的是：`am start -a MAIN -c HOME` 可用、`set-home-activity` 在 Android 6 不存在
- 如果你在某个机型上跑通了，把 `preflight` 输出和 HOME 前后对比贴到 `docs/VERIFICATION.md`，
  这份文档就多一条实证
