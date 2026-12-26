package com.keyboardsimulation.ime;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.Build;
import android.provider.Settings;
import android.text.Editable;
import android.text.InputType;
import android.text.InputFilter;
import android.text.TextWatcher;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** Regular editor screen: editing here never takes over the target connection inside the relay IME. */
public final class PreparationActivity extends Activity {
    private EditText editor;
    private TextView summary;
    private TextView message;
    private Button undo;
    private boolean updating;
    private LinearLayout cleanPanel;
    private CheckBox removeBom, removeZeroWidth, trimEnds;
    private TextView beforePreview, afterPreview, cleanSummary;
    private String cleanSource;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        LinearLayout root = RelayUi.column(this);
        root.setBackgroundColor(RelayUi.BACKGROUND);
        root.setPadding(dp(16), dp(12), dp(16), dp(12));
        if (Build.VERSION.SDK_INT >= 35) root.setOnApplyWindowInsetsListener((view, insets) -> {
            applyPreparationInsets(view, insets);
            return insets;
        });
        root.addView(RelayUi.text(this, "准备输出内容", 24, true));
        root.addView(RelayUi.text(this, "先用常用键盘编辑，再返回目标应用，选择「键盘中转」并开始。", 14, false));

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        LinearLayout content = RelayUi.column(this);
        TextView editorLabel = RelayUi.text(this, "内容 · 仅保存在当前进程内存", 14, true);
        content.addView(editorLabel);
        editor = new EditText(this);
        editor.setId(View.generateViewId());
        editorLabel.setLabelFor(editor.getId());
        editor.setTextSize(16);
        editor.setTextColor(RelayUi.INK);
        editor.setHintTextColor(RelayUi.MUTED);
        editor.setBackground(RelayUi.round(this, 0xFFFFFFFF, 0xFF66778D));
        editor.setPadding(dp(12), dp(12), dp(12), dp(12));
        editor.setMinLines(6);
        editor.setGravity(android.view.Gravity.TOP | android.view.Gravity.START);
        editor.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        editor.setHint("在此输入，或点击下方从剪贴板载入");
        editor.setFilters(new InputFilter[] {(source, start, end, dest, dstart, dend) -> {
            if (dest.length() - (dend - dstart) + (end - start) <= RelayBuffer.MAX_LENGTH) return null;
            if (message != null) message.setText(R.string.input_too_long);
            return dest.subSequence(dstart, dend);
        }});
        editor.setSaveEnabled(false);
        editor.setFreezesText(false);
        if (Build.VERSION.SDK_INT >= 26)
            editor.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        editor.setText(RelayBuffer.get());
        content.addView(editor, new LinearLayout.LayoutParams(-1, -2));
        summary = RelayUi.text(this, "", 14, false);
        content.addView(summary);
        Button paste = RelayUi.button(this, "从剪贴板载入", false, v -> importClipboard());
        Button normalize = RelayUi.button(this, "规范换行", false, v -> {
            replaceText(RelayText.normalize(editor.getText().toString()));
            message.setText("已统一换行格式。连接符和行尾空白保持原样；可撤销。");
        });
        RelayUi.row(content, paste, normalize);
        Button clean = RelayUi.button(this, "预览清洗选项", false, v -> {
            cleanSource = editor.getText().toString();
            cleanPanel.setVisibility(View.VISIBLE);
            updateCleanPreview();
            message.setText("先勾选需要的处理，再比较原文与结果；应用前正文保持不变。");
        });
        content.addView(clean, new LinearLayout.LayoutParams(-1, -2));
        cleanPanel = makeCleanPanel();
        content.addView(cleanPanel);
        undo = RelayUi.button(this, "撤销修改", false, v -> {
            RelayBuffer.undo();
            reloadText();
            message.setText("已恢复上一步内容。");
        });
        Button clear = RelayUi.button(this, "清空（可撤销）", false, v -> {
            replaceText("");
            message.setText("已清空；可撤销。进程退出后内容不保留。");
        });
        RelayUi.row(content, undo, clear);
        content.addView(RelayUi.button(this, "载入示例短文（可撤销）", false, v -> {
            replaceText("你好，键盘中转！\nTest 123 😀 e\u0301");
            message.setText("已载入示例短文。请返回目标应用的空白输入框测试，再载入正式内容。");
        }), new LinearLayout.LayoutParams(-1, -2));
        message = RelayUi.text(this, "不写入文件、日志或系统剪贴板；系统结束进程后正文会丢失。", 14, false);
        message.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        content.addView(message);
        RelayUi.row(content,
            RelayUi.button(this, "启用输入法", false, v -> startActivity(new Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))),
            RelayUi.button(this, "选择常用键盘编辑", false, v -> {
                InputMethodManager manager = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
                if (manager != null) manager.showInputMethodPicker();
            }));
        scroll.addView(content);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        root.addView(RelayUi.button(this, "内容已准备 · 返回目标应用", true, v -> finish()), new LinearLayout.LayoutParams(-1, -2));
        setContentView(root);
        editor.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence text, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence text, int start, int before, int count) {
                if (!updating) {
                    RelayBuffer.set(text.toString());
                    if (cleanPanel != null) cleanPanel.setVisibility(View.GONE);
                }
                updateSummary();
            }
            @Override public void afterTextChanged(Editable text) {}
        });
        updateSummary();
    }

    private void importClipboard() {
        try {
            ClipboardManager clipboard = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            ClipData data = clipboard == null ? null : clipboard.getPrimaryClip();
            if (data == null || data.getItemCount() == 0) {
                message.setText("剪贴板为空或当前不可读取。");
                return;
            }
            CharSequence text = data.getItemAt(0).getText();
            if (text == null) { message.setText("剪贴板中没有纯文本，请先复制文本。"); return; }
            if (text.length() > RelayBuffer.MAX_LENGTH) {
                message.setText(R.string.clipboard_too_long); return;
            }
            replaceText(text.toString());
            message.setText("内容已载入。检查后返回目标应用并切换到中转输入法。");
        } catch (RuntimeException exception) {
            message.setText("当前无法读取剪贴板，请直接在编辑区粘贴。");
        }
    }

    private LinearLayout makeCleanPanel() {
        LinearLayout panel = RelayUi.column(this);
        panel.setVisibility(View.GONE);
        panel.setPadding(dp(12), dp(8), dp(12), dp(8));
        panel.setBackground(RelayUi.round(this, 0xFFFFFFFF, 0xFF9AAAC0));
        panel.addView(RelayUi.text(this, "清洗预览 · 默认只统一换行", 16, true));
        removeBom = cleanOption("删除 BOM（U+FEFF）");
        removeZeroWidth = cleanOption("删除零宽空格（U+200B）");
        trimEnds = cleanOption("删除行尾空格 / Tab");
        panel.addView(removeBom); panel.addView(removeZeroWidth); panel.addView(trimEnds);
        panel.addView(RelayUi.text(this, "ZWJ、ZWNJ 与连接符保留。行尾空白可能影响 Markdown / 代码；仅选择你确认需要的选项。", 13, false));
        cleanSummary = RelayUi.text(this, "", 13, true); panel.addView(cleanSummary);
        panel.addView(RelayUi.text(this, "原文（· 空格，⇥ Tab，↵ 换行）", 14, true));
        beforePreview = RelayUi.text(this, "", 14, false); beforePreview.setMaxLines(6); panel.addView(beforePreview);
        panel.addView(RelayUi.text(this, "清洗后", 14, true));
        afterPreview = RelayUi.text(this, "", 14, false); afterPreview.setMaxLines(6); panel.addView(afterPreview);
        RelayUi.row(panel,
            RelayUi.button(this, "应用清洗（可撤销）", true, v -> {
                if (cleanSource == null || !cleanSource.equals(editor.getText().toString())) {
                    panel.setVisibility(View.GONE); message.setText("正文已变化，请重新预览清洗。"); return;
                }
                String result = cleanCandidate();
                panel.setVisibility(View.GONE); replaceText(result);
                message.setText("已应用清洗；点「撤销修改」可恢复原文。");
            }), RelayUi.button(this, "取消", false, v -> panel.setVisibility(View.GONE)));
        return panel;
    }
    private CheckBox cleanOption(String label) {
        CheckBox option = new CheckBox(this); option.setText(label); option.setTextSize(14);
        option.setTextColor(RelayUi.INK); option.setMinHeight(dp(48)); option.setChecked(false);
        option.setOnCheckedChangeListener((view, checked) -> updateCleanPreview()); return option;
    }
    private String cleanCandidate() {
        return RelayText.clean(cleanSource, removeBom.isChecked(), removeZeroWidth.isChecked(), trimEnds.isChecked());
    }
    private void updateCleanPreview() {
        if (cleanSource == null || afterPreview == null) return;
        String candidate = cleanCandidate();
        cleanSummary.setText(getString(R.string.clean_preview_summary,
            cleanSource.codePointCount(0, cleanSource.length()), candidate.codePointCount(0, candidate.length())));
        beforePreview.setText(visibleSnippet(cleanSource)); afterPreview.setText(visibleSnippet(candidate));
    }
    private String visibleSnippet(String text) {
        int end = text.offsetByCodePoints(0, Math.min(300, text.codePointCount(0, text.length())));
        return text.substring(0, end).replace("\uFEFF", "[BOM]").replace("\u200B", "[ZWSP]")
            .replace(" ", "·").replace("\t", "⇥").replace("\r", "[CR]").replace("\n", "↵\n")
            + (end < text.length() ? "\n…" : "");
    }
    private void replaceText(String value) {
        if (cleanPanel != null) cleanPanel.setVisibility(View.GONE);
        RelayBuffer.set(value); reloadText();
    }
    private void reloadText() {
        updating = true;
        editor.setText(RelayBuffer.get());
        editor.setSelection(editor.length());
        updating = false;
        updateSummary();
    }
    private void updateSummary() {
        String value = editor.getText().toString();
        summary.setText(getString(R.string.content_summary, value.codePointCount(0, value.length()),
            value.isEmpty() ? 0 : RelayText.normalize(value).split("\n", -1).length));
        undo.setEnabled(RelayBuffer.canUndo());
    }
    @android.annotation.TargetApi(30)
    void applyPreparationInsets(View view, android.view.WindowInsets insets) {
        android.graphics.Insets bars = insets.getInsets(
            android.view.WindowInsets.Type.systemBars() | android.view.WindowInsets.Type.displayCutout());
        android.graphics.Insets keyboard = insets.getInsets(android.view.WindowInsets.Type.ime());
        view.setPadding(dp(16) + bars.left, dp(12) + bars.top, dp(16) + bars.right,
            dp(12) + Math.max(bars.bottom, keyboard.bottom));
    }

    private int dp(int value) { return RelayUi.dp(this, value); }
}
