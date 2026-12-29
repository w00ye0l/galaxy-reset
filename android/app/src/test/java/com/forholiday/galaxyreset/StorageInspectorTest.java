package com.forholiday.galaxyreset;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import org.junit.Test;
import static org.junit.Assert.*;

public class StorageInspectorTest {
    @Test public void scansUnindexedHiddenFilesAndIgnoresOnlyExistingSystemMarkers() throws Exception {
        Path root = Files.createTempDirectory("storage-inspector-");
        try {
            Files.createDirectories(root.resolve("Pictures/.thumbnails"));
            Files.write(root.resolve("Pictures/.thumbnails/.database_uuid"), new byte[0]);
            Files.write(root.resolve(".nomedia"), new byte[0]);
            Files.write(root.resolve("Pictures/.thumbnails/private.jpg"), new byte[]{1});
            Files.write(root.resolve(".hidden-file"), new byte[]{2});
            StorageInspector.Inventory result = StorageInspector.scan(root);
            assertEquals(2, result.files); assertEquals(2, result.markers); assertEquals(0, result.errors);
            assertFalse(result.verifiedEmpty());
        } finally { try (java.util.stream.Stream<Path> paths = Files.walk(root)) { paths.sorted(Comparator.reverseOrder()).forEach(p -> { try { Files.delete(p); } catch (IOException e) { throw new RuntimeException(e); } }); } }
    }
    @Test public void missingOrUnreadableRootIsNotAnEmptySuccess() {
        StorageInspector.Inventory result = StorageInspector.scan(Paths.get("/nonexistent-storage-inspector-root"));
        assertFalse(result.verifiedEmpty()); assertTrue(result.errors > 0);
    }
    @Test public void incompleteOrInconsistentProtocolCannotPass() {
        String empty = "STORAGE_SCAN_V1\nFILES=0\nMARKERS=0\nERRORS=0\nEND_STORAGE_SCAN_V1\n";
        assertThrows(IOException.class, () -> StorageInspector.parse(empty.replace("END_STORAGE_SCAN_V1", "")));
        assertThrows(IOException.class, () -> StorageInspector.parse(empty.replace("ERRORS=0", "ERRORS=1")));
        assertThrows(IOException.class, () -> StorageInspector.parse(empty.replace("FILES=0", "FILES=-1")));
    }
    @Test public void blockedPathRoundTripStaysUnverifiedAndOnlyKnownVideoPackageIsRecoverable() throws Exception {
        StorageInspector.Inventory inventory = new StorageInspector.Inventory(); inventory.errors = 1;
        inventory.blocked.add(StorageInspector.ROOT + "/Android/data/com.samsung.android.video"); inventory.reasons.add("AccessDeniedException");
        StorageInspector.Inventory parsed = StorageInspector.parse(StorageInspector.report(inventory));
        assertFalse(parsed.verifiedEmpty());
        assertEquals(Set.of("com.samsung.android.video"), StorageInspector.recoverablePackages(parsed));
        parsed.blocked.set(0, StorageInspector.ROOT + "/Android/data/com.samsung.android.video.extra");
        assertTrue(StorageInspector.recoverablePackages(parsed).isEmpty());
    }
    @Test public void longUnicodePathsStillFitInsideTheShellOutputLimit() throws Exception {
        StorageInspector.Inventory result = new StorageInspector.Inventory(); result.files = 8; result.errors = 8;
        String path = StorageInspector.ROOT + "/" + String.join("", Collections.nCopies(2000, "가"));
        for (int i = 0; i < 8; i++) {
            result.samples.add(StorageInspector.sample(path)); result.blocked.add(StorageInspector.sample(path)); result.reasons.add("AccessDeniedException");
        }
        String report = StorageInspector.report(result);
        assertTrue(report.getBytes(java.nio.charset.StandardCharsets.UTF_8).length < 64000);
        assertFalse(StorageInspector.parse(report).verifiedEmpty());
    }
}
