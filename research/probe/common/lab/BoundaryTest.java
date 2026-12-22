package lab;

import com.tngtech.archunit.core.importer.ClassFileImporter;
import org.junit.jupiter.api.Test;

import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses;
import static org.junit.jupiter.api.Assertions.assertEquals;

class BoundaryTest {
    @Test
    void dependency() {
        var graph = new ClassFileImporter().importPackages("lab.read", "lab.store", "lab.access");
        noClasses().that().resideInAPackage("lab.read")
            .should().dependOnClassesThat().resideInAPackage("lab.store").check(graph);
    }

    @Test
    void behavior() {
        assertEquals("item", new lab.read.Search().load());
    }
}
