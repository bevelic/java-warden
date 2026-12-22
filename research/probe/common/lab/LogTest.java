package lab;

import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class LogTest {
    @Test
    void causeReachesRenderedOutput() {
        var logger = LoggerFactory.getLogger("sample");
        var original = System.err;
        var buffer = new ByteArrayOutputStream();
        String marker = "SYNTHETIC_MARKER";
        var problem = new IllegalStateException("rejected", new IllegalArgumentException(marker));
        try (var capture = new PrintStream(buffer, true, StandardCharsets.UTF_8)) {
            System.setErr(capture);
            logger.atError().setCause(problem).addKeyValue("trace", "fixture").log("cannot process");
            String output = buffer.toString(StandardCharsets.UTF_8);
            assertTrue(output.contains(marker));
            assertTrue(output.contains("LogTest.java:"));
            buffer.reset();
            // Negative control. This exception has no nested cause.
            var control = new IllegalStateException("rejected");
            logger.atError().setCause(control).addKeyValue("trace", "fixture").log("cannot process");
            output = buffer.toString(StandardCharsets.UTF_8);
            assertFalse(output.contains(marker));
            assertTrue(output.contains("LogTest.java:"));
            assertTrue(output.contains("trace=fixture"));
        } finally {
            System.setErr(original);
        }
    }
}
