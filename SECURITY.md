# 安全策略

## 这个工具会碰什么

| 能力 | 影响面 |
|---|---|
| `apply` / `focus` | 通过 ADB 禁用/启用电视上的应用（可逆） |
| `reskin` / `install` | 从网络下载 APK 并安装，写入默认 Home |
| `proxy` | 在本机起 HTTP 代理，并把电视的 `http_proxy` 指向它 |
| `focus serve` | 在本机起局域网 HTTP 服务（答题页），带随机 token |
| `handover` | 关闭电视的 ADB 开关 |

风险最高的三处：**代理未清导致电视断网**、**ADB 5555 长期暴露**、**误禁用系统包导致无法开机**。
这三处都有对应的护栏（`handover`、`SAFETY.md` 第 1/3/5.7 节）。

## 报告漏洞

**不要开公开 Issue。** 用 GitHub 的私有安全报告（Security → Report a vulnerability），
或直接联系维护者。请包含：复现步骤、影响面、你验证过的命令与输出。

## 处理承诺

- 48 小时内确认收到
- 修复前不公开细节；修复后在 `CHANGELOG.md` 记录（不写利用细节）
- 涉及"能导致电视无法开机"的问题按最高优先级处理

## 不在范围内

- 电视厂商固件自身的漏洞（我们只调用公开的 ADB 接口）
- 需要 root / 刷机才能触发的路径（本项目不提供）
- 用户自己把 `http_proxy` 指向不可用地址后断网 —— 这是已知设计代价，见 `docs/SAFETY.md` 5.5

## 给使用者的三条

1. 开完 TV 上的 ADB 后，用完跑 `tvops handover --close-adb`；**5555 是明文端口**。
2. 代理方案必须"先 revert、再停服务"，顺序反了电视会断网。
3. 任何禁用动作前先 `tvops snapshot create`，出问题 `tvops restore --last`。
