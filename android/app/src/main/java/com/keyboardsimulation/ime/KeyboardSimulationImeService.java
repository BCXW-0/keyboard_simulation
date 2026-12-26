package com.keyboardsimulation.ime;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.inputmethodservice.InputMethodService;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;

/** Focus-preserving, memory-only IME; binds the target before starting the countdown. */
public class KeyboardSimulationImeService extends InputMethodService {
    private final Handler handler = new Handler(Looper.getMainLooper());
    private long taskToken, targetEpoch, checkpointEpoch = -1, countdownEnd, nextProgressUpdate;
    private boolean running, paused, countingDown, destroyed, failedCommit;
    private InputConnection activeConnection;
    private RelaySession session;
    private int sessionRevision = -1, displayedRevision = -1;
    private int delaySeconds = 3, intervalMs = 15, runInterval;
    private boolean codeMode, humanize, slowStart = true, runHumanize, runSlowStart, applyingScene;
    private boolean segmentBreak, runSegmentBreak;
    private int segmentStart;
    private String scene = "默认";
    private String status = "准备内容 → 检查目标 → 开始输出";
    private String targetLabel = "尚无目标输入框";
    private TextView targetText, previewText, contentSummary, statusText, phaseText, progressText;
    private TextView delayValue, intervalValue, confirmationText;
    private ProgressBar progress;
    private LinearLayout settings, confirmPanel;
    private Button settingsButton, startButton, pauseButton, stopButton, resumeButton;
    private Button importButton, prepareButton, undoButton, clearButton;
    private CheckBox codeCheck, humanizeCheck, slowCheck, segmentCheck;
    private Runnable pendingConfirmation;

    @Override public void onCreate() {
        super.onCreate();
        SharedPreferences p = getSharedPreferences("relay_settings", MODE_PRIVATE);
        delaySeconds = Math.max(0, Math.min(60, p.getInt("delay", 3)));
        intervalMs = Math.max(0, Math.min(1000, p.getInt("interval", 15)));
        codeMode = p.getBoolean("program", false);
        humanize = p.getBoolean("humanize", false);
        slowStart = p.getBoolean("slow", true);
        segmentBreak = p.getBoolean("segment", false);
        scene = p.getString("scene", "默认");
        if (getWindow() != null && getWindow().getWindow() != null)
            getWindow().getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
    }
    @Override public boolean onEvaluateFullscreenMode() { return false; }
    @Override public void onStartInput(EditorInfo attribute, boolean restarting) {
        super.onStartInput(attribute, restarting);
        cancelRelay("目标已切换，请检查目标与光标后开始。");
        targetEpoch++;
        targetLabel = attribute == null ? "尚无目标输入框"
            : getPackageName().equals(attribute.packageName) ? "内容准备页 · 请切换常用键盘编辑"
            : attribute.inputType == 0 ? "此目标不支持文本提交，请改用普通文本输入框"
            : "目标应用：" + attribute.packageName;
        status = session != null && !session.isComplete()
            ? "目标已切换；原进度保留，请检查光标后选择断点继续。" : "请检查目标与光标，再开始输出。";
        updateUi();
    }
    @Override public void onStartInputView(EditorInfo info, boolean restarting) {
        super.onStartInputView(info, restarting);
        refreshContent(); updateUi();
    }
    @Override public void onFinishInputView(boolean finishingInput) {
        cancelRelay("输入法已隐藏；已提交进度保留。");
        super.onFinishInputView(finishingInput);
    }
    @Override public void onWindowHidden() {
        cancelRelay("输入法已隐藏；已提交进度保留。"); super.onWindowHidden();
    }
    @Override public void onFinishInput() {
        cancelRelay("目标输入已结束；已提交进度保留。"); super.onFinishInput();
    }
    @Override public void onUnbindInput() {
        cancelRelay("目标连接已解除；已提交进度保留。"); targetEpoch++; super.onUnbindInput();
    }
    @Override public void onDestroy() {
        destroyed = true; cancelRelay(null); session = null; releaseViews(); super.onDestroy();
    }
    private void releaseViews() {
        targetText = previewText = contentSummary = statusText = phaseText = progressText = null;
        delayValue = intervalValue = confirmationText = null; progress = null;
        settings = confirmPanel = null;
        settingsButton = startButton = pauseButton = stopButton = resumeButton = null;
        importButton = prepareButton = undoButton = clearButton = null;
        codeCheck = humanizeCheck = slowCheck = segmentCheck = null;
        displayedRevision = -1;
    }
    private void cancelRelay(String reason) {
        boolean wasActive = running;
        taskToken++; handler.removeCallbacksAndMessages(null);
        running = paused = countingDown = false; activeConnection = null;
        if (session != null) session.detachTarget();
        dismissConfirmation();
        if (reason != null && (wasActive || session == null)) status = reason;
        updateUi();
    }

    @Override public View onCreateInputView() {
        cancelRelay(null); releaseViews();
        RelayInputLayout root = new RelayInputLayout(this);
        root.setPadding(dp(12), dp(8), dp(12), dp(8)); root.setBackgroundColor(RelayUi.BACKGROUND);
        int screenHeight = getResources().getDisplayMetrics().heightPixels;
        float fontScale = getResources().getConfiguration().fontScale;
        boolean shortScreen = screenHeight < dp(420);
        int maximumPercent = shortScreen ? (fontScale > 1.3f ? 90 : 85) : 75;
        int preferredMinimum = dp(280) + Math.round(dp(80) * Math.max(0, fontScale - 1));
        int height = Math.min(screenHeight * maximumPercent / 100,
            Math.max(preferredMinimum, Math.min(dp(480), screenHeight * 55 / 100)));
        // InputMethodService.setInputView replaces these layout params with WRAP_CONTENT.
        // Preserve the height budget through minimumHeight so the weighted scroll area still exists.
        root.setPreferredHeight(height);
        root.setLayoutParams(new LinearLayout.LayoutParams(-1, height));
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true);
        LinearLayout content = RelayUi.column(this);
        content.addView(RelayUi.text(this, "键盘中转", 20, true));
        targetText = RelayUi.text(this, targetLabel, 13, false);
        targetText.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE); content.addView(targetText);
        statusText = RelayUi.text(this, status, 14, true);
        statusText.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE); content.addView(statusText);
        content.addView(RelayUi.text(this, "1 准备内容    2 检查目标    3 开始", 14, true));
        prepareButton = RelayUi.button(this, "准备 / 编辑内容", false, v -> openPreparation());
        importButton = RelayUi.button(this, "从剪贴板载入", false, v -> importClipboard());
        RelayUi.row(content, prepareButton, importButton);
        contentSummary = RelayUi.text(this, "", 14, true); content.addView(contentSummary);
        previewText = RelayUi.text(this, "", 15, false); previewText.setTextColor(RelayUi.INK);
        previewText.setPadding(dp(12), dp(8), dp(12), dp(8));
        previewText.setBackground(RelayUi.round(this, 0xFFFFFFFF, 0xFF9AAAC0)); previewText.setMaxLines(4);
        // Read-only preview: no editable view can replace the application's target connection.
        previewText.setFocusable(false); previewText.setTextIsSelectable(false);
        content.addView(previewText, new LinearLayout.LayoutParams(-1, -2));
        undoButton = RelayUi.button(this, "撤销载入 / 清空", false, v -> {
            RelayBuffer.undo(); resetSession(); refreshContent(); setStatus("已恢复上一步内容。");
        });
        clearButton = RelayUi.button(this, "清空内容", false, v -> confirm(
            "清空准备内容和断点？正文可撤销；断点将重置。", () -> {
                RelayBuffer.set(""); resetSession(); refreshContent(); setStatus("已清空；可撤销内容。");
            }));
        RelayUi.row(content, undoButton, clearButton);
        settingsButton = RelayUi.button(this, "", false, v -> {
            settings.setVisibility(settings.getVisibility() == View.VISIBLE ? View.GONE : View.VISIBLE); updateSettings();
        });
        content.addView(settingsButton, new LinearLayout.LayoutParams(-1, -2));
        settings = RelayUi.column(this); settings.setVisibility(View.GONE);
        RelayUi.row(settings,
            RelayUi.button(this, "默认", false, v -> applyScene("默认", 15, false, false)),
            RelayUi.button(this, "表单稳健", false, v -> applyScene("表单稳健", 25, false, true)));
        RelayUi.row(settings,
            RelayUi.button(this, "代码 / IDE", false, v -> applyScene("代码 / IDE", 15, true, false)),
            RelayUi.button(this, "长文稳定", false, v -> applyScene("长文稳定", 20, false, false)));
        settings.addView(RelayUi.text(this, "开始延迟 · 秒（0–60）", 14, true));
        delayValue = RelayUi.text(this, "", 16, true); delayValue.setGravity(android.view.Gravity.CENTER);
        RelayUi.row(settings,
            RelayUi.button(this, "− 1 秒", false, v -> adjustDelay(-1)), delayValue,
            RelayUi.button(this, "+ 1 秒", false, v -> adjustDelay(1)));
        settings.addView(RelayUi.text(this, "单元间隔 · 毫秒（0–1000）", 14, true));
        intervalValue = RelayUi.text(this, "", 16, true); intervalValue.setGravity(android.view.Gravity.CENTER);
        RelayUi.row(settings,
            RelayUi.button(this, "− 5 ms", false, v -> adjustInterval(-5)), intervalValue,
            RelayUi.button(this, "+ 5 ms", false, v -> adjustInterval(5)));
        codeCheck = check("代码模式：换行后清除目标自动缩进", codeMode);
        humanizeCheck = check("节奏轻微浮动（±20%）", humanize);
        slowCheck = check("慢启动：前 16 单元逐步提速", slowStart);
        segmentCheck = check("每 200 单元暂停，人工检查后继续", segmentBreak);
        codeCheck.setOnCheckedChangeListener((button, checked) -> { codeMode = checked; settingChanged(); });
        humanizeCheck.setOnCheckedChangeListener((button, checked) -> { humanize = checked; settingChanged(); });
        slowCheck.setOnCheckedChangeListener((button, checked) -> { slowStart = checked; settingChanged(); });
        segmentCheck.setOnCheckedChangeListener((button, checked) -> { segmentBreak = checked; settingChanged(); });
        settings.addView(codeCheck); settings.addView(humanizeCheck); settings.addView(slowCheck);
        settings.addView(segmentCheck);
        settings.addView(RelayUi.text(this, "输出单元保留常见组合字符 / emoji；进度按已接受的提交请求计数。代码模式需目标支持读取和删除缩进。", 13, false));
        content.addView(settings);
        content.addView(RelayUi.button(this, "切换键盘", false, v -> {
            cancelRelay("已停止。切换常用键盘后可正常编辑。");
            InputMethodManager manager = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
            if (manager != null) manager.showInputMethodPicker();
        }), new LinearLayout.LayoutParams(-1, -2));
        content.addView(RelayUi.text(this, "本地处理 · 正文仅存进程内存 · 隐藏键盘或切换目标立即停止", 12, false));
        confirmPanel = RelayUi.column(this); confirmPanel.setVisibility(View.GONE);
        confirmationText = RelayUi.text(this, "", 14, true);
        confirmationText.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE); confirmPanel.addView(confirmationText);
        RelayUi.row(confirmPanel,
            RelayUi.button(this, "已检查，确认执行", true, v -> {
                Runnable action = pendingConfirmation; dismissConfirmation(); if (action != null) action.run();
            }), RelayUi.button(this, "取消", false, v -> dismissConfirmation()));
        content.addView(confirmPanel); scroll.addView(content);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        // Controls stay visible while preview/settings scroll, including in landscape.
        phaseText = RelayUi.text(this, "准备就绪", 14, true); phaseText.setMaxLines(1);
        phaseText.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        root.addView(phaseText);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setProgressTintList(android.content.res.ColorStateList.valueOf(RelayUi.BLUE));
        root.addView(progress, new LinearLayout.LayoutParams(-1, dp(4)));
        progressText = RelayUi.text(this, "", 12, false);
        if (shortScreen) {
            // Keep room to reach preparation/settings at large font scales in landscape.
            // The fixed phase label and progress bar remain visible; full counts scroll with details.
            content.addView(progressText, 3);
        } else {
            progressText.setMaxLines(1);
            progressText.setEllipsize(android.text.TextUtils.TruncateAt.END);
            root.addView(progressText);
        }
        startButton = RelayUi.button(this, "开始输出", true, v -> startRequested(false));
        pauseButton = RelayUi.button(this, "暂停", false, v -> togglePause());
        stopButton = RelayUi.button(this, "停止", false, v -> cancelRelay("已停止；检查光标后可从已提交断点继续。"));
        resumeButton = RelayUi.button(this, "断点继续", false, v -> startRequested(true));
        RelayUi.row(root, startButton, pauseButton); RelayUi.row(root, stopButton, resumeButton);
        refreshContent(); updateSettings(); updateUi(); return root;
    }
    private CheckBox check(String label, boolean value) {
        CheckBox view = new CheckBox(this); view.setText(label); view.setTextSize(14); view.setTextColor(RelayUi.INK);
        view.setMinHeight(dp(48)); view.setChecked(value);
        view.setButtonTintList(android.content.res.ColorStateList.valueOf(RelayUi.BLUE)); return view;
    }
    private void openPreparation() {
        cancelRelay("请在准备页使用常用键盘编辑，完成后返回目标应用。");
        try {
            Intent intent = new Intent(this, PreparationActivity.class);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT); startActivity(intent);
        } catch (RuntimeException exception) {
            setStatus("无法打开准备页；请在其他应用复制内容，再从剪贴板载入。");
        }
    }
    private void importClipboard() {
        try {
            ClipboardManager clipboard = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            ClipData data = clipboard == null ? null : clipboard.getPrimaryClip();
            CharSequence text = data == null || data.getItemCount() == 0 ? null : data.getItemAt(0).getText();
            if (text == null) { setStatus("剪贴板没有纯文本或当前不可读取。"); return; }
            if (text.length() > RelayBuffer.MAX_LENGTH) {
                setStatus("剪贴板超过 200,000 个 UTF-16 单元，未载入；请分批复制。"); return;
            }
            Runnable load = () -> {
                RelayBuffer.set(text.toString()); resetSession(); refreshContent(); setStatus("已载入。检查预览和目标后开始。");
            };
            if (!RelayBuffer.get().isEmpty() || session != null) confirm("载入将替换准备内容并重置断点；原内容可撤销。", load);
            else load.run();
        } catch (RuntimeException exception) { setStatus("剪贴板暂不可读，请重新复制或打开准备页编辑。"); }
    }
    private void refreshContent() {
        int revision = RelayBuffer.revision();
        if (session != null && sessionRevision != revision) {
            cancelRelay(null); resetSession(); status = "准备内容已修改，原断点已重置。";
        }
        if (previewText == null || displayedRevision == revision) return;
        displayedRevision = revision; String text = RelayBuffer.get();
        int end = Math.min(text.length(), 800);
        if (end > 0 && end < text.length() && Character.isHighSurrogate(text.charAt(end - 1))) end--;
        previewText.setText(text.isEmpty() ? "尚未准备内容。可打开准备页，或从剪贴板载入。"
            : text.substring(0, end) + (end < text.length() ? "\n… 更多内容请在准备页查看" : ""));
        contentSummary.setText(text.isEmpty() ? "内容预览" : "内容预览 · " + text.codePointCount(0, text.length()) + " 码点");
        updateUi();
    }
    private void resetSession() {
        cancelRelay(null); session = null; sessionRevision = -1; checkpointEpoch = -1; failedCommit = false; updateUi();
    }
    private void startRequested(boolean resume) {
        if (running || !targetReady()) return;
        refreshContent();
        if (resume) {
            if (session == null || session.isComplete()) return;
            confirm("将从已确认第 " + session.done() + "/" + session.total() + " 单元继续。"
                + (checkpointEpoch != targetEpoch ? "目标连接已变化。" : "")
                + (failedCommit ? "上次失败的单元可能需重试。" : "")
                + "沿用原任务间隔 " + runInterval + " ms。"
                + "请检查目标和光标，确认当前位置紧接已输出内容。", () -> begin(true));
        } else if (session != null && session.done() > 0) {
            confirm("从头输出会重复已提交内容。请先清理目标或移到新位置；若接着输出，请取消并选择「断点继续」。", () -> begin(false));
        } else {
            int units = RelayText.countUnits(RelayText.normalize(RelayBuffer.get()));
            long seconds = delaySeconds + (long) Math.ceil(units * intervalMs / 1000.0);
            confirm(targetLabel + "\n将输出 " + units + " 个单元，约 " + seconds + " 秒（受目标响应影响）。"
                + (codeMode ? "代码模式会清理换行后的自动缩进。" : "普通文本模式。")
                + "请确认光标位置；建议首次先在准备页载入示例短文试用。", () -> begin(false));
        }
    }
    private void begin(boolean resume) {
        if (destroyed || running || !targetReady()) return;
        InputConnection connection = getCurrentInputConnection();
        if (connection == null) { setStatus("目标连接不可用，请重新点选输入框。"); return; }
        if (!resume) {
            String text = RelayBuffer.get(); if (text.isEmpty()) return;
            session = new RelaySession(text, codeMode); sessionRevision = RelayBuffer.revision();
            runInterval = intervalMs; runHumanize = humanize; runSlowStart = slowStart;
            runSegmentBreak = segmentBreak;
        } else if (session == null || sessionRevision != RelayBuffer.revision()) {
            setStatus("内容已变化，请重新开始。"); return;
        }
        try {
            if (!connection.finishComposingText()) {
                setStatus("目标无法结束现有组合输入，请先完成目标中的编辑后重试。"); return;
            }
        } catch (RuntimeException exception) { setStatus("目标连接已失效，请重新点选输入框。"); return; }
        activeConnection = connection; checkpointEpoch = targetEpoch; session.attachTarget(targetEpoch);
        failedCommit = false; running = true; paused = false; countingDown = delaySeconds > 0;
        segmentStart = session.done();
        countdownEnd = SystemClock.uptimeMillis() + delaySeconds * 1000L;
        final long token = ++taskToken, epoch = targetEpoch;
        setStatus(countingDown ? "即将开始 · 点击停止可立即取消" : "正在输出 · 可随时暂停或停止");
        handler.post(() -> tick(token, connection, epoch));
    }
    private void tick(long token, InputConnection connection, long epoch) {
        if (destroyed || token != taskToken || !running || connection != activeConnection) return;
        if (epoch != targetEpoch || connection != getCurrentInputConnection()) {
            cancelRelay("目标连接已变化，已停止；请检查已提交断点。"); return;
        }
        if (paused) return;
        if (countingDown) {
            long remaining = countdownEnd - SystemClock.uptimeMillis();
            if (remaining > 0) {
                progressText.setText(getString(R.string.countdown_progress, (remaining + 999) / 1000, session.total()));
                handler.postDelayed(() -> tick(token, connection, epoch), Math.min(200, remaining)); return;
            }
            countingDown = false; setStatus("正在输出 · 可随时暂停或停止");
        }
        RelaySession.Step result;
        try {
            result = session.step(epoch, new RelaySession.Output() {
                @Override public boolean commit(String value) { return connection.commitText(value, 1); }
                @Override public boolean clearAutoIndent() { return clearIndent(connection); }
            });
        } catch (RuntimeException exception) { result = RelaySession.Step.FAILED; }
        if (result == RelaySession.Step.FAILED) {
            failedCommit = true;
            cancelRelay(session.hasIndentPending()
                ? "换行已提交，缩进处理失败。检查后从断点继续；不会重复换行。"
                : "目标未确认本次提交，已停止。检查光标后可重试当前断点。"); return;
        }
        if (result == RelaySession.Step.STALE) { cancelRelay("目标已失效，任务停止。"); return; }
        if (result == RelaySession.Step.COMPLETE || session.isComplete()) {
            cancelRelay("输出请求已完成 · 请检查目标内容"); return;
        }
        if (runSegmentBreak && session.done() - segmentStart >= 200 && !session.hasIndentPending()) {
            paused = true; setStatus("本段已提交 200 单元 · 检查目标后点「继续输出」"); return;
        }
        if (SystemClock.uptimeMillis() >= nextProgressUpdate) {
            updateProgress(); nextProgressUpdate = SystemClock.uptimeMillis() + 80;
        }
        long delay = result == RelaySession.Step.CLEANED ? 1 : computeInterval(session.done());
        handler.postDelayed(() -> tick(token, connection, epoch), delay);
    }
    private boolean clearIndent(InputConnection connection) {
        CharSequence before = connection.getTextBeforeCursor(4096, 0);
        if (before == null) return false;
        String text = before.toString(); int newline = text.lastIndexOf('\n');
        // Without a known line boundary, deleting whitespace could erase pre-existing content.
        if (newline < 0) return false;
        int count = text.length() - newline - 1;
        for (int i = newline + 1; i < text.length(); i++)
            if (text.charAt(i) != ' ' && text.charAt(i) != '\t') return false;
        return count == 0 || connection.deleteSurroundingText(count, 0);
    }
    private long computeInterval(int done) {
        double delay = runInterval;
        if (runSlowStart) delay *= done < 8 ? 2.2 - done * .12 : done < 16 ? 1.3 : 1;
        if (runHumanize) delay *= .8 + Math.random() * .4;
        return Math.max(1, Math.round(delay));
    }
    private void togglePause() {
        if (!running || countingDown) return;
        paused = !paused;
        if (paused) { handler.removeCallbacksAndMessages(null); setStatus("已暂停 · 光标保持当前位置后继续"); }
        else {
            segmentStart = session.done();
            setStatus("正在输出 · 可随时暂停或停止");
            final long token = taskToken, epoch = targetEpoch; final InputConnection connection = activeConnection;
            handler.post(() -> tick(token, connection, epoch));
        }
    }
    private boolean targetReady() {
        EditorInfo info = getCurrentInputEditorInfo();
        return info != null && info.inputType != 0 && !getPackageName().equals(info.packageName)
            && getCurrentInputConnection() != null;
    }
    private void updateUi() {
        if (startButton == null || destroyed) return;
        boolean ready = targetReady(), hasContent = !RelayBuffer.get().isEmpty();
        startButton.setEnabled(!running && ready && hasContent);
        startButton.setText(session != null && session.done() > 0 ? "重新开始" : "开始输出");
        pauseButton.setEnabled(running && !countingDown); pauseButton.setText(paused ? "继续输出" : "暂停");
        stopButton.setEnabled(running); resumeButton.setEnabled(!running && ready && session != null && !session.isComplete());
        importButton.setEnabled(!running); prepareButton.setEnabled(!running);
        undoButton.setEnabled(!running && RelayBuffer.canUndo()); clearButton.setEnabled(!running && hasContent);
        settingsButton.setEnabled(!running); setDescendantsEnabled(settings, !running);
        targetText.setText(targetLabel); statusText.setText(status);
        phaseText.setText(running ? countingDown ? "倒计时" : paused ? "已暂停" : "正在输出"
            : session == null ? "准备就绪" : session.isComplete() ? "提交完成" : "已停止 · 进度保留");
        updateProgress();
    }
    private void updateProgress() {
        if (progress == null) return;
        int total = session == null ? 0 : session.total(), done = session == null ? 0 : session.done();
        progress.setMax(Math.max(1, total)); progress.setProgress(done);
        progress.setContentDescription("已提交 " + done + "，共 " + total + " 个输出单元");
        if (!countingDown) progressText.setText(getString(R.string.submitted_progress, done, total,
            session != null && session.hasIndentPending() ? " · 待处理换行缩进" : ""));
    }
    private void setDescendantsEnabled(android.view.ViewGroup group, boolean enabled) {
        if (group == null) return;
        for (int i = 0; i < group.getChildCount(); i++) {
            View child = group.getChildAt(i); child.setEnabled(enabled);
            if (child instanceof android.view.ViewGroup) setDescendantsEnabled((android.view.ViewGroup) child, enabled);
        }
    }
    private void confirm(String message, Runnable action) {
        if (running || confirmPanel == null) return;
        confirmationText.setText(message); pendingConfirmation = action; confirmPanel.setVisibility(View.VISIBLE);
        confirmPanel.post(() -> {
            if (confirmPanel != null) confirmPanel.requestRectangleOnScreen(
                new android.graphics.Rect(0, 0, confirmPanel.getWidth(), confirmPanel.getHeight()), false);
        });
        setStatus("请检查上方确认提示，再执行操作。");
    }
    private void dismissConfirmation() {
        pendingConfirmation = null; if (confirmPanel != null) confirmPanel.setVisibility(View.GONE);
    }
    private void applyScene(String name, int interval, boolean program, boolean jitter) {
        if (running) return;
        applyingScene = true;
        delaySeconds = 3; intervalMs = interval; codeMode = program; humanize = jitter; slowStart = true;
        codeCheck.setChecked(codeMode); humanizeCheck.setChecked(humanize); slowCheck.setChecked(true);
        applyingScene = false; scene = name;
        saveSettings(); setStatus("已应用「" + scene + "」设置；开始延迟 3 秒。");
    }
    private void adjustDelay(int amount) {
        if (!running) { delaySeconds = Math.max(0, Math.min(60, delaySeconds + amount)); scene = "自定义"; saveSettings(); }
    }
    private void adjustInterval(int amount) {
        if (!running) { intervalMs = Math.max(0, Math.min(1000, intervalMs + amount)); scene = "自定义"; saveSettings(); }
    }
    private void saveSettings() {
        getSharedPreferences("relay_settings", MODE_PRIVATE).edit().putInt("delay", delaySeconds)
            .putInt("interval", intervalMs).putBoolean("program", codeMode).putBoolean("humanize", humanize)
            .putBoolean("slow", slowStart).putBoolean("segment", segmentBreak).putString("scene", scene).apply(); updateSettings();
    }
    private void settingChanged() {
        if (!applyingScene) { scene = "自定义"; saveSettings(); }
    }
    private void updateSettings() {
        if (settingsButton == null) return;
        settingsButton.setText(getString(R.string.settings_summary,
            settings != null && settings.getVisibility() == View.VISIBLE ? "收起设置" : "输出设置", scene, intervalMs));
        if (delayValue != null) delayValue.setText(String.valueOf(delaySeconds));
        if (intervalValue != null) intervalValue.setText(String.valueOf(intervalMs));
    }
    private void setStatus(String message) { status = message; updateUi(); }
    private int dp(int value) { return RelayUi.dp(this, value); }
}
