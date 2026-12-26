package com.keyboardsimulation.ime;

import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.os.Looper;
import android.text.InputType;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.BaseInputConnection;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeUnit;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.android.controller.ServiceController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.annotation.LooperMode;

/** Framework integration in an API 33 JVM sandbox, not device or target-editor acceptance. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, qualifiers = "w390dp-h844dp-mdpi")
@LooperMode(LooperMode.Mode.PAUSED)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class AndroidIntegrationTest {
    private final List<Fixture> fixtures = new ArrayList<>();

    @Before public void resetProcessState() {
        RelayBuffer.forget();
        RuntimeEnvironment.getApplication().getSharedPreferences("relay_settings", Context.MODE_PRIVATE)
            .edit().clear().commit();
    }

    @After public void tearDown() {
        for (Fixture fixture : fixtures) fixture.destroy();
        RelayBuffer.forget();
    }

    @Test public void finishingInputViewCancelsQueuedCommit() { assertLifecycleCancellation(0); }
    @Test public void hidingWindowCancelsQueuedCommit() { assertLifecycleCancellation(1); }
    @Test public void finishingInputCancelsQueuedCommit() { assertLifecycleCancellation(2); }
    @Test public void unbindingInputCancelsQueuedCommit() { assertLifecycleCancellation(3); }
    @Test public void switchingInputCancelsQueuedCommit() { assertLifecycleCancellation(4); }
    @Test public void destroyingServiceCancelsQueuedCommit() { assertLifecycleCancellation(5); }

    private void assertLifecycleCancellation(int lifecycle) {
        Fixture fixture = fixture(0, "abc");
        fixture.start();
        idle();
        assertEquals("a", fixture.connection.text.toString());
        RecordingConnection original = fixture.connection;
        switch (lifecycle) {
            case 0: fixture.service.onFinishInputView(true); break;
            case 1: fixture.service.onWindowHidden(); break;
            case 2: fixture.service.onFinishInput(); break;
            case 3: fixture.service.onUnbindInput(); break;
            case 4:
                fixture.connection = new RecordingConnection(fixture.service);
                fixture.service.connection = fixture.connection;
                fixture.service.editor = editor("test.other.editor");
                fixture.service.onStartInput(fixture.service.editor, false);
                break;
            case 5: fixture.destroy(); break;
            default: throw new AssertionError("Unknown lifecycle");
        }
        advance(10_000);
        assertEquals("Old target must receive no queued commits after lifecycle cleanup", "a", original.text.toString());
        assertEquals(1, original.attempts.size());
        if (lifecycle == 4) {
            assertEquals("New target must wait for explicit restart", "", fixture.connection.text.toString());
            fixture.click("断点继续");
            fixture.confirm();
            advance(1_000);
            assertEquals("bc", fixture.connection.text.toString());
        }
    }

    @Test public void changedConnectionIsDetectedBeforeNextCommitEvenWithoutLifecycleCallback() {
        Fixture fixture = fixture(0, "abc"); fixture.start(); idle();
        RecordingConnection original = fixture.connection;
        fixture.service.connection = new RecordingConnection(fixture.service);
        advance(1_000);
        assertEquals("a", original.text.toString());
        assertEquals(1, original.attempts.size());
        assertEquals("", ((RecordingConnection) fixture.service.connection).text.toString());
        assertTrue(fixture.button("断点继续").isEnabled());
    }

    @Test public void stoppingCountdownImmediatelyAllowsANewFullCountdown() {
        Fixture fixture = fixture(3, "abc"); fixture.start(); idle(); advance(1_000);
        assertEquals("", fixture.connection.text.toString());
        fixture.click("停止");
        assertTrue("Start is immediately available after cancel", fixture.button("开始输出").isEnabled());
        assertFalse(fixture.button("停止").isEnabled());
        fixture.start(); idle();
        advance(2_000);
        assertEquals("Canceled countdown must not fire during the new countdown", "", fixture.connection.text.toString());
        advance(1_000);
        assertEquals("a", fixture.connection.text.toString());
        advance(1_000);
        assertEquals("abc", fixture.connection.text.toString());
    }

    @Test public void rejectedCommitDoesNotAdvanceCheckpointAndResumeRetriesOnlyThatUnit() {
        Fixture fixture = fixture(0, "abc"); fixture.connection.rejectAttempt = 2;
        fixture.start(); idle(); advance(100);
        ProgressBar progress = find(fixture.view, ProgressBar.class);
        assertEquals("a", fixture.connection.text.toString());
        assertEquals(1, progress.getProgress());
        assertEquals(3, progress.getMax());
        assertFalse(fixture.button("停止").isEnabled());
        fixture.connection.rejectAttempt = -1;
        fixture.click("断点继续"); fixture.confirm(); advance(1_000);
        assertEquals("abc", fixture.connection.text.toString());
        assertEquals(Arrays.asList("a", "b", "b", "c"), fixture.connection.attempts);
        assertEquals(3, progress.getProgress());
    }

    @Test public void pausePreventsQueuedCommitsAndContinueKeepsTheCheckpoint() {
        Fixture fixture = fixture(0, "abc"); fixture.start(); idle(); fixture.click("暂停");
        advance(1_000); assertEquals("a", fixture.connection.text.toString());
        fixture.click("继续输出"); advance(1_000);
        assertEquals("abc", fixture.connection.text.toString());
        assertEquals(Arrays.asList("a", "b", "c"), fixture.connection.attempts);
    }

    @Test public void startRequiresVisiblePreflightAndFinishesCompositionBeforeEmission() {
        Fixture fixture = fixture(0, "abc"); fixture.click("开始输出"); advance(1_000);
        assertEquals("", fixture.connection.text.toString());
        assertEquals(0, fixture.connection.finishCompositionCalls);
        View confirmation = fixture.button("已检查，确认执行");
        while (confirmation != null) {
            assertEquals("Preflight and all its ancestors must be visible", View.VISIBLE, confirmation.getVisibility());
            confirmation = confirmation.getParent() instanceof View ? (View) confirmation.getParent() : null;
        }
        fixture.confirm(); idle();
        assertEquals(1, fixture.connection.finishCompositionCalls);
        assertEquals("a", fixture.connection.text.toString());
    }

    @Test public void imeAt320dpWithDoubleFontKeepsMainActionsInsideAndTouchSized() throws Exception {
        configureDisplay(320, 640, 2f);
        Fixture fixture = fixture(0, "示例内容 Example\n第二行 12345");
        layout(fixture.view, 320, fixture.view.getLayoutParams().height);
        assertMainControls(fixture.view);
        writePreview(fixture.view, "ime-320dp-font200.png");
    }

    @Test public void landscapeImeWithDoubleFontKeepsMainActionsInsideAndTouchSized() throws Exception {
        configureDisplay(640, 320, 2f);
        Fixture fixture = fixture(0, "示例内容 Example\n第二行 12345");
        layout(fixture.view, 640, fixture.view.getLayoutParams().height);
        assertMainControls(fixture.view);
        assertReadableScrollArea(fixture.view);
        writePreview(fixture.view, "ime-landscape-font200.png");
    }

    @Test public void systemWrapContentHostPreservesScrollAreaAndMainControls() throws Exception {
        configureDisplay(320, 640, 2f);
        Fixture fixture = fixture(0, "示例内容 Example\n第二行 12345");
        int heightBudget = fixture.view.getMinimumHeight();
        fixture.service.setInputView(fixture.view);
        assertEquals("Framework replaces the requested input-view height", ViewGroup.LayoutParams.WRAP_CONTENT,
            fixture.view.getLayoutParams().height);
        ViewGroup originalParent = (ViewGroup) fixture.view.getParent();
        assertNotNull(originalParent);
        originalParent.removeView(fixture.view);
        FrameLayout host = new FrameLayout(fixture.service);
        host.addView(fixture.view);
        host.measure(View.MeasureSpec.makeMeasureSpec(320, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(640, View.MeasureSpec.AT_MOST));
        host.layout(0, 0, host.getMeasuredWidth(), host.getMeasuredHeight());
        assertEquals("Wrap-content input view preserves its height budget instead of occupying the whole display",
            heightBudget, fixture.view.getHeight());
        ScrollView scroll = find(fixture.view, ScrollView.class);
        assertNotNull(scroll);
        assertTrue("Preparation and settings must retain a nonzero viewport", scroll.getHeight() > 0);
        assertReadableScrollArea(fixture.view);
        assertMainControls(fixture.view);
        System.out.println("IME system host: minimum=" + heightBudget + ", measured=" + fixture.view.getHeight()
            + ", scroll=" + scroll.getHeight());
        writePreview(fixture.view, "ime-system-host-wrap-content.png");
    }

    @Test public void preparationAt320dpWithDoubleFontKeepsReturnActionVisible() throws Exception {
        configureDisplay(320, 640, 2f);
        RelayBuffer.set("示例内容 Example\n第二行 12345");
        try (ActivityController<PreparationActivity> controller = Robolectric.buildActivity(PreparationActivity.class).setup()) {
            ViewGroup content = controller.get().findViewById(android.R.id.content);
            View root = content.getChildAt(0); layout(root, 320, 640);
            assertTouchSizedAndInside(root, button(root, "内容已准备 · 返回目标应用"));
            writePreview(root, "preparation-320dp-font200.png");
        }
    }

    @Test public void normalSizeViewsRenderNativePreviews() throws Exception {
        Fixture fixture = fixture(0, "示例内容 Example\n第二行 12345");
        layout(fixture.view, 390, fixture.view.getLayoutParams().height);
        assertMainControls(fixture.view); writePreview(fixture.view, "ime-390dp-font100.png");
        try (ActivityController<PreparationActivity> controller = Robolectric.buildActivity(PreparationActivity.class).setup()) {
            ViewGroup content = controller.get().findViewById(android.R.id.content);
            View root = content.getChildAt(0); layout(root, 390, 844);
            assertTouchSizedAndInside(root, button(root, "内容已准备 · 返回目标应用"));
            writePreview(root, "preparation-390dp-font100.png");
        }
    }

    @Test public void preparationInsetsKeepControlsAboveKeyboardWithoutAccumulatingPadding() {
        try (ActivityController<PreparationActivity> controller = Robolectric.buildActivity(PreparationActivity.class).setup()) {
            PreparationActivity activity = controller.get();
            ViewGroup content = activity.findViewById(android.R.id.content);
            View root = content.getChildAt(0);
            android.view.WindowInsets insets = new android.view.WindowInsets.Builder()
                .setInsets(android.view.WindowInsets.Type.systemBars(), android.graphics.Insets.of(0, 24, 0, 20))
                .setInsets(android.view.WindowInsets.Type.ime(), android.graphics.Insets.of(0, 0, 0, 240))
                .build();
            activity.applyPreparationInsets(root, insets);
            activity.applyPreparationInsets(root, insets);
            int base = RelayUi.dp(activity, 12);
            assertEquals(base + 24, root.getPaddingTop());
            assertEquals(base + 240, root.getPaddingBottom());
            activity.applyPreparationInsets(root, new android.view.WindowInsets.Builder()
                .setInsets(android.view.WindowInsets.Type.systemBars(), android.graphics.Insets.of(0, 24, 0, 20)).build());
            assertEquals(base + 20, root.getPaddingBottom());
        }
    }

    private void configureDisplay(int width, int height, float fontScale) {
        RuntimeEnvironment.setQualifiers("w" + width + "dp-h" + height + "dp-mdpi");
        RuntimeEnvironment.setFontScale(fontScale);
        assertEquals(fontScale, RuntimeEnvironment.getApplication().getResources().getConfiguration().fontScale, .01f);
    }

    private static void layout(View root, int width, int height) {
        root.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(height, View.MeasureSpec.EXACTLY));
        root.layout(0, 0, root.getMeasuredWidth(), root.getMeasuredHeight());
    }

    private static void assertMainControls(View root) {
        for (String label : new String[] {"开始输出", "暂停", "停止", "断点继续"})
            assertTouchSizedAndInside(root, button(root, label));
    }

    private static void assertReadableScrollArea(View root) {
        ScrollView scroll = find(root, ScrollView.class);
        assertNotNull(scroll);
        int minimum = Math.round(72 * root.getResources().getDisplayMetrics().density);
        assertTrue("Scrollable content must retain at least 72dp: " + scroll.getHeight(), scroll.getHeight() >= minimum);
    }

    private static void assertTouchSizedAndInside(View root, Button control) {
        int minimum = Math.round(48 * root.getResources().getDisplayMetrics().density);
        assertTrue(control.getText() + " width must be at least 48dp", control.getWidth() >= minimum);
        assertTrue(control.getText() + " height must be at least 48dp", control.getHeight() >= minimum);
        Rect bounds = new Rect(); control.getDrawingRect(bounds);
        ((ViewGroup) root).offsetDescendantRectToMyCoords(control, bounds);
        assertTrue(control.getText() + " must remain within root: " + bounds,
            bounds.left >= 0 && bounds.top >= 0 && bounds.right <= root.getWidth() && bounds.bottom <= root.getHeight());
    }

    private static void writePreview(View view, String name) throws Exception {
        File directory = new File("build/ui-previews");
        assertTrue(directory.isDirectory() || directory.mkdirs());
        Bitmap bitmap = Bitmap.createBitmap(view.getWidth(), view.getHeight(), Bitmap.Config.ARGB_8888);
        view.draw(new Canvas(bitmap));
        try (FileOutputStream stream = new FileOutputStream(new File(directory, name))) {
            assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream));
        } finally { bitmap.recycle(); }
    }

    private Fixture fixture(int delay, String text) {
        RuntimeEnvironment.getApplication().getSharedPreferences("relay_settings", Context.MODE_PRIVATE)
            .edit().putInt("delay", delay).putInt("interval", 100)
            .putBoolean("slow", false).putBoolean("humanize", false).commit();
        RelayBuffer.set(text); Fixture fixture = new Fixture(); fixtures.add(fixture); return fixture;
    }
    private static void idle() { shadowOf(Looper.getMainLooper()).idle(); }
    private static void advance(long milliseconds) { shadowOf(Looper.getMainLooper()).idleFor(milliseconds, TimeUnit.MILLISECONDS); }

    private static EditorInfo editor(String packageName) {
        EditorInfo result = new EditorInfo(); result.packageName = packageName;
        result.inputType = InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE; return result;
    }

    private static Button button(View root, String label) {
        if (root instanceof Button && label.contentEquals(((Button) root).getText())) return (Button) root;
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int i = 0; i < group.getChildCount(); i++) {
                Button result = optionalButton(group.getChildAt(i), label); if (result != null) return result;
            }
        }
        throw new AssertionError("Button not found: " + label);
    }
    private static Button optionalButton(View root, String label) {
        if (root instanceof Button && label.contentEquals(((Button) root).getText())) return (Button) root;
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int i = 0; i < group.getChildCount(); i++) {
                Button result = optionalButton(group.getChildAt(i), label); if (result != null) return result;
            }
        }
        return null;
    }
    private static <T extends View> T find(View root, Class<T> type) {
        if (type.isInstance(root)) return type.cast(root);
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int i = 0; i < group.getChildCount(); i++) {
                T result = find(group.getChildAt(i), type); if (result != null) return result;
            }
        }
        return null;
    }

    public static class TestIme extends KeyboardSimulationImeService {
        InputConnection connection;
        EditorInfo editor;
        @Override public InputConnection getCurrentInputConnection() { return connection; }
        @Override public EditorInfo getCurrentInputEditorInfo() { return editor; }
    }

    private static final class Fixture {
        final ServiceController<TestIme> controller = Robolectric.buildService(TestIme.class).create();
        final TestIme service = controller.get();
        RecordingConnection connection = new RecordingConnection(service);
        final View view;
        boolean destroyed;
        Fixture() {
            service.connection = connection; service.editor = editor("test.target.editor");
            service.onStartInput(service.editor, false); view = service.onCreateInputView();
            service.onStartInputView(service.editor, false);
            layout(view, 390, view.getLayoutParams().height);
        }
        Button button(String label) { return AndroidIntegrationTest.button(view, label); }
        void click(String label) {
            Button button = button(label); assertTrue("Button disabled: " + label, button.isEnabled());
            assertTrue(button.performClick());
        }
        void confirm() { click("已检查，确认执行"); }
        void start() { click("开始输出"); confirm(); }
        void destroy() { if (!destroyed) { destroyed = true; controller.destroy(); } }
    }

    private static final class RecordingConnection extends BaseInputConnection {
        final StringBuilder text = new StringBuilder();
        final List<String> attempts = new ArrayList<>();
        int rejectAttempt = -1, finishCompositionCalls;
        RecordingConnection(Context context) { super(new View(context), true); }
        @Override public boolean finishComposingText() { finishCompositionCalls++; return true; }
        @Override public boolean commitText(CharSequence value, int newCursorPosition) {
            attempts.add(value.toString()); if (attempts.size() == rejectAttempt) return false;
            text.append(value); return true;
        }
        @Override public CharSequence getTextBeforeCursor(int length, int flags) {
            return text.substring(Math.max(0, text.length() - length));
        }
        @Override public boolean deleteSurroundingText(int beforeLength, int afterLength) {
            if (beforeLength > text.length() || afterLength != 0) return false;
            text.delete(text.length() - beforeLength, text.length()); return true;
        }
    }
}
