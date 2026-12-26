package com.keyboardsimulation.ime;

/** Process-memory preparation buffer: deliberately no preferences, files, saved state or clipboard writes. */
public final class RelayBuffer {
    public static final int MAX_LENGTH = 200000;
    private static String text = "";
    private static String undo;
    private static int revision;
    private RelayBuffer() {}

    public static synchronized String get() { return text; }
    public static synchronized int revision() { return revision; }
    public static synchronized boolean canUndo() { return undo != null; }
    public static synchronized void set(String value) {
        if (value.length() > MAX_LENGTH) throw new IllegalArgumentException("Preparation text exceeds 200000 UTF-16 units");
        if (!text.equals(value)) {
            undo = text;
            text = value;
            revision++;
        }
    }
    public static synchronized void undo() {
        if (undo != null) {
            String previous = text;
            text = undo;
            undo = previous;
            revision++;
        }
    }
    public static synchronized void forget() {
        text = "";
        undo = null;
        revision++;
    }
}
