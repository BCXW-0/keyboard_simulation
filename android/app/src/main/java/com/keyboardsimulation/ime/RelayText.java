package com.keyboardsimulation.ime;

/** Text operations shared by the preparation screen and the relay, without Android dependencies. */
public final class RelayText {
    private RelayText() {}

    public static String normalize(String text) {
        return text.replace("\r\n", "\n").replace('\r', '\n');
    }

    public static String clean(String text) {
        return clean(text, true, true, true);
    }

    public static String clean(String text, boolean removeBom, boolean removeZeroWidthSpace, boolean trimLineEnds) {
        String normalized = normalize(text);
        if (removeBom) normalized = normalized.replace("\uFEFF", "");
        if (removeZeroWidthSpace) normalized = normalized.replace("\u200B", "");
        if (!trimLineEnds) return normalized;
        String[] lines = normalized.split("\n", -1);
        StringBuilder result = new StringBuilder(text.length());
        for (int i = 0; i < lines.length; i++) {
            if (i > 0) result.append('\n');
            int end = lines[i].length();
            while (end > 0 && (lines[i].charAt(end - 1) == ' ' || lines[i].charAt(end - 1) == '\t')) end--;
            result.append(lines[i], 0, end);
        }
        // ZWJ, ZWNJ and word joiners are meaningful in emoji and several writing systems.
        return result.toString();
    }

    public static int countUnits(String text) {
        int count = 0;
        for (int i = 0; i < text.length(); count++) i = nextUnitEnd(text, i);
        return count;
    }

    /** Keeps common combining sequences together, including joined emoji and regional flag pairs. */
    public static int nextUnitEnd(String text, int start) {
        if (start >= text.length()) return text.length();
        int first = text.codePointAt(start);
        int end = start + Character.charCount(first);
        if (first == '\n') return end;
        if (isRegional(first) && end < text.length() && isRegional(text.codePointAt(end))) {
            end += Character.charCount(text.codePointAt(end));
        }
        int previous = first;
        while (end < text.length()) {
            int cp = text.codePointAt(end);
            if (cp == '\n') break;
            if (isExtension(cp) || hangulTogether(previous, cp)) {
                previous = cp;
                end += Character.charCount(cp);
                continue;
            }
            if (cp == 0x200D) {
                end += Character.charCount(cp);
                if (end < text.length() && text.codePointAt(end) != '\n') {
                    previous = text.codePointAt(end);
                    end += Character.charCount(previous);
                    continue;
                }
            }
            // Common Indic viramas link the next consonant to the preceding combining sequence.
            if (isVirama(previous)) {
                previous = cp;
                end += Character.charCount(cp);
                continue;
            }
            break;
        }
        return end;
    }

    private static boolean isExtension(int cp) {
        int type = Character.getType(cp);
        return type == Character.NON_SPACING_MARK || type == Character.COMBINING_SPACING_MARK
            || type == Character.ENCLOSING_MARK || cp == 0x200C
            || cp >= 0xFE00 && cp <= 0xFE0F || cp >= 0xE0100 && cp <= 0xE01EF
            || cp >= 0x1F3FB && cp <= 0x1F3FF || cp >= 0xE0020 && cp <= 0xE007F;
    }

    private static boolean isRegional(int cp) { return cp >= 0x1F1E6 && cp <= 0x1F1FF; }

    private static boolean isVirama(int cp) {
        switch (cp) {
            case 0x094D: case 0x09CD: case 0x0A4D: case 0x0ACD: case 0x0B4D:
            case 0x0BCD: case 0x0C4D: case 0x0CCD: case 0x0D4D: case 0x0DCA:
            case 0x1039: case 0x17D2: return true;
            default: return false;
        }
    }

    private static int hangulType(int cp) {
        if (cp >= 0x1100 && cp <= 0x115F || cp >= 0xA960 && cp <= 0xA97C) return 1;
        if (cp >= 0x1160 && cp <= 0x11A7 || cp >= 0xD7B0 && cp <= 0xD7C6) return 2;
        if (cp >= 0x11A8 && cp <= 0x11FF || cp >= 0xD7CB && cp <= 0xD7FB) return 3;
        if (cp >= 0xAC00 && cp <= 0xD7A3) return (cp - 0xAC00) % 28 == 0 ? 4 : 5;
        return 0;
    }

    private static boolean hangulTogether(int previous, int next) {
        int p = hangulType(previous), n = hangulType(next);
        return p == 1 && (n == 1 || n == 2 || n == 4 || n == 5)
            || (p == 2 || p == 4) && (n == 2 || n == 3)
            || (p == 3 || p == 5) && n == 3;
    }
}
