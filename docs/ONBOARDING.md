# 上手指南：从零到验收

> 借鉴 MarcoTV 的安装流程设计：**每一步都有可验证的产出，最后有验收清单和一键撤销。**
> 不接受"装完了，应该没问题"。

---

## 第 0 步：确认设备是 Android TV

| 判断 | 方法 |
|---|---|
| 系统是 Android | 设置 → 关于 → 能看到「Android 版本」 |
| 能开 ADB | 设置里有「开发者选项」或工厂菜单 |
| 不是这几种 | 三星 Tizen、LG webOS、Roku、Apple tvOS —— **不支持** |

不确定就先跑：

```bash
python -m tvops discover
```

扫不到设备，说明 ADB 没开或不同网段，先解决这个，别往下走。

---

## 第 1 步：打开 ADB 调试

不同品牌入口不同，以下是已验证/常见路径：

| 品牌 | 路径 |
|---|---|
| 小米 / Redmi | 设置 → 关于 → 连按「产品型号」7 次 → 开发者选项 → 开启「ADB 调试」+「未知来源安装」 |
| 乐视 EUI | 设置 → 关于 → 连按版本号 → 开发者选项 → USB 调试；ADB 常开属性 `persist.adb.tcp.port=5555` |
| TCL / 雷鸟 | 关于 → 本机信息 → 遥控「上下左右」→ 更多 → 开 ADB |
| 索尼 | 关于 → 连按内部版本号 7 次 → 开发者选项 → USB 调试 |
| 海信 / Vidda | 工厂菜单（To Fac M）→ 原生设置 → USB/无线调试（有风险，仅改一次） |
| 其他 | 连按「内部版本号」7 次 → 开发者选项 → USB 调试 |

> 只有「无线调试 + 配对码」的 Android 11+ 设备，需要先 `adb pair` 再 `adb connect`。

**验收点**：电视弹出「允许 USB 调试？」，勾选「始终允许」并确定。

> **找不到「开发者选项」？** 90% 的人卡在这一步。见 [`ADB-ENABLE.md`](ADB-ENABLE.md)：
> 含 9 种绕过隐藏入口的路径、极米等特殊机型的专用方案。
> 也可以直接跑 `tvops adb-guide --brand <品牌>`。

**连上后立刻做**（否则清理中途出问题无法救援）：

```bash
tvops doctor --ensure-adb
```

---

## 第 2 步：连接并读取指纹

```bash
python -m tvops connect 192.168.1.20
python -m tvops probe
```

**验收点**：输出的型号 / Android 版本 / 桌面包名，和电视实际一致。

不一致 → 连错设备了，或型号读不到（部分厂商返回空）。用 `dumpsys window | grep mCurrentFocus` 交叉确认。

---

## 第 3 步：只读扫描（零风险）

```bash
python -m tvops scan --profile profiles/letv-f55.json
```

**验收点**：

- 输出「共 N 个包 🟢x 🟡y 🔴z ⛔w」
- 禁卸包（如 `com.stv.commonservice`）出现在 ⛔ 里
- 你要卸的包出现在 🟢 里

不对 → 换 profile，或 `scan --export my-tv.json` 自建一份。

---

## 第 4 步：生成计划（仍然零风险）

```bash
python -m tvops plan --profile profiles/letv-f55.json --batch 3
```

**验收点**：

- 计划文件生成在 `.tvops/plan-*.json`
- 每个包都有中文用途说明
- 禁卸包被显式"跳过"并列出原因

**人工复核**：逐条看，不认识的包先不卸。`--batch 3` 是保守值，改成 1 更稳。

---

## 第 5 步：执行（第一次务必小批量）

```bash
python -m tvops apply --plan .tvops/plan-xxx.json --yes
```

**验收点**：

- 每批执行后打印 `🩺 [OK] 健康分 xx/100`
- 没有出现 `⚠️ 健康门禁未通过，回滚本批`

出现回滚 → 停下来，看是哪一批、哪个包，单独排查，别继续。

---

## 第 6 步：三层验收（关键）

MarcoTV 有句话说得对：**"能安装"和"能接管 Home"和"重启后还能自动恢复"是三个不同的验收项。**

TVOps 对应三层：

| 层级 | 验收问题 | 命令 | 通过标准 |
|---|---|---|---|
| **L1 执行** | 包真的被卸了吗 | `tvops scan` | 目标包不出现在列表里 |
| **L2 生效** | 电视还能正常用吗 | `tvops verify --report` | 健康分 ≥ 85，无硬指标失败 |
| **L3 持久** | **重启后**还保持吗 | 重启电视 → `tvops guard` | 无 `came_back` / `updated_copy` |

**L3 是最容易被跳过、也最容易翻车的一层。** 乐视的广告就是"L1 通过、L3 失败"。

```bash
# 留一份快照作为基准
tvops snapshot create --profile profiles/letv-f55.json

# 重启电视后
tvops guard            # 看包有没有被装回来
tvops verify --report  # 看系统是否正常
```

---

## 第 7 步：一键撤销

任何时候想回到动手前：

```bash
tvops restore --preview --last    # 先看会发生什么
tvops restore --last              # 执行
tvops verify                      # 确认恢复后系统正常
```

**验收点**：`verify` 健康分回到 100，电视重启后能正常进桌面。

> 还原是两步的（装回 → 删副本），`restore` 已封装。
> 手工执行时必须两步都做，否则会出现「XX 服务已停止运行」的崩溃弹窗。

---

## 常见失败与处理

| 现象 | 原因 | 处理 |
|---|---|---|
| `connect` 超时 | 电视关机 / 待机断网 / 不同网段 | 先 `ping`，再确认同一 Wi-Fi |
| `pm uninstall` 返回 SecurityException | 固件拦截 | 只能改用 `pm uninstall --user 0`（TVOps 已默认） |
| 卸完卡在开机动画 | 卸了守护服务 | 用系统分区 APK 两步装回，见 `SAFETY.md` 第 6 节 |
| 弹「守护服务已停止运行」 | 只做了 `pm install -r`，没删副本 | `pm uninstall <pkg>` 删副本，见 `SAFETY.md` 第 4 节 |
| 广告几天后回来 | 厂商静默回推 | `tvops guard` 检测；根治需网关拦截 |
| 电视连不上网 | 代理设置残留 | `tvops proxy revert`，见 `SAFETY.md` 5.5 |

---

## 动手前的最后检查

```
□ 知道这台电视的型号和 Android 版本
□ 知道怎么进开发者选项（出问题要能关 ADB）
□ 电视旁边有人，能断电重启
□ 已跑过 scan 和 plan，看过要卸的每一个包
□ 已建快照
□ 接受"可能要去恢复出厂"的最坏情况
```

有一项不确定，就先别执行 `apply`。
