# Android 原生输入法 1.2.0

正文准备与发送分为两个页面：启动器中的准备页用常用键盘编辑；系统输入法面板预览正文、调整参数并向当前目标提交。这样不会在 IME 内再放一个正文 EditText 抢占目标。

## 使用

1. 安装 APK，打开准备页，在系统设置启用输入法。
2. 用常用键盘输入正文或手动载入剪贴板，检查后返回目标 App。
3. 点选目标输入框，再切到 Keyboard Simulation。
4. 检查预览、目标和输出设置后开始；面板提供暂停、停止、断点继续。
5. 编辑或重新载入正文会使旧任务断点失效；内容没有改变时，连接切换后保留已提交边界，并要求人工确认位置。

默认等待 3 秒、间隔 15ms。暂停期间没有循环轮询的发送回调；停止会立即取消延迟任务。面板隐藏、编辑器结束、连接解绑和服务销毁都会使旧任务 token 失效。

Unicode 发送单元包含常见组合字符、emoji ZWJ 序列、肤色修饰和旗帜；它与 UTF-16 长度不同。代码模式把换行提交与缩进清理分成两个断点阶段，避免清理失败时重复换行。它只删除已观察到的新行空白，缺少行边界或发现非空白时停止供检查。

## 内容与隐私

- 正文和撤销内容只在进程内存，系统回收进程后丢失；不保存在 SharedPreferences、savedInstanceState 或文件。
- 参数可保存，正文不随设置落盘；剪贴板只在用户操作时读取纯文本。
- 准备页支持规范换行、清洗预览与撤销；有语义的连接字符始终保留。
- 输入法使用 `commitText` 的接受返回值推进断点；这不代表目标应用已经持久保存。

## 构建

需要 Java 17、Android SDK Platform 35 和 Build Tools 35.0.0。Gradle Wrapper 8.7 已包含发行包哈希校验。

```powershell
.\gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug --no-daemon
```

Unix 使用 `./gradlew`。SDK 路径配置在 `local.properties` 或 `ANDROID_HOME`；本地配置不提交。

产物：`app/build/outputs/apk/debug/app-debug.apk`。这是 debug 签名 APK；正式发布需要独立配置签名。自动化逻辑测试和 lint 不替代真机上的输入法切换、OEM 编辑器、TalkBack、横屏及超大字体验证。
