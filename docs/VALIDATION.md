# 1.2.0 验证记录

初测于 2026-10-15。发布复核重新执行了 26 项桌面测试、27 项 Android 测试、Android lint 和 debug 构建。系统输入和截图使用初测记录。

## 实际通过的检查

| 层级 | 结果 | 覆盖范围 |
| --- | --- | --- |
| Python 回归 | 26 项通过 | 换行、Unicode 保留、可选清洗、参数有限数/范围、历史过期/原子写失败、焦点切换停发、倒计时暂停/停止、分段确认、失败不重试、旧任务事件隔离、历史状态披露及清理重试 |
| Python 编译 | 通过 | `keyboard_relay.py`、`desktop_ui.py`、`keyboard_relay_gui.pyw` |
| Windows 系统输入 | 2 项集成检查通过 | 自有 Win32 EDIT 控件完整收到中文、emoji、组合字符、ZWJ、Enter 和字面 Tab；同窗口原生输入框切换后，下一动作未发送 |
| Windows 界面 | 实际 Tk 窗口截图与布局检查通过 | 1040×820、860×680、800×620；主按钮全部在窗口内，正文区域至少 100px；高级设置独立打开，键盘焦点可返回 |
| Windows EXE | 构建及启动通过 | PyInstaller 6.16.0；独立程序使用隔离的空配置目录，成功创建主窗口，随后关闭并清理测试进程 |
| Android 纯 Java | 10 项通过 | Unicode 单元、连接代次、失败断点、空白行与末尾换行、换行/缩进两阶段、可撤销清洗 |
| Android 框架模拟 | 17 项通过 | Robolectric 4.14.1、API 33、NATIVE 绘制；6 种生命周期入口、连接变化、倒计时取消重启、暂停、失败边界、预检、大字体/横屏、真实 `setInputView` 的 WRAP_CONTENT 宿主测量，以及准备页键盘/系统栏 Insets 计算 |
| Android 构建及 lint | 通过，lint 无问题 | Java 17、Gradle 8.7、AGP 8.6.1、SDK 35、Build Tools 35.0.0；`testDebugUnitTest`、`lintDebug`、`assembleDebug` |

共 53 项逻辑/框架测试通过，另有 Windows 系统输入和布局检查。CI 工作流已加入仓库；本记录是本地执行结果。

## 本机构建产物（不随源码分发）

- `release/keyboard_simulation_windows.exe`
- `release/keyboard_simulation_android-debug.apk`
- 同目录的 `.sha256` 和 `build-receipt.json`

Android APK 使用本地 debug 签名。正式发布需配置发布签名。产物哈希由打包脚本从实际二进制计算；源文件哈希记录在 `source-receipt.json`。

## 界面证据

所有预览仅含合成示例正文；Windows 截图使用不会发送输入的后端，保持用户配置和历史隔离。Android PNG 是实际 View 在 Robolectric 原生图形运行时绘制的结果，属于框架模拟证据。

- [Windows 主界面](screenshots/windows-default.png)
- [Windows 最小窗口](screenshots/windows-advanced-compact.png)
- [Windows 高级设置](screenshots/windows-settings.png)
- [Android 输入法](screenshots/ime-390dp-font100.png)
- [Android 内容准备页](screenshots/preparation-390dp-font100.png)
- [Android 横屏双倍字体](screenshots/ime-landscape-font200.png)
- [Android 系统 WRAP_CONTENT 宿主](screenshots/ime-system-host-wrap-content.png)

小屏与横屏回归同时要求主操作触控区域至少 48dp、控件不越界、滚动内容视口至少 72dp。首次截图发现横屏滚动区过小，已将详细状态与短屏计数移入滚动区域，固定区保留简短状态、进度条及主控制。

视觉采用图底分离、对齐、明确主次、按需呈现和操作可逆。Android 正文/次要正文/主按钮配色按相对亮度公式计算的对比度分别约为 14.06、5.98、7.85；这些是设计和颜色检查，完整无障碍验收仍需实际辅助技术参与。依据见 [交互设计](UX_DESIGN.md) 与 [Android 设计记录](../android/docs/DESIGN_AND_VERIFICATION.md)。

## 已知的目标兼容边界

- 在本机隔离的 Tk/Tcl 目标测试中，emoji 后的输入出现截断；相同系统输入在原生 EDIT 控件中完整收到。改变 UTF-16 事件批次未改善该 Tk 目标现象。使用第三方应用前应先短文本测试；系统调用成功不等于目标完整收件。
- Windows 保护前台窗口和系统暴露的焦点控件；浏览器、Tk 等框架的内部虚拟字段不一定有独立原生句柄。断点继续要求回到原目标窗口和输入位置。
- Windows 部分发送失败时禁用自动续打并提示核对，因为系统可能已经接受部分事件。Android 的失败提交同样保留边界，由用户检查后确认重试。
- Android Unicode 分组覆盖常见组合文字、emoji 和旗帜；它是保守的文本单元算法，不能宣称完全实现全部 Unicode UAX #29 规则。
- 代码模式仍受目标 IDE 的自动配对、智能 Home、格式化及读写缩进支持影响，须在目标中短测。

## 设备验收范围

本轮没有在真实 Android 手机/OEM 输入框上安装并验证，也没有完成 TalkBack、Windows 屏幕阅读器和高 DPI 显示设置的实测。API 35 准备页的系统栏/键盘 Insets 已实现并通过计算回归；API 33 框架模拟不能替代 Android 15 真机窗口行为。

macOS/Linux 后端保留；本轮对应 CI 已定义，实际运行证据限于 Windows。

## 复现入口

```powershell
python -m unittest discover -s tests -v
python scripts/capture_desktop_preview.py
python scripts/verify_windows_runtime.py
cd android
.\gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug --no-daemon
```

首次 Robolectric 测试会下载 Android 运行时；本机首次运行约四分钟，缓存后的完整 Android 检查约一分钟。安装包整理命令及 SDK 配置见根目录 README。
