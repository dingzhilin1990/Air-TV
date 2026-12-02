# XMF-flash-tool 调研：它的设备层值得抄什么

> 仓库：<https://github.com/xmz7891/XMF-flash-tool>
> 调研时间：2026-12-02 · 107★ / 23 fork / C++(Qt) / MIT / 2026-11-08 创建，11-26 还在推

## 1. 它是什么

Windows 上的**可视化刷机工具**：骁龙 EDL、联发科 BROM/Preloader、紫光展锐 FDL、
全志 FEL、晶晨，外加 fastboot 与 ADB 工具箱。跟我们是两个方向：
**它走 USB + 底层刷写协议，我们走网络 ADB + 设备治理**。刷机那一半不能学，也不该学。

## 2. 它的设备层做对的三件事

### ① 把 adb 的原始状态保留下来，并翻译成"你该干什么"

`AdbDevice` 保留 `state` 原值（`device` / `offline` / `unauthorized` / `no permissions`），
而不是只留在线设备。文档里写得很直白：三种失败给三句不同的话。

对照我们自己：`devices()` 只返回在线 serial，`unauthorized` 被当成"没有设备"，
用户看到的是"没有可用设备"——**最该说的那句"去电视上点允许"反而没说**。

### ② 序列号解析有明确策略

- 传了 serial → 用它，不可用就报这个 serial 的状态；
- 没传 → 只有**恰好一台**在线才自动选；
- 0 台或多台 → 中文报错，多台时列出并要求指定。

我们原来是 `devs[0]`，多设备（手机 + 电视同时插着）时会静默选错。

### ③ 超时按操作分层

普通命令 120s、push/pull 300s、sideload 900s。我们 push/pull 原来是 60s，
慢 Wi-Fi 推 50MB 的 APK 会假超时。

## 3. 我们照做了什么（0.3.1）

| 改动 | 说明 |
|---|---|
| 新增 `parse_devices()` / `AdbDevice` / `describe_state()` | 纯函数，可单测；保留原始状态并附中文动作 |
| `ensure()` 改为**抛错并说明原因** | 指定 serial 不可用 / 多台未指定 / 一台没有，三种消息分开 |
| 多设备不再默认取第一台 | 要求 `--serial`，列出所有在线设备 |
| `doctor` 显示设备状态 | 原来只列序列号 |
| `push`/`pull` 超时 60s → 300s | 大 APK 不再假超时 |

## 4. 顺带修掉一个真 bug

读它的设备层时对照我们 `reskin` 的重启复验，发现：

```python
adb.ensure_connected()      # ← 这个方法在 adb.py 里根本不存在
```

外面包着 `except Exception: continue`，异常被吞掉，于是
**`airtv reskin --reboot-verify` 永远卡在"超时未见开机完成"**——从没成功过，也没报错。

修法：改用 `adb.wait_for_device()`（adb 原生 `wait-for-device`，比"每 8 秒自己轮询"更快），
并补了回归测试（假 adb + 假 uptime，验证重启判定能过）。

> 这条是最值钱的收获：**它不是代码问题，是"异常吞掉"的问题**。
> 所有 `except Exception: pass/continue` 都该被怀疑一次。

## 5. 明确不吸收

| 项 | 原因 |
|---|---|
| EDL / BROM / FEL 协议实现 | 刷机范畴，与"可逆治理"定位冲突 |
| SetupAPI 枚举 USB 端口、pnputil 装驱动 | 我们走网络 ADB，不碰驱动 |
| 电量检查后拒绝刷写 | 电视是市电供电，抄了没意义 |
| Qt/QML 的 ToolRegistry 架构 | 我们是 CLI，注册表已经是数据驱动（`launchers.json`） |
| 批量任务队列 | 我们 `apply` 分批 + 门禁已覆盖 |

## 6. 一句话结论

**它的刷机能力学不了，它的"报错要说人话"必须学。**
工具链最贵的不是功能，是用户卡住时那三行提示。
