# v0.2.0 发布说明

首个公开版本。**无 root、全程可逆、每步可验证。**

## 装

```bash
pipx install tvops      # 或 pip install --user tvops
tvops --version
```

零第三方依赖，Python 3.10+。也可 clone 后 `python -m tvops`。

## 能干什么

19 个命令，按"治理流程"排：

| 阶段 | 命令 |
|---|---|
| 连上 | `discover` `connect` `probe` `doctor` |
| 看清 | `scan`（三色分级） `dns`（网关规则） `proxy`（本机代理取证） |
| 计划 | `plan`（默认 dry-run） |
| 动手 | `apply`（默认 `disable`，分批 + 门禁 + 自动回滚） `reskin`（换桌面） `install` |
| 验证 | `verify`（三层验收） `sig`（签名指纹） |
| 善后 | `snapshot` `restore` `guard` `handover`（收尾 + 关 ADB） |
| 可选 | `focus`（儿童模式：限时 + 答题解锁） |

## 三个关键设计

1. **默认 `disable` 不是 `uninstall`**：`pm disable-user` 一条 `pm enable` 就回来，不产生 `/data/app` 副本。
2. **硬禁清单双层防护**：策略校验 + 执行前再拦一次，计划文件被改坏也拒绝碰系统包。
3. **收尾有闸门**：`handover` 在代理没清时拒绝关 ADB——顺序反了就再也连不上。

## 验证状态（说实话）

- 离线：81 项测试全绿；19 命令 flag 与输出经基线比对
- 打包：wheel 在干净 venv 安装后，从任意目录可运行
- 真机：乐视 F55 部分完成；`apply` / `focus` / `install` / `handover --close-adb` **未跑全链路**
- 未验证机型：TCL / 创维 / 小米 / 索尼 / 华为

详细边界见 `docs/VERIFICATION.md`，不要当成"全平台可用"。

## 已知限制

- 无 root 时开机广告不能根除（回推 + 本地缓存绕不过）
- 代理方案要求电脑常开
- `focus` 做不到"视频中途弹题"，只能到点中断（安卓无强制暂停第三方播放器的公开 API）

## 致谢

思路来自 CleanYourTV / Aerial / UAD / Free My TV / MarcoTV / SmartTube / PoHW / Quiet TV。
只借鉴设计与踩坑记录，代码全部自写，未引入任何第三方 APK 或题库。
