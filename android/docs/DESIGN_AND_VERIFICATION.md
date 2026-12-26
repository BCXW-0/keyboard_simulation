# Android 1.2.0 implementation notes

## Input and recovery contract

- `PreparationActivity` is the editable preparation screen. The IME contains no `EditText`, so touching its preview/settings cannot replace the target application's input connection. When the relay IME is selected in its own preparation screen, relay actions are disabled and the user can select a normal keyboard.
- Every start binds the current connection before the countdown and finishes any existing composing text. First start displays the target, unit count, approximate duration and code-mode behavior. Continuing a checkpoint requires checking the target and cursor position; restarting after confirmed progress also requires confirmation.
- `onStartInput`, `onFinishInputView`, `onWindowHidden`, `onFinishInput`, `onUnbindInput` and `onDestroy` invalidate the task token, detach the session target, remove pending callbacks and release the active connection. Stopping during countdown immediately leaves the running state. Pausing removes scheduled emissions rather than running a polling loop.
- Each scheduled emission checks both the connection reference and target generation. `RelaySession` advances its UTF-16 offset and submitted-unit count only after `commitText` accepts a unit. False/exception results stop the task at the confirmed boundary, with a visible retry explanation.
- In code mode, committing a newline and removing target-generated indentation are separate checkpoint phases. A stop/failure between these phases cannot replay the newline. Empty lines and a final newline take the same path. Deletion is limited to spaces/tabs after a visible newline; absent or ambiguous context fails without speculative deletion.
- The optional 200-unit pause supports manual inspection during long output. It is off by default and pauses after any pending code-mode indentation cleanup.

The API semantics and lifecycle follow [InputMethodService](https://developer.android.com/reference/android/inputmethodservice/InputMethodService) and [InputConnection](https://developer.android.com/reference/android/view/inputmethod/InputConnection). A successful input request is not proof that an arbitrary editor displayed or retained the text. Progress therefore says **submitted**, and completion asks the user to inspect the target. The final in-flight request cannot be retracted by cancellation.

## Visual and interaction design

- A bounded scroll area holds preparation, preview, full status messages and collapsed settings; short state/progress labels and the two rows of primary actions stay outside it. All app-created buttons and checkboxes have at least a 48dp minimum height. Relative spacing, a single blue primary action and explicit state-dependent labels support visual recognition and reduce competing actions.
- Foreground/background pairs use dark text on a light neutral surface; enabled primary actions use white on `#174EA6`. Ordinary text was chosen against the official 4.5:1 contrast recommendation. Color is accompanied by text and enabled/disabled state.
- Settings use preset buttons, stepped numeric controls and checkboxes; they do not create another editable IME target. Editing/settings/import/clear are disabled during a running or paused task.
- Status messages use polite accessibility live regions; numeric progress is not a live region and drawing is throttled to 80ms during fast output. Preparation editor has a `labelFor` association, uses scalable text and avoids screen-reader descriptions that merely repeat a button label.
- Short landscape screens and enlarged fonts receive an increased height budget. `RelayInputLayout` enforces that budget during `AT_MOST`/unconstrained measurement: the actual framework replaces input-view layout parameters with `MATCH_PARENT/WRAP_CONTENT`, so relying on the initial `LayoutParams.height` alone can either collapse or excessively grow the weighted scroll area. See [AOSP InputMethodService.setInputView](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/core/java/android/inputmethodservice/InputMethodService.java).

These choices apply accessible visual grouping, larger acquisition targets, progressive disclosure, error prevention and externalized progress. They do not add a camera or computer-vision model. Accessibility sizing and contrast criteria come from [Android accessibility guidance](https://developer.android.com/guide/topics/ui/accessibility/apps); status semantics also align with [WCAG status messages](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html).

The chosen enabled text pairs were checked with the WCAG relative-luminance formula: `#17253B` on `#F1F5FA` is **14.06:1**, `#4B5F78` on `#F1F5FA` is **5.98:1**, and white on `#174EA6` is **7.85:1**. These calculations verify color pairs; they do not replace device testing with different display, font and accessibility settings.

## Preparation and privacy

- Newline normalization is the default transformation. Cleaning BOM, zero-width spaces and trailing spaces/tabs requires individually selected options and a before/after preview. Visible-space markers make otherwise hidden differences inspectable. Applying the change has an in-memory undo; ZWJ, ZWNJ and word joiners remain intact.
- A short sample can be loaded only through its explicitly named action, with undo. Ordinary preparation text is never silently replaced by a test sample.
- Clipboard imports and editor inserts over 200,000 UTF-16 units are rejected as whole operations. They are not silently truncated, including at surrogate boundaries. Previews are explicitly bounded excerpts.
- `RelayBuffer` and its undo hold text only in the current process. No body is placed in preferences, files, logs, saved activity state or clipboard writes. Settings preferences contain only numeric/boolean settings and a preset name. Secure windows prevent normal screenshots/task snapshots, and backup/device transfer rules exclude application storage.
- Clearing is reversible by design and can retain the previous text in the undo buffer. Process termination loses both the preparation body and checkpoint; this is stated in the UI.

## Verification and limits

`RelaySessionTest` covers common combining/emoji boundaries and progress counts, rejected submission checkpoints, target generation/detachment, newline/indent recovery, blank/final lines, normalization and reversible cleaning. `AndroidIntegrationTest`, maintained with the main build workflow, exercises framework service callbacks, countdown cancellation, pause/resume, visible preflight, changed/rejected connections and native JVM layout rendering.

The final build/test/lint receipt should be taken from the current build reports rather than inferred from this note. JVM/Robolectric tests and rendered view snapshots do not establish acceptance on a physical Android device or a third-party target editor. No connected device was available during this implementation.

The text-unit algorithm deliberately preserves surrogate pairs, common combining marks, variation selectors, emoji modifiers, ZWJ emoji, flag pairs, Hangul sequences and common Indic viramas. It is a practical conservative algorithm, not a complete implementation of every Unicode UAX #29 boundary rule. Editor support for `commitText`, composing completion and surrounding-text queries varies; unsupported targets stop with a recoverable explanation. Input type `TYPE_NULL` is explicitly unsupported rather than converted into key-event simulation.
