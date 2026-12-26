package com.keyboardsimulation.ime;

/** Confirmed progress is advanced only after a successful input request. No text is persisted. */
public final class RelaySession {
    public interface Output {
        boolean commit(String text);
        boolean clearAutoIndent();
    }

    public enum Step { COMMITTED, CLEANED, COMPLETE, FAILED, STALE }

    private final String text;
    private final boolean programMode;
    private final int total;
    private int offset;
    private int done;
    private boolean indentPending;
    private long targetEpoch = -1;

    public RelaySession(String text, boolean programMode) {
        this.text = RelayText.normalize(text);
        this.programMode = programMode;
        this.total = RelayText.countUnits(this.text);
    }

    public void attachTarget(long epoch) { targetEpoch = epoch; }
    public void detachTarget() { targetEpoch = -1; }
    public int done() { return done; }
    public int total() { return total; }
    public int offset() { return offset; }
    public boolean isComplete() { return offset >= text.length() && !indentPending; }
    public boolean hasIndentPending() { return indentPending; }

    public Step step(long epoch, Output output) {
        if (targetEpoch < 0 || targetEpoch != epoch) return Step.STALE;
        if (indentPending) {
            if (!output.clearAutoIndent()) return Step.FAILED;
            indentPending = false;
            return isComplete() ? Step.COMPLETE : Step.CLEANED;
        }
        if (isComplete()) return Step.COMPLETE;
        int end = RelayText.nextUnitEnd(text, offset);
        String unit = text.substring(offset, end);
        if (!output.commit(unit)) return Step.FAILED;
        offset = end;
        done++;
        indentPending = programMode && unit.equals("\n");
        return Step.COMMITTED;
    }
}
