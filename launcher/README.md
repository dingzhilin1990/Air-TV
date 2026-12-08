# Air-TV 桌面（launcher）

Flyme 风格的电视桌面。**只做三件事**：看时间、开应用、按 Home 回来。
不联网、不推荐、不占位——没有内容就是没有内容，不放假卡片。

## 现在的状态

| 项 | 状态 |
|---|---|
| 构建 | ✅ `bash launcher/build.sh` → `dist/AirTV-Home.apk`（17 KB） |
| 编译链 | 手工 aapt2 + javac + d8 + apksigner（**不需要 Gradle**） |
| 真机安装 | ⏳ 电视离线，未安装 |
| 真机截图 | ⏳ 同上，见 `preview.html` 设计预览 |

## 设计（对得上代码里的数值）

| 元素 | 规格 |
|---|---|
| 背景 | 明亮：`#EDF4FF → #FBFCFE → #FFFFFF`，右上淡蓝光晕 |
| 时间 | 72sp，`sans-serif-thin`，`#12161C` |
| 日期 | 15sp，`#7A8494` |
| 网格 | 6 列，图标 64dp，圆角 18dp（**图标本身裁圆角**，不是贴方框） |
| 标签 | 11sp，`#12161C`，单行省略 |
| 焦点 | 白卡片 + **2dp 蓝色描边**（`#0A84FF`）+ 10dp 抬升 + 放大 1.06，140ms |
| 图标 | 应用图标由 `PackageManager` 取真实图标并裁圆角；预览里用**矢量图形**（齿轮/盾牌/胶片/音符…），不用汉字占位 |
| 底部 | 11sp `#B9C2CF` 操作提示 |

## 构建

```bash
# 依赖：JDK 8+（有 javac）；.sdk/ 下有 android.jar(API 23) 与 build-tools 34
bash launcher/build.sh
```

`.sdk/` 是临时下载的 SDK 切片（已 gitignore），来源：
`platform-23_r03.zip` + `build-tools_r34-windows.zip`。

**踩过的坑**：javac 21 + build-tools 34 的 d8 会在某些类上抛
`NullPointerException: String.length()`。解决办法是把所有内部类提成同文件顶层类、
并避开 `java.util.Comparator` 的实现类。改动见 `MainActivity.java` 注释。

## 安装与接管

```bash
adb install -r launcher/dist/AirTV-Home.apk

# 1) 能设默认桌面的机器（有 cmd 命令）
adb shell cmd package set-home-activity --user 0 tv.airtv.home/.MainActivity

# 2) 不能设的机器（小米 PatchWall / 乐视 / 无 cmd）→ 用 Guard（无障碍）
airtv reskin install --launcher ... # 不适用：这是我们自己的 APK，直接装
adb shell settings put secure enabled_accessibility_services tv.airtv.home/.GuardService
adb shell settings put secure accessibility_enabled 1
```

Guard 的原理：`GuardService` 监听窗口变化，一旦厂商桌面回到前台，就把 Air-TV 拉回来。
只认白名单里的 OEM 桌面（`com.mitv.tvhome`、`com.stv.deskplatform`、`com.google.android.tvlauncher` 等），
不影响其它应用。

## 卸载 / 回滚

```bash
adb shell settings put secure enabled_accessibility_services ""   # 先关 Guard
adb uninstall tv.airtv.home
# 按主页键选回原桌面（或 cmd package set-home-activity 指回原桌面）
```

## 为什么不用 Gradle

`services.gradle.org` 在当前网络下不可达；而一个单 Activity + 无第三方依赖的桌面，
用 aapt2/d8/apksigner 五个命令就够。构建脚本 40 行，比配 Gradle 快。
