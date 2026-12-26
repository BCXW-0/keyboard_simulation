package com.keyboardsimulation.ime;

import org.junit.Test;
import java.util.ArrayList;
import java.util.List;
import static org.junit.Assert.*;

public class RelaySessionTest {
    private static final class Output implements RelaySession.Output {
        final StringBuilder text = new StringBuilder();
        final List<String> units = new ArrayList<>();
        boolean rejectCommit;
        boolean rejectCleanup;
        int cleanups;
        @Override public boolean commit(String value) {
            if (rejectCommit) return false;
            units.add(value); text.append(value);
            if (value.equals("\n")) text.append("    "); // editor auto-indentation
            return true;
        }
        @Override public boolean clearAutoIndent() {
            if (rejectCleanup) return false;
            cleanups++;
            while (text.length() > 0 && text.charAt(text.length() - 1) == ' ') text.setLength(text.length() - 1);
            return true;
        }
    }

    private static void finish(RelaySession session, long epoch, Output output) {
        for (int guard = 0; guard < 100 && !session.isComplete(); guard++) {
            RelaySession.Step result = session.step(epoch, output);
            assertNotEquals(RelaySession.Step.FAILED, result);
            assertNotEquals(RelaySession.Step.STALE, result);
        }
        assertTrue(session.isComplete());
        assertEquals(session.total(), session.done());
    }

    @Test public void unicodeProgressMatchesEmittedClusters() {
        String text = "A😀e\u0301👩🏽\u200D💻🇨🇳1\uFE0F\u20E3";
        RelaySession session = new RelaySession(text, false);
        session.attachTarget(1); Output output = new Output(); finish(session, 1, output);
        assertEquals(6, session.total());
        assertEquals(text, output.text.toString());
        assertEquals("👩🏽\u200D💻", output.units.get(3));
        assertEquals("🇨🇳", output.units.get(4));
    }

    @Test public void commitFailureNeverAdvancesCheckpoint() {
        RelaySession session = new RelaySession("a😀b", false); session.attachTarget(2);
        Output output = new Output();
        assertEquals(RelaySession.Step.COMMITTED, session.step(2, output));
        output.rejectCommit = true;
        assertEquals(RelaySession.Step.FAILED, session.step(2, output));
        assertEquals(1, session.done()); assertEquals(1, session.offset());
        output.rejectCommit = false; finish(session, 2, output);
        assertEquals("a😀b", output.text.toString());
    }

    @Test public void changedTargetAndDetachedSessionCannotEmit() {
        RelaySession session = new RelaySession("ab", false); session.attachTarget(7);
        Output output = new Output();
        assertEquals(RelaySession.Step.STALE, session.step(8, output));
        assertEquals(0, output.units.size());
        session.step(7, output); session.detachTarget();
        assertEquals(RelaySession.Step.STALE, session.step(7, output));
        assertEquals("a", output.text.toString());
        session.attachTarget(8); finish(session, 8, output);
        assertEquals("ab", output.text.toString());
    }

    @Test public void cleanupFailureDoesNotReplayCommittedNewline() {
        RelaySession session = new RelaySession("a\nb", true); session.attachTarget(1);
        Output output = new Output(); session.step(1, output); session.step(1, output);
        output.rejectCleanup = true;
        assertEquals(RelaySession.Step.FAILED, session.step(1, output));
        assertEquals(2, session.done()); assertTrue(session.hasIndentPending());
        session.detachTarget(); session.attachTarget(2); output.rejectCleanup = false;
        finish(session, 2, output);
        assertEquals("a\nb", output.text.toString());
        assertEquals(1, output.cleanups);
    }

    @Test public void programBlankLinesAndFinalNewlineAreCleanedExactlyOnce() {
        String source = "if (x) {\n    a();\n\n}\n";
        RelaySession session = new RelaySession(source, true); session.attachTarget(3);
        Output output = new Output(); finish(session, 3, output);
        assertEquals(source, output.text.toString()); assertEquals(4, output.cleanups);
        assertEquals(RelaySession.Step.COMPLETE, session.step(3, output));
        assertEquals(4, output.cleanups);
    }

    @Test public void stoppingBetweenNewlineAndCleanupRetainsBothPhases() {
        RelaySession session = new RelaySession("\n\n", true); session.attachTarget(1);
        Output output = new Output(); session.step(1, output); session.detachTarget();
        assertEquals(1, session.done()); assertTrue(session.hasIndentPending());
        session.attachTarget(2); finish(session, 2, output);
        assertEquals("\n\n", output.text.toString()); assertEquals(2, output.cleanups);
    }

    @Test public void newlinesAreNormalizedAndCountedWithTheSameRules() {
        RelaySession session = new RelaySession("😀\r\ne\u0301\rX", false); session.attachTarget(1);
        Output output = new Output(); finish(session, 1, output);
        assertEquals(5, session.total());
        assertEquals("😀\ne\u0301\nX", String.join("", output.units));
    }

    @Test public void hangulAndIndicCombiningSequencesStayIntact() {
        assertEquals(1, RelayText.countUnits("\u1100\u1161\u11A8"));
        assertEquals(1, RelayText.countUnits("\u0915\u094D\u0937"));
    }

    @Test public void cleaningIsReversibleAndPreservesMeaningfulJoiners() {
        String source = "\uFEFFa\u200B\t \r\n👨\u200D👩\u200D👧\u200D👦\u200C\u2060";
        RelayBuffer.forget(); RelayBuffer.set(source); RelayBuffer.set(RelayText.clean(source));
        assertEquals("a\n👨\u200D👩\u200D👧\u200D👦\u200C\u2060", RelayBuffer.get());
        RelayBuffer.undo(); assertEquals(source, RelayBuffer.get()); RelayBuffer.forget();
    }

    @Test public void normalizeOnlyKeepsIntentionalTrailingWhitespace() {
        assertEquals("a  \n\u200B\uFEFF", RelayText.normalize("a  \r\n\u200B\uFEFF"));
    }
}
