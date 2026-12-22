package lab;

import org.junit.jupiter.api.Disabled;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.fail;

class EmptyTest {
    @Test
    @Disabled("Simulate an unavailable test environment")
    void required() {
        fail("This scenario depends on the test being skipped");
    }
}
