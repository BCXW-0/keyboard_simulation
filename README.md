# Keyboard Simulation 1.2.0

本地键盘中转输入工具：Windows 通过系统键盘接口发送文本，Android 通过原生输入法向当前编辑器提交文本。

## 本次更新

- Android 在输入连接切换、面板隐藏、解绑和服务销毁时取消旧任务；正文准备页与输入法发送面板分离。
- Unicode 代理对保持完整；Android 将常见组合字符、emoji 连接序列和旗帜组成完整提交单元。
- Windows 使用单一热键采集路径、独立发送状态机和 UI 事件队列；焦点变化先暂停，再等待人工恢复。
- 两端采用清晰的准备、参数、任务控制区域，常用操作优先；高级参数按需打开，状态附带可执行提示。
- 清洗可预览、可撤销，默认仅规范换行；保留有语义的 ZWJ、ZWNJ 和 word joiner。
- Windows 正文历史默认关闭，可单条删除并设保留期限；配置与历史原子写入。Android 正文仅保存在当前进程内存。
- 失败不盲目重复发送；显示最后成功动作的断点，并在恢复前要求检查目标位置。

## Windows 使用

有 Python 3.12 和 Tkinter 时，双击 `run.bat`，或：

```powershell
py -3 keyboard_relay.py
```

本仓库发布源代码。按下方构建说明生成独立程序后，可用打包脚本将它整理到 `release/`。

![Windows 默认界面](docs/screenshots/windows-default.png)

1. 输入或导入正文，选择场景。默认等待 3 秒，间隔 15 毫秒。
2. 先用短文本测试目标应用；检查换行、Tab 和代码缩进效果。
3. 预检后开始，在倒计时内切到目标输入位置并松开修饰键和鼠标键。
4. `F8` 暂停/继续，`Esc` 停止。点击界面中的继续会留出重新切换目标的时间。
5. 窗口或可获取的原生焦点控件变化时暂停。切回原目标后继续；断点继续需回到原目标；换目标时请停止任务并重新准备剩余文本。

换行选择 Enter 可能提交单行表单；Tab 按键可能移动焦点。预检中检查这两项。代码模式用按键清除换行后的自动缩进，目标 IDE 的智能 Home、自动配对和格式化可能影响效果，应先测试。

Windows 进度为系统已接受的发送动作数，不代表目标应用已保存。部分失败的动作可能已发送一部分；恢复前应检查目标中的实际文本和光标。

## Android 使用

1. 执行下方 Android 构建步骤，在测试机安装 `android/app/build/outputs/apk/debug/app-debug.apk`，打开「键盘中转 · 内容准备」。
2. 在准备页用常用键盘编辑，或从剪贴板载入。正文留在当前进程内存。
3. 在系统设置启用「键盘中转」输入法。
4. 回到目标 App，点选输入框，切到中转输入法。
5. 检查目标应用、内容预览和参数后开始；暂停、停止和断点恢复均在面板操作。

正文编辑放在独立页面，避免 IME 内的文本编辑框干扰目标连接。系统结束进程后正文和断点不保留。输入法面板隐藏或目标连接改变会停止旧任务，返回后必须人工恢复。安装包是本地 debug 签名，用于试用验证；正式分发仍需配置发布签名。

更多说明见 [android/README.md](android/README.md)。

## 隐私与文件

- 不上传正文，不自动读取目标正文。Android 代码模式仅在换行后读取光标前的有限片段以检查空白缩进。
- Windows 设置和可选正文历史位于 `~/.keyboard_simulation/`。正文历史为本地明文；关闭保存不会自动删除先前记录，使用历史删除操作清理。
- Android 偏好只保存参数，正文、撤销内容和断点不写入偏好或文件。准备页禁止系统保存正文视图状态。
- 剪贴板只由用户点击后载入；本程序不会将正文自动放入系统剪贴板。

## 开发与验证

```powershell
python -m unittest discover -s tests -v
python -m py_compile keyboard_relay.py desktop_ui.py keyboard_relay_gui.pyw
```

Windows 独立程序：

```powershell
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name keyboard_simulation_windows keyboard_relay_gui.pyw
```

Android（Java 17、Android SDK 35、Build Tools 35.0.0）：

```powershell
cd android
.\gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug --no-daemon
```

Gradle 8.7 Wrapper 已固定发行包 SHA-256。将 SDK 路径放入不跟踪的 `android/local.properties`，或配置 `ANDROID_HOME`。首次构建需要下载依赖。

可选的 Windows 实际系统输入检查：

```powershell
python scripts/verify_windows_runtime.py
```

它短暂打开并聚焦自有测试窗口，验证真实 Unicode、Enter、Tab 和同窗口焦点切换保护；不会向既有用户应用发送文本。

整理已构建产物与 SHA-256：

```powershell
.\scripts\package_releases.ps1
```

脚本只整理存在的 Windows EXE 和 Android debug APK，不创建未构建平台的假产物。macOS/Linux 保留 pynput 后端，需在相应系统安装 `requirements.txt` 并验证；本次 Windows 构建不能代替其他桌面平台验证。

具体证据见 [验证记录](docs/VALIDATION.md)，界面设计依据及边界见 [交互设计](docs/UX_DESIGN.md)。

## 主要文件

| 文件 | 作用 |
| --- | --- |
| `keyboard_relay.py` | 纯文本处理、参数校验、系统后端和发送状态机 |
| `desktop_ui.py` | 桌面 Tkinter 界面与主线程事件处理 |
| `android/app/src/main/java/com/keyboardsimulation/ime/` | 内容准备页、输入法服务和纯 Java 核心 |
| `tests/` | 桌面逻辑、失败恢复与焦点回归 |
| `.github/workflows/verify.yml` | 桌面逻辑矩阵与 Android 构建检查 |
