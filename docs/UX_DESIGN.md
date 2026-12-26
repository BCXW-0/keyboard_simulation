# 双端交互设计与验收

本次优化以已有审阅中的功能与体验问题为范围。设计采用视觉分组、渐进呈现、操作可逆和持续状态反馈，用于减少界面中的查找与记忆负担。未开展用户研究，不能将设计原则直接表述为已测得的成功率提升。

## 视觉与交互原则

| 原则 | 实现要求 | 验收方式 |
| --- | --- | --- |
| 视觉分组与阅读顺序 | 内容准备、发送参数、任务控制分区；常用设置优先，高级设置按需打开 | 检查窗口缩小和长文本时主操作与正文是否可见 |
| 识别优于记忆 | 单位和换行/Tab语义就地说明；恢复前显示断点；状态附下一步操作 | 无需查文档即可区分开始、暂停、恢复、停止 |
| Fitts 定律的应用 | Android 操作目标至少 48dp，停止有独立入口 | 测量控件布局；小屏和大字体不依赖密集横排 |
| 明暗与注意层级 | 高对比正文，单个主要开始操作；状态有文字与进度 | 计算实际颜色对比，焦点状态可见 |
| 可逆与错误恢复 | 文本清洗分项预览，可撤销；失败保留最后成功动作的边界 | 测试清洗、替换、停止和重启任务 |
| 状态反馈 | 就绪、预检、倒计时、发送中、已暂停、中断、完成状态有明确文字 | 不把系统提交完成标为目标已保存 |
| 隐私预期 | Windows 正文历史默认关闭，期限和删除可控；Android 正文仅驻留内存 | 检查文件和设置持久化路径 |

计算机视觉相关设计落实在可见信息上：图形与背景分离、对齐、留白、文字和按钮的显著性以及色彩对比。本工具没有引入 OCR、目标内容截图或视觉识别，不据此宣称能核验第三方输入框的实际收件。

## 行为边界

- 两端使用 3 秒启动等待、15 毫秒默认间隔，规范 CRLF/CR 为 LF。随机间隔和慢启动是兼容选项。
- Windows 进度统计“动作”：字符、Enter、Tab 和代码缩进清理分别计数。Android 使用完整 Unicode 文本单元和独立缩进阶段。两端统计单位应在界面标明，不应把不同分母直接比较。
- Windows 的系统注入返回值、Android 的 `commitText` 接受返回值，都无法证明目标应用最终持久保存了正文。
- 输出任务快照独立于后续编辑；旧任务取消后不得回写 UI 或继续提交。中断从最后成功动作继续，失败动作不自动盲重试。
- 恢复时要确认目标。Windows 监测前台/可获得的焦点句柄；应用内部虚拟编辑器未必暴露独立焦点句柄。
- Android 的输入连接结束、解绑、面板隐藏和服务销毁均取消延迟回调。正文和断点不写入偏好；进程被回收后需重新载入正文。
- Unicode 不拆代理对；ZWJ、ZWNJ、变体选择符和 word joiner 保持原样。Unicode code point 与用户感知的字素并非相同计数口径。
- 代码模式依赖目标编辑器的缩进行为，应先短文本测试；某些 IDE 的智能 Home、自动配对、格式化仍可能改变结果。

## 交付时的证据等级

`docs/VALIDATION.md` 记录实际执行的逻辑测试、桌面界面检查、Windows 系统输入验证、Android 构建与 lint。APK 编译通过与手机端实际输入法验证分别记录。TalkBack、Windows 屏幕阅读器、OEM 输入连接、横屏和系统超大字体需要对应运行环境的验证结果，不能用静态检查替代。

## 官方设计依据

- [Android Views 无障碍](https://developer.android.com/guide/topics/ui/accessibility/views/apps-views)：触控目标、标签和可访问性语义。
- [WCAG 文字对比](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)：普通文字 4.5:1、大字 3:1 的对比参照。
- [WCAG 状态反馈](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html)：非打断式状态提示。
- [Microsoft 键盘无障碍](https://learn.microsoft.com/en-us/windows/apps/design/accessibility/keyboard-accessibility)：焦点、键盘顺序与快捷操作。
- [WAI 清晰页面结构](https://www.w3.org/WAI/WCAG2/supplemental/patterns/o2p03-page-structure/)：内容分组和清晰层级。
- [Android 创建输入法](https://developer.android.com/develop/ui/views/touch-and-input/creating-input-method)：输入法、内容编辑与目标连接的关系。

这些来源为设计依据，不构成完整 WCAG 合规或可用性认证。
