package com.forholiday.galaxyreset;

import org.junit.Test;
import static org.junit.Assert.*;
import java.util.*;
import java.io.IOException;

public class ResetPipelineTest {
    static class Fake implements ResetPipeline.Bridge {
        final List<String> commands = new ArrayList<>();
        String packages = "";
        boolean disconnectOnDisable;
        boolean failEnable;
        @Override public ResetPipeline.Result run(String command, int seconds) throws Exception {
            commands.add(command);
            if (command.startsWith("pm disable") && disconnectOnDisable) throw new ResetPipeline.ConnectionLost("offline");
            if (command.startsWith("pm enable") && failEnable) throw new ResetPipeline.ConnectionLost("offline");
            if (command.equals("pm list packages --user 0 -3")) return new ResetPipeline.Result(0, packages);
            return new ResetPipeline.Result(0, "Success\nSUCCESS");
        }
        @Override public void copy(String asset, String destination) {}
    }
    @Test public void cleanupBatchKeepsPartialFailuresVisibleAndDoesNotClearGalleryTwice() throws Exception {
        String gallery = "com.sec.android.gallery3d";
        String messaging = "com.samsung.android.messaging";
        String myFiles = "com.sec.android.app.myfiles";
        Fake fake = new Fake() {
            @Override public ResetPipeline.Result run(String command, int seconds) {
                commands.add(command);
                if (command.contains("ContentCleaner")) return new ResetPipeline.Result(0, "SUCCESS:ALL");
                if (command.endsWith("pm list packages --user 0"))
                    return new ResetPipeline.Result(0, "package:" + gallery + "\npackage:" + messaging + "\npackage:" + myFiles + "\n");
                if (command.startsWith("for pkg in ")) {
                    return new ResetPipeline.Result(0, command.contains(gallery)
                        ? "CLEAR_FAILED:" + messaging + "\nCLEARED:" + gallery + "\n"
                        : "CLEARED:" + myFiles + "\n");
                }
                if (command.startsWith("content query ")) return new ResetPipeline.Result(0, "No result found.");
                return new ResetPipeline.Result(0, "Success");
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.step(5, "ja-JP", "SM-S918N");
        assertEquals(Set.of(gallery), pipeline.cleared);
        assertEquals(Set.of(messaging), pipeline.failedClears);
        assertTrue(pipeline.warnings.stream().anyMatch(w -> w.contains(messaging)));
        fake.commands.clear();
        pipeline.step(6, "ja-JP", "SM-S918N");
        assertEquals(1L, fake.commands.stream().filter(c -> c.startsWith("rm -rf -- ")).count());
        assertEquals(1L, fake.commands.stream().filter(c -> c.endsWith("pm list packages --user 0")).count());
        assertTrue(fake.commands.stream().anyMatch(c -> c.startsWith("for pkg in '" + myFiles + "';")));
        assertTrue(pipeline.warnings.isEmpty());
        assertEquals(Set.of(gallery, myFiles), pipeline.cleared);
    }
    @Test public void mediaBatchReportsFailedAndUnconfirmedEndpoints() throws Exception {
        Fake fake = new Fake() {
            @Override public ResetPipeline.Result run(String command, int seconds) {
                commands.add(command);
                assertTrue(command.contains("images/media video/media audio/media file"));
                return new ResetPipeline.Result(0, "images/media:0\nvideo/media:1\nfile:0\n");
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.step(7, "ja-JP", "SM-S918N");
        assertEquals(1, fake.commands.size());
        assertEquals(List.of("미디어 스토어 삭제 결과 확인 필요: video/media",
            "미디어 스토어 삭제 결과 확인 필요: audio/media"), pipeline.warnings);
    }
    @Test public void protectsResetAndShizukuDuringUninstall() throws Exception {
        Fake fake = new Fake();
        fake.packages = "package:" + ResetPipeline.SELF + "\npackage:" + ResetPipeline.SHIZUKU + "\npackage:com.nhn.android.nmap\npackage:com.sec.android.app.sbrowser\npackage:com.sec.knox.kccagent\npackage:com.customer.app\n";
        ResetPipeline pipeline=new ResetPipeline(fake, p -> {}, Set.of());pipeline.step(0, "ja-JP", "SM-S948N");
        assertEquals(List.of("pm list packages --user 0 -3", "pm uninstall --user 0 'com.customer.app'"), fake.commands);
        assertTrue(pipeline.warnings.isEmpty());
        assertTrue(pipeline.notes.contains("Knox Configure 관리 앱 보존 · 관리자 등록 유지"));
    }
    @Test public void knoxExceptionDoesNotHideOtherPackageDeletionFailures() throws Exception {
        Fake fake=new Fake(){
            @Override public ResetPipeline.Result run(String cmd,int seconds) throws Exception {
                if(cmd.startsWith("pm uninstall")){commands.add(cmd);return new ResetPipeline.Result(1,"Failure [DELETE_FAILED_INTERNAL_ERROR]");}
                return super.run(cmd,seconds);
            }
        };
        fake.packages="package:com.sec.knox.kccagent\npackage:com.sec.knox.kccagent.extra\n";
        ResetPipeline pipeline=new ResetPipeline(fake,p->{},Set.of());pipeline.step(0,"ja-JP","SM-S918N");
        assertTrue(fake.commands.contains("pm uninstall --user 0 'com.sec.knox.kccagent.extra'"));
        assertFalse(fake.commands.contains("pm uninstall --user 0 'com.sec.knox.kccagent'"));
        assertFalse(pipeline.warnings.isEmpty());
    }
    @Test public void parsesWidgetsOnlyAndProtectsInfrastructure() {
        String dump = "Providers:\n provider=ProviderId{cmp:ComponentInfo{com.outside/.Widget}}\nWidgets:\n"
            + " provider=ProviderId{cmp:ComponentInfo{com.widget/.Widget}}\n"
            + " provider=ProviderId{cmp:ComponentInfo{" + ResetPipeline.SHIZUKU + "/.Widget}}\n"
            + "Hosts:\n provider=ProviderId{cmp:ComponentInfo{com.host/.Widget}}\nGrants:\n";
        assertEquals(Set.of("com.widget"), ResetPipeline.widgetProviders(dump));
    }
    @Test public void journalsBeforeDisableAndRetainsFailedRestoration() throws Exception {
        Fake fake = new Fake(); fake.disconnectOnDisable = true; fake.failEnable = true;
        List<Set<String>> writes = new ArrayList<>();
        ResetPipeline pipeline = new ResetPipeline(fake, p -> writes.add(new HashSet<>(p)), Set.of());
        try { pipeline.disableTemporarily(List.of("com.widget")); fail(); } catch (ResetPipeline.ConnectionLost expected) {}
        assertEquals(Set.of("com.widget"), writes.get(0));
        try { pipeline.restorePending(); fail(); } catch (ResetPipeline.ConnectionLost expected) {}
        assertEquals(Set.of("com.widget"), pipeline.pending);
        fake.failEnable = false; pipeline.restorePending(); assertTrue(pipeline.pending.isEmpty());
        assertEquals(Set.of(), writes.get(writes.size() - 1));
    }
    @Test public void failedInventoryCannotTriggerUninstallation() throws Exception {
        Fake fake = new Fake() {
            @Override public ResetPipeline.Result run(String cmd, int seconds) { return new ResetPipeline.Result(0, "package:com.customer.app", true); }
        };
        try { new ResetPipeline(fake, p -> {}, Set.of()).step(0, "ja-JP", "SM-S928N"); fail(); } catch (IOException expected) {}
        assertTrue(fake.commands.isEmpty());
    }
    @Test public void modelLanguageAndAccountRulesMatchV6() {
        assertEquals("S23", ResetPipeline.series("SM-S918N")); assertEquals("S24", ResetPipeline.series("SM-S928N"));
        assertEquals("S25", ResetPipeline.series("SM-S938N")); assertEquals("S26", ResetPipeline.series("SM-S948N"));
        assertEquals("S24", ResetPipeline.series("unknown"));
        assertEquals(List.of("ja-JP", "ko-KR", "en-US"), ResetPipeline.locales("ja-JP"));
        assertEquals(List.of("zh-CN", "ko-KR", "en-US", "ja-JP"), ResetPipeline.locales("zh-CN"));
        assertEquals(1, ResetPipeline.nonSamsungAccounts("Accounts: 3\nAccount {name=private, type=com.google}\nAccount {name=s, type=com.osp.app.signin}\nAccount {name=s, type=com.samsung.android.mobileservice}"));
        assertEquals(19, ResetPipeline.LABELS.length);
    }
    @Test public void uncertainEsimRequiresManualHandling() throws Exception {
        Fake fake = new Fake() {
            @Override public ResetPipeline.Result run(String cmd, int seconds) {
                commands.add(cmd); return new ResetPipeline.Result(0, "SUCCESS:ALL_ESIM_DISABLED\nFAIL:ALL_ESIM_DELETE_FAILED");
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of()); pipeline.step(3, "ja-JP", "SM-S928N");
        assertTrue(pipeline.manual); assertFalse(pipeline.warnings.isEmpty());
        assertTrue(fake.commands.stream().anyMatch(s -> s.contains("MANAGE_EMBEDDED_SUBSCRIPTIONS")));
    }
    @Test public void quotesShellArgumentsWithoutInterpolation() {
        assertEquals("'a'\\''b'", ResetPipeline.quote("a'b"));
    }
    @Test public void storageVerificationIgnoresOnlySystemMarkers() {
        String listing = "/storage/emulated/0/Android/data/.nomedia\n/storage/emulated/0/Music/.thumbnails/.database_uuid\n";
        assertEquals(0, ResetPipeline.remainingUserFiles(listing));
        assertEquals(1, ResetPipeline.remainingUserFiles(listing + "/storage/emulated/0/Pictures/.thumbnails/private.jpg\n"));
        assertEquals(1, ResetPipeline.remainingUserFiles(listing + "/storage/emulated/0/Download/document.pdf\n"));
    }
    static class StorageFake extends Fake {
        final Deque<ResetPipeline.Result> listings = new ArrayDeque<>();
        int deletionCode;
        boolean clearFails;
        boolean repairFails;
        boolean lost;
        @Override public ResetPipeline.Result run(String command, int seconds) throws Exception {
            commands.add(command);
            if (lost) throw new ResetPipeline.ConnectionLost("offline");
            if (command.contains("com.forholiday.galaxyreset.StorageInspector")) {
                ResetPipeline.Result result = listings.removeFirst();
                if (result.code() == 0 && !result.truncated() && !result.output().startsWith(StorageInspector.HEADER)) {
                    StorageInspector.Inventory inventory = new StorageInspector.Inventory();
                    for (String path : result.output().split("\\R")) {
                        if (path.isBlank()) continue;
                        if (StorageInspector.marker(path)) inventory.markers++;
                        else { inventory.files++; if (inventory.samples.size() < 8) inventory.samples.add(path); }
                    }
                    return new ResetPipeline.Result(0, StorageInspector.report(inventory));
                }
                return result;
            }
            if (command.startsWith("pm clear")) return new ResetPipeline.Result(clearFails ? 1 : 0, clearFails ? "Failed" : "Success");
            if (command.contains("com.forholiday.galaxyreset.VideoStorageRepair"))
                return new ResetPipeline.Result(repairFails ? 1 : 0, repairFails ? "Unsupported" : "REQUESTED:VIDEO_STORAGE_DIRECTORY_REPAIR");
            return new ResetPipeline.Result(deletionCode, deletionCode == 0 ? "" : "Directory not empty");
        }
    }
    ResetPipeline storagePipeline(StorageFake fake) {
        return new ResetPipeline(fake, p -> {}, Set.of());
    }
    @Test public void storageRmWarningDoesNotOverrideVerifiedEmptyInventory() throws Exception {
        StorageFake fake = new StorageFake(); fake.deletionCode = 1;
        fake.listings.add(new ResetPipeline.Result(0, ""));
        ResetPipeline pipeline = storagePipeline(fake); pipeline.step(4, "ja-JP", "SM-S948N");
        assertTrue(pipeline.warnings.isEmpty()); assertEquals(3, fake.commands.size());
    }
    @Test public void storageRetriesRemainingFileAndVerifiesAgain() throws Exception {
        StorageFake fake = new StorageFake();
        fake.listings.add(new ResetPipeline.Result(0, "/storage/emulated/0/Download/customer.pdf\n"));
        fake.listings.add(new ResetPipeline.Result(0, ""));
        ResetPipeline pipeline = storagePipeline(fake); pipeline.step(4, "ja-JP", "SM-S948N");
        assertTrue(pipeline.warnings.isEmpty()); assertEquals(6, fake.commands.size());
        assertTrue(pipeline.notes.get(0).contains("자동 재시도"));
    }
    @Test public void storagePersistentFilesStillRequireAttention() throws Exception {
        StorageFake fake = new StorageFake();
        for (int i = 0; i < 2; i++) fake.listings.add(new ResetPipeline.Result(0, "/storage/emulated/0/Download/customer.pdf\n"));
        ResetPipeline pipeline = storagePipeline(fake);
        assertThrows(IOException.class, () -> pipeline.step(4, "ja-JP", "SM-S948N"));
        assertEquals(6, fake.commands.size());
    }
    @Test public void storageFailedOrTruncatedInventoryCannotPass() {
        for (ResetPipeline.Result result : List.of(new ResetPipeline.Result(1, "Permission denied"), new ResetPipeline.Result(0, "", true))) {
            StorageFake fake = new StorageFake(); fake.listings.add(result);
            assertThrows(IOException.class, () -> storagePipeline(fake).step(4, "ja-JP", "SM-S948N"));
        }
    }
    @Test public void storageTimeoutAndDisconnectCannotPass() {
        StorageFake timeout = new StorageFake(); timeout.deletionCode = 124;
        assertThrows(IOException.class, () -> storagePipeline(timeout).step(4, "ja-JP", "SM-S948N"));
        StorageFake lost = new StorageFake(); lost.lost = true;
        assertThrows(ResetPipeline.ConnectionLost.class, () -> storagePipeline(lost).step(4, "ja-JP", "SM-S948N"));
    }
    private static ResetPipeline.Result blockedStorage(String path) {
        StorageInspector.Inventory inventory = new StorageInspector.Inventory();
        inventory.errors = 1; inventory.blocked.add(path); inventory.reasons.add("AccessDeniedException");
        return new ResetPipeline.Result(2, StorageInspector.report(inventory));
    }
    @Test public void protectedVideoFolderIsClearedAndThenPhysicallyReinspected() throws Exception {
        StorageFake fake = new StorageFake();
        fake.listings.add(blockedStorage(StorageInspector.ROOT + "/Android/data/com.samsung.android.video"));
        fake.listings.add(new ResetPipeline.Result(0, ""));
        ResetPipeline pipeline = storagePipeline(fake); pipeline.step(4, "ja-JP", "SM-S948N");
        assertTrue(fake.commands.contains("pm clear --user 0 'com.samsung.android.video'"));
        assertTrue(fake.commands.stream().anyMatch(s -> s.contains(".VideoStorageRepair 'data'")));
        assertTrue(fake.commands.stream().noneMatch(s -> s.contains(".VideoStorageRepair 'obb'")));
        assertEquals(2, fake.commands.stream().filter(s -> s.contains(".StorageInspector")).count());
        assertTrue(pipeline.warnings.isEmpty());
    }
    @Test public void successfulAppClearCannotHideUnreadableStorageOrActualRemainingFiles() {
        for (boolean unreadable : List.of(true, false)) {
            StorageFake fake = new StorageFake();
            fake.listings.add(blockedStorage(StorageInspector.ROOT + "/Android/data/com.samsung.android.video"));
            fake.listings.add(unreadable ? blockedStorage(StorageInspector.ROOT + "/Android/data/com.samsung.android.video")
                : new ResetPipeline.Result(0, StorageInspector.ROOT + "/Android/data/com.samsung.android.video/files/customer.mp4\n"));
            assertThrows(IOException.class, () -> storagePipeline(fake).step(4, "ja-JP", "SM-S948N"));
        }
    }
    @Test public void unknownProtectedFoldersNeverTriggerAppDataClearing() {
        StorageFake fake = new StorageFake();
        for (int i = 0; i < 2; i++) fake.listings.add(blockedStorage(StorageInspector.ROOT + "/Android/data/com.alphainventor.filemanager"));
        assertThrows(IOException.class, () -> storagePipeline(fake).step(4, "ja-JP", "SM-S948N"));
        assertTrue(fake.commands.stream().noneMatch(s -> s.startsWith("pm clear")));
    }
    @Test public void failedProtectedAppClearCannotPass() {
        StorageFake fake = new StorageFake(); fake.clearFails = true;
        fake.listings.add(blockedStorage(StorageInspector.ROOT + "/Android/data/com.samsung.android.video"));
        assertThrows(IOException.class, () -> storagePipeline(fake).step(4, "ja-JP", "SM-S948N"));
    }
    @Test public void unsupportedRepairStillRequiresCompletePhysicalVerification() throws Exception {
        for (boolean readable : List.of(true, false)) {
            StorageFake fake = new StorageFake(); fake.repairFails = true;
            fake.listings.add(blockedStorage(StorageInspector.ROOT + "/Android/data/com.samsung.android.video"));
            fake.listings.add(readable ? new ResetPipeline.Result(0, "") : blockedStorage(StorageInspector.ROOT + "/Android/data/com.samsung.android.video"));
            if (readable) storagePipeline(fake).step(4, "ja-JP", "SM-S948N");
            else assertThrows(IOException.class, () -> storagePipeline(fake).step(4, "ja-JP", "SM-S948N"));
        }
    }
    @Test public void widgetQueryReturnsOnlyActiveWidgetSection() throws Exception {
        Fake fake = new Fake() {
            @Override public ResetPipeline.Result run(String command, int seconds) {
                assertEquals(ResetPipeline.WIDGET_QUERY, command);
                return new ResetPipeline.Result(0, "Widgets:\n provider=ProviderId{cmp:ComponentInfo{com.widget/.Widget}}\nHosts:\n");
            }
        };
        assertEquals(Set.of("com.widget"), new ResetPipeline(fake, p -> {}, Set.of()).queryWidgetProviders());
    }
    private static ResetPipeline.Result runWidgetShell(String dump, int producerCode) throws Exception {
        java.nio.file.Path input = java.nio.file.Files.createTempFile("widget-dump", ".txt");
        try {
            java.nio.file.Files.write(input, dump.getBytes(java.nio.charset.StandardCharsets.UTF_8));
            // Android sh uses an external printf; model that argument limit on the host too.
            String script = "enable -n printf; dumpsys() { cat " + ResetPipeline.quote(input.toString())
                + "; return " + producerCode + "; }; " + ResetPipeline.WIDGET_QUERY;
            Process process = new ProcessBuilder("bash", "-c", script).redirectErrorStream(true).start();
            String output = new String(process.getInputStream().readAllBytes(), java.nio.charset.StandardCharsets.UTF_8);
            return new ResetPipeline.Result(process.waitFor(), output);
        } finally { java.nio.file.Files.deleteIfExists(input); }
    }
    @Test public void widgetShellStreamsDumpsLargerThanAndroidArgumentLimit() throws Exception {
        String dump = "Providers:\n" + "irrelevant provider metadata\n".repeat(12000)
            + "Widgets:\n  [0] id=1\n provider=ProviderId{cmp:ComponentInfo{com.widget/.Widget}}\nHosts:\n";
        assertTrue(dump.length() > 262144);
        ResetPipeline.Result result = runWidgetShell(dump, 0);
        assertEquals(0, result.code());
        assertFalse(result.output().contains("irrelevant provider"));
        assertEquals(Set.of("com.widget"), ResetPipeline.widgetProviders(result.output()));
    }
    @Test public void widgetShellPreservesProducerFailureEvenWithValidSections() throws Exception {
        assertEquals(7, runWidgetShell("Widgets:\nHosts:\n", 7).code());
    }
    @Test public void widgetShellRejectsServiceErrorsOutsideValidSections() throws Exception {
        for (String error : List.of("DUMP TIMEOUT: appwidget", "Permission Denial: cannot dump",
                "SecurityException: denied", "Error dumping service info: unavailable")) {
            ResetPipeline.Result result = runWidgetShell("Widgets:\nHosts:\n" + error + "\n", 0);
            assertNotEquals(0, result.code());
            assertTrue(result.output().contains(error));
        }
    }
    @Test public void widgetShellRejectsMissingSectionsAndKeepsBoundedDiagnostic() throws Exception {
        ResetPipeline.Result result = runWidgetShell("service unavailable\n" + "x".repeat(200000), 0);
        assertNotEquals(0, result.code());
        assertTrue(result.output().contains("WIDGET_DUMP_FAILED"));
        assertTrue(result.output().contains("service unavailable"));
        assertTrue(result.output().length() < 1800);
        assertNotEquals(0, runWidgetShell("Widgets:\nmissing hosts\n", 0).code());
        assertEquals(0, runWidgetShell("Widgets:\nHosts:\n", 0).code());
    }
    @Test public void widgetQueryRetriesIncompleteAndTimeoutResponsesAndRecordsRecovery() throws Exception {
        List<ResetPipeline.Result> replies = new ArrayList<>(List.of(
            new ResetPipeline.Result(0, "WIDGET_DUMP_FAILED code=0\nservice starting"),
            new ResetPipeline.Result(124, "slow dump"),
            new ResetPipeline.Result(0, "Widgets:\nHosts:\n")));
        ResetPipeline pipeline = new ResetPipeline(new Fake() {
            @Override public ResetPipeline.Result run(String command, int seconds) { return replies.remove(0); }
        }, p -> {}, Set.of());
        assertTrue(pipeline.queryWidgetProviders().isEmpty());
        assertTrue(replies.isEmpty());
        assertTrue(pipeline.notes.get(0).contains("service starting"));
        assertTrue(pipeline.notes.get(0).contains("code=124"));
    }
    @Test public void widgetQueryNeverAcceptsTruncatedOrIncompleteResponsesAsEmpty() {
        for (ResetPipeline.Result response : List.of(new ResetPipeline.Result(0, ""),
                new ResetPipeline.Result(0, "Widgets:\n"),
                new ResetPipeline.Result(0, "Widgets:\nHosts:\n", true),
                new ResetPipeline.Result(1, "Permission denied"))) {
            int[] attempts = {0};
            ResetPipeline pipeline = new ResetPipeline(new Fake() {
                @Override public ResetPipeline.Result run(String command, int seconds) { attempts[0]++; return response; }
            }, p -> {}, Set.of());
            IOException error = assertThrows(IOException.class, pipeline::queryWidgetProviders);
            assertEquals(3, attempts[0]);
            assertTrue(error.getMessage().contains("3차 code="));
            assertTrue(error.getMessage().contains(response.output().isBlank() ? "<빈 응답>" : response.output()));
        }
    }
    @Test public void widgetQueryDoesNotRetryConnectionLoss() {
        int[] attempts = {0};
        ResetPipeline pipeline = new ResetPipeline(new ResetPipeline.Bridge() {
            public ResetPipeline.Result run(String c, int seconds) throws Exception {
                attempts[0]++; throw new ResetPipeline.ConnectionLost("disconnected");
            }
            public void copy(String a, String b) {}
        }, p -> {}, Set.of());
        assertThrows(ResetPipeline.ConnectionLost.class, pipeline::queryWidgetProviders);
        assertEquals(1, attempts[0]);
    }
    @Test public void integratedSearchBarDoesNotBlockWidgetCleanup() {
        String dump = "Widgets:\n  [0] id=119\n"
            + " provider=ProviderId{cmp:ComponentInfo{com.google.android.googlequicksearchbox/.PremiumSearchWidgetProvider}}\n"
            + " options=Bundle[{searchIndicator=true, qsb_blur_mode=1}]\nHosts:\n";
        assertTrue(ResetPipeline.widgetProviders(dump).isEmpty());
    }
    @Test public void partiallyRegisteredHotseatSearchIsAlsoPreserved() {
        String dump = "Widgets:\n  [0] id=119\n"
            + " provider=ProviderId{cmp:ComponentInfo{com.google.android.googlequicksearchbox/.PremiumSearchWidgetProvider}}\n"
            + " options=Bundle[{searchIndicator=true, hotseat_width=274}]\nHosts:\n";
        assertTrue(ResetPipeline.widgetProviders(dump).isEmpty());
    }
    private static Fake fontFake(String density, String weight) {
        return fontFake(density, weight, "null");
    }
    private static Fake fontFake(String density, String weight, String hold) {
        return new Fake() {
            @Override public ResetPipeline.Result run(String command, int seconds) {
                commands.add(command);
                if (command.equals("wm density")) return new ResetPipeline.Result(0, density);
                if (command.equals("settings --user 0 get system font_scale")) return new ResetPipeline.Result(0, "1.0");
                if (command.equals("settings --user 0 get secure font_weight_adjustment")) return new ResetPipeline.Result(0, weight);
                if (command.equals("settings --user 0 get secure long_press_timeout")) return new ResetPipeline.Result(0, hold);
                return new ResetPipeline.Result(0, "");
            }
        };
    }
    @Test public void fontResetAlsoRestoresDisplayZoomAndSecureBoldSetting() throws Exception {
        Fake fake = fontFake("Physical density: 600\n", "0");
        new ResetPipeline(fake, p -> {}, Set.of()).step(12, "en-US", "SM-S948N");
        assertTrue(fake.commands.contains("settings --user 0 put secure font_weight_adjustment 0"));
        assertTrue(fake.commands.contains("wm density reset"));
        assertTrue(fake.commands.contains("settings --user 0 delete secure long_press_timeout"));
    }
    @Test public void fontResetCannotPassWithZoomOrBoldStillApplied() {
        assertThrows(IOException.class, () -> new ResetPipeline(fontFake("Physical density: 600\nOverride density: 720\n", "0"), p -> {}, Set.of()).step(12, "en-US", "SM-S948N"));
        assertThrows(IOException.class, () -> new ResetPipeline(fontFake("Physical density: 600\n", "300"), p -> {}, Set.of()).step(12, "en-US", "SM-S948N"));
        assertThrows(IOException.class, () -> new ResetPipeline(fontFake("Physical density: 600\n", "0", "1500"), p -> {}, Set.of()).step(12, "en-US", "SM-S948N"));
    }
    @Test public void integratedSearchFlagsDoNotHideOtherWidgetsOrOrdinaryGoogleWidgets() {
        String dump = "Widgets:\n  [0] id=119\n"
            + " provider=ProviderId{cmp:ComponentInfo{com.google.android.googlequicksearchbox/.PremiumSearchWidgetProvider}}\n"
            + " options=Bundle[{searchIndicator=true, qsb_blur_mode=1}]\n"
            + "  [1] id=120\n provider=ProviderId{cmp:ComponentInfo{com.sec.android.daemonapp/.WeatherWidget}}\n"
            + "  [2] id=121\n provider=ProviderId{cmp:ComponentInfo{com.samsung.android.smartsuggestions/.SuggestionWidget}}\n"
            + "  [3] id=122\n provider=ProviderId{cmp:ComponentInfo{com.google.android.googlequicksearchbox/.UserSearchWidget}}\n"
            + " options=Bundle[{searchIndicator=false, qsb_blur_mode=1}]\nHosts:\n";
        assertEquals(Set.of("com.sec.android.daemonapp", "com.samsung.android.smartsuggestions",
            "com.google.android.googlequicksearchbox"), ResetPipeline.widgetProviders(dump));
    }
    @Test public void launcherResetDoesNotRequireSearchBarSettings() throws Exception {
        Fake fake = new Fake() {
            @Override public ResetPipeline.Result run(String command, int seconds) {
                commands.add(command);
                if (command.contains("LanguageHomePlacement"))
                    throw new AssertionError("Launcher reset must not open search settings");
                if (command.startsWith("pm list packages"))
                    return new ResetPipeline.Result(0, "package:com.sec.android.app.launcher\n");
                if (command.startsWith("am start -W")) return new ResetPipeline.Result(0, "Status: ok");
                if (command.equals(ResetPipeline.WIDGET_QUERY)) return new ResetPipeline.Result(0, "Widgets:\nHosts:\n");
                return new ResetPipeline.Result(0, "Success");
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.step(15, "ja-JP", "SM-S918N");
        assertTrue(pipeline.cleared.contains("com.sec.android.app.launcher"));
        assertTrue(fake.commands.contains(ResetPipeline.WIDGET_QUERY));
        assertTrue(pipeline.warnings.isEmpty());
    }
    @Test public void launcherRestoresDisabledProvidersWhenRestartFails() {
        Fake fake = new Fake() {
            int starts;
            @Override public ResetPipeline.Result run(String command, int seconds) {
                commands.add(command);
                if (command.startsWith("pm list packages"))
                    return new ResetPipeline.Result(0, "package:com.sec.android.app.launcher\n");
                if (command.startsWith("am start -W"))
                    return new ResetPipeline.Result(0, ++starts == 1 ? "Status: ok" : "Status: timeout");
                if (command.startsWith("pm path")) return new ResetPipeline.Result(0, "package:/data/app/test/base.apk");
                if (command.equals(ResetPipeline.WIDGET_QUERY))
                    return new ResetPipeline.Result(0, "Widgets:\n provider=ProviderId{cmp:ComponentInfo{com.widget/.Widget}}\nHosts:\n");
                return new ResetPipeline.Result(0, "Success");
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        assertThrows(IOException.class, () -> pipeline.step(15, "ja-JP", "SM-S918N"));
        assertTrue(fake.commands.contains("pm disable-user --user 0 'com.widget'"));
        assertEquals("pm enable --user 0 'com.widget'", fake.commands.get(fake.commands.size() - 1));
        assertTrue(pipeline.pending.isEmpty());
    }
    @Test public void wallpaperRequiresNewHomeAndLockWithActiveEngines() throws Exception {
        String home = "mLastWallpaper state:\n User 0: id=41\n  mName=WallpaperSetter\n     mDisplayId=0\n     mEngine=proxy\n";
        String lock = "mLastLockWallpaper state:\n User 0: id=42\n  mName=WallpaperSetter\n     mDisplayId=0\n     mEngine=proxy\n";
        String otherUser = " User 10: id=51\n  mName=WallpaperSetter\n     mDisplayId=0\n     mEngine=proxy\n";
        ResetPipeline.WallpaperState before = ResetPipeline.wallpaperState(home + lock);
        String newHome = home.replace("id=41", "id=43");
        String newLock = lock.replace("id=42", "id=44");
        assertFalse(ResetPipeline.wallpaperState(newHome + lock).replaced(before));
        assertFalse(ResetPipeline.wallpaperState(newHome + newLock.replace("mEngine=proxy", "mEngine=null")
            + otherUser).replaced(before));
        assertFalse(ResetPipeline.wallpaperState(newHome + newLock.replace("mDisplayId=0", "mDisplayId=1")).replaced(before));
        assertTrue(ResetPipeline.wallpaperState(newHome + newLock).replaced(before));
        assertThrows(IOException.class, () -> ResetPipeline.wallpaperState("wallpaper state unavailable"));
    }
    @Test public void androidCompatibleAccountParserHandlesIndentedEntries() {
        assertEquals(1, ResetPipeline.nonSamsungAccounts("Accounts: 2\n  Account {name=contains}brace, type=com.google}\n  Account {name=s, type=com.samsung}\n"));
        assertThrows(IllegalArgumentException.class,()->ResetPipeline.nonSamsungAccounts("Account {malformed}\nSome unrelated output\n"));
    }
    @Test public void missingOptionalBrowserDoesNotFailOrInstall() throws Exception {
        Fake fake = new Fake() {
            @Override public ResetPipeline.Result run(String command, int seconds) {
                commands.add(command);
                if (command.startsWith("pm list packages")) return new ResetPipeline.Result(0, "");
                return new ResetPipeline.Result(0, "Success");
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.step(14, "ja-JP", "SM-S948N");
        assertTrue(pipeline.warnings.isEmpty()); assertFalse(pipeline.manual);
        assertEquals(1, pipeline.notes.size());
        assertFalse(fake.commands.stream().anyMatch(c -> c.startsWith("cmd package install-existing") && c.contains("sbrowser")));
    }

    @Test public void packageVersionUsesSmallQueryWhenFullDumpWouldBeTruncated() throws Exception {
        Fake fake = new Fake() {
            @Override public ResetPipeline.Result run(String cmd, int seconds) {
                commands.add(cmd);
                if(cmd.startsWith("dumpsys package"))return new ResetPipeline.Result(0,"x".repeat(64000),true);
                return new ResetPipeline.Result(0,"package:com.alphainventor.filemanager versionCode:2103060\n");
            }
        };
        ResetPipeline p=new ResetPipeline(fake,s->{},Set.of());
        assertEquals(2103060L,p.packageVersion("com.alphainventor.filemanager"));
        assertFalse(fake.commands.stream().anyMatch(c->c.startsWith("dumpsys package")));
    }
    @Test public void packageVersionRejectsOtherPackagesAndMissingVersion() {
        for(String output:List.of("package:com.alphainventor.filemanager.clone versionCode:99999999\n",
                "package:com.alphainventor.filemanager\n", "package:com.alphainventor.filemanager versionCode:-1\n")) {
            Fake fake=new Fake(){@Override public ResetPipeline.Result run(String c,int s){return new ResetPipeline.Result(0,output);}};
            assertThrows(IOException.class,()->new ResetPipeline(fake,s->{},Set.of()).packageVersion("com.alphainventor.filemanager"));
        }
    }
    @Test public void packageVersionCannotAcceptFailedOrTruncatedQuery() {
        String output="package:com.alphainventor.filemanager versionCode:2103060\n";
        for(ResetPipeline.Result result:List.of(new ResetPipeline.Result(1,output),new ResetPipeline.Result(0,output,true))) {
            Fake fake=new Fake(){@Override public ResetPipeline.Result run(String c,int s){return result;}};
            assertThrows(IOException.class,()->new ResetPipeline(fake,s->{},Set.of()).packageVersion("com.alphainventor.filemanager"));
        }
    }
    static class NmapFake extends Fake {
        long version=BuildConfig.NMAP_VERSION_CODE-1;
        boolean failWrite, disabled, ignoreEnable;
        final List<String> copies=new ArrayList<>();
        @Override public void copy(String asset,String destination){copies.add(asset);}
        @Override public ResetPipeline.Result run(String command,int seconds){
            commands.add(command);
            if(command.startsWith("pm list packages --show-versioncode"))return new ResetPipeline.Result(0,"package:com.nhn.android.nmap versionCode:"+version+"\n");
            if(command.startsWith("pm list packages"))return new ResetPipeline.Result(0,command.contains(" -e ")&&disabled?"":"package:com.nhn.android.nmap\n");
            if(command.startsWith("pm install-create"))return new ResetPipeline.Result(0,"Success: created install session [123]");
            if(command.startsWith("pm install-write")&&failWrite)return new ResetPipeline.Result(1,"Failure [INVALID_APK]");
            if(command.startsWith("pm install-commit"))version=BuildConfig.NMAP_VERSION_CODE;
            if(command.startsWith("pm enable")&&!ignoreEnable)disabled=false;
            return new ResetPipeline.Result(0,"Success");
        }
    }
    ResetPipeline nmapPipeline(NmapFake fake){
        return new ResetPipeline(fake,p->{},Set.of());
    }
    @Test public void updatesNmapWithEverySplitAndChecksEnabledWithoutOpeningApp() throws Exception {
        NmapFake fake=new NmapFake();fake.disabled=true;nmapPipeline(fake).prepareNmap();
        assertEquals(Arrays.asList(BuildConfig.NMAP_APKS),fake.copies);
        assertEquals(BuildConfig.NMAP_APKS.length,fake.commands.stream().filter(c->c.startsWith("pm install-write")).count());
        assertTrue(fake.commands.stream().anyMatch(c->c.startsWith("pm install-commit")));
        assertFalse(fake.disabled);
        assertTrue(fake.commands.stream().anyMatch(c->c.startsWith("pm list packages -e")));
        assertFalse(fake.commands.stream().anyMatch(c->c.startsWith("am ")||c.startsWith("pidof")||c.contains("resolve-activity")));
        assertFalse(fake.commands.stream().anyMatch(c->c.startsWith("pm uninstall")));
    }
    @Test public void newerNmapSkipsInstallButChecksEnabledWithoutOpeningApp() throws Exception {
        NmapFake fake=new NmapFake();fake.version=BuildConfig.NMAP_VERSION_CODE+1;nmapPipeline(fake).prepareNmap();
        assertTrue(fake.copies.isEmpty());
        assertFalse(fake.commands.stream().anyMatch(c->c.startsWith("pm install-create")));
        assertTrue(fake.commands.stream().anyMatch(c->c.startsWith("pm list packages -e")));
        assertFalse(fake.commands.stream().anyMatch(c->c.startsWith("am ")||c.startsWith("pidof")||c.contains("resolve-activity")));
    }
    @Test public void nmapStillDisabledAfterEnableCannotPass() throws Exception {
        NmapFake fake=new NmapFake();fake.disabled=true;fake.ignoreEnable=true;
        assertThrows(IOException.class,()->nmapPipeline(fake).prepareNmap());
    }
    @Test public void failedNmapSplitAbandonsSessionAndNeverCommits() throws Exception {
        NmapFake fake=new NmapFake();fake.failWrite=true;
        try{nmapPipeline(fake).prepareNmap();fail("Incomplete splits cannot be installed");}catch(IOException expected){}
        assertTrue(fake.commands.contains("pm install-abandon 123"));
        assertFalse(fake.commands.stream().anyMatch(c->c.startsWith("pm install-commit")));
        assertEquals(BuildConfig.NMAP_APKS.length,fake.commands.stream().filter(c->c.startsWith("rm -f")).count());
    }
    static class EssentialFake extends NmapFake {
        final Set<String> disabledPackages=new HashSet<>();
        EssentialFake(){version=BuildConfig.NMAP_VERSION_CODE;}
        @Override public ResetPipeline.Result run(String command,int seconds) {
            if (command.startsWith("dumpsys package " + ResetPipeline.LANGUAGE))
                return new ResetPipeline.Result(0, "android.permission.CHANGE_CONFIGURATION: granted=true");
            if (command.startsWith("cmd appops get --user 0 " + ResetPipeline.LANGUAGE))
                return new ResetPipeline.Result(0, "WRITE_SETTINGS: allow");
            if(command.startsWith("pm list packages")) {
                commands.add(command);
                String pkg=command.substring(command.lastIndexOf(' ')+1).replace("'", "");
                if(command.contains(" --show-versioncode"))return new ResetPipeline.Result(0,"package:"+pkg+" versionCode:"+version+"\n");
                return new ResetPipeline.Result(0,command.contains(" -e ")&&disabledPackages.contains(pkg)?"":"package:"+pkg+"\n");
            }
            if(command.startsWith("pm enable")) {
                String pkg=command.substring(command.lastIndexOf(' ')+1).replace("'", "");
                if(pkg.equals(ResetPipeline.SELF)||pkg.equals(ResetPipeline.SHIZUKU))
                    throw new AssertionError("Package state change kills live reset infrastructure");
                disabledPackages.remove(pkg);
            }
            return super.run(command,seconds);
        }
    }
    @Test public void essentialStepNeverChangesActiveSelfOrShizukuPackageState() throws Exception {
        EssentialFake fake=new EssentialFake();
        fake.disabledPackages.add("com.alphainventor.filemanager");
        ResetPipeline pipeline=nmapPipeline(fake);pipeline.step(13,"ja-JP","SM-S938N");
        assertTrue(pipeline.warnings.isEmpty());
        assertTrue(fake.disabledPackages.isEmpty());
        assertEquals(1,fake.commands.stream().filter(c->c.startsWith("pm enable")).count());
        assertTrue(fake.commands.stream().anyMatch(c->c.startsWith("pm enable")&&c.contains("com.alphainventor.filemanager")));
    }
    @Test public void disabledInfrastructureIsReportedWithoutTryingToRestartIt() throws Exception {
        for(String pkg:List.of(ResetPipeline.SELF,ResetPipeline.SHIZUKU)) {
            EssentialFake fake=new EssentialFake();fake.disabledPackages.add(pkg);
            ResetPipeline failed=nmapPipeline(fake); failed.step(13,"ja-JP","SM-S938N"); assertFalse(failed.warnings.isEmpty());
            assertFalse(fake.commands.stream().anyMatch(c->c.startsWith("pm enable")));
        }
    }
    @Test public void fileManagerDeepSleepIsAdvisoryAndNeverUninstalls() throws Exception {
        EssentialFake fake = new EssentialFake() {
            @Override public ResetPipeline.Result run(String cmd, int sec) {
                if (cmd.startsWith("pm enable") && cmd.contains("com.alphainventor.filemanager"))
                    return new ResetPipeline.Result(255, "SecurityException: Shell cannot change component state");
                return super.run(cmd, sec);
            }
        };
        fake.disabledPackages.add("com.alphainventor.filemanager");
        ResetPipeline pipeline=nmapPipeline(fake); pipeline.step(13,"ko-KR","SM-S938N");
        assertTrue(pipeline.warnings.isEmpty());
        assertTrue(pipeline.advisories.stream().anyMatch(n->n.contains("딥 슬립")));
        assertFalse(fake.commands.stream().anyMatch(c->c.startsWith("pm uninstall")));
    }
    @Test public void directClearPreservesFileManagerSmbSettings() throws Exception {
        Fake fake = new Fake();
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.clear("com.alphainventor.filemanager");
        assertTrue(fake.commands.isEmpty());
        assertTrue(pipeline.warnings.isEmpty());
        assertFalse(pipeline.failedClears.contains("com.alphainventor.filemanager"));
    }
    @Test public void maintainedAppsClearSkipsFileManagerButStillClearsMap() throws Exception {
        Fake fake = new Fake() {
            @Override public ResetPipeline.Result run(String cmd, int seconds) {
                commands.add(cmd);
                if(cmd.startsWith("pm list packages"))return new ResetPipeline.Result(0,"package:"+cmd.substring(cmd.lastIndexOf(' ')+1).replace("'", ""));
                return new ResetPipeline.Result(0, "Success");
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.step(2,"ja-JP","SM-S918N");
        assertFalse(fake.commands.stream().anyMatch(c -> c.contains("com.alphainventor.filemanager")));
        assertTrue(fake.commands.stream().anyMatch(c -> c.startsWith("pm clear") && c.contains("com.nhn.android.nmap")));
        assertTrue(fake.commands.stream().anyMatch(c -> c.startsWith("pm clear") && c.contains(ResetPipeline.LOCARORA)));
        assertTrue(pipeline.warnings.isEmpty());
    }
    @Test public void dataClearContinuesAfterOneFailureAndCachesOnlySuccesses() throws Exception {
        Fake fake = new Fake() {
            @Override public ResetPipeline.Result run(String cmd, int seconds) {
                commands.add(cmd);
                if(cmd.startsWith("pm list packages"))return new ResetPipeline.Result(0,"package:"+cmd.substring(cmd.lastIndexOf(' ')+1).replace("'", ""));
                return new ResetPipeline.Result(0,cmd.contains("bad.app")?"Failed":"Success");
            }
        };
        ResetPipeline pipeline=new ResetPipeline(fake,p->{},Set.of());
        pipeline.clear("bad.app","good.app"); pipeline.clear("good.app");
        assertFalse(pipeline.warnings.isEmpty());
        assertEquals(1,fake.commands.stream().filter(c->c.startsWith("pm clear")&&c.contains("good.app")).count());
        assertFalse(pipeline.cleared.contains("bad.app"));
    }

    static class FinalFake extends Fake {
        boolean remainingAccount, remainingApp, brokenAccounts;
        @Override public ResetPipeline.Result run(String cmd,int seconds) {
            commands.add(cmd);
            if(cmd.equals(ResetPipeline.ACCOUNT_QUERY))return new ResetPipeline.Result(0,brokenAccounts?"Permission denied":remainingAccount?"Accounts: 1\nAccount {name=redacted, type=com.google}\n":"Accounts: 0\n");
            if(cmd.equals("pm list packages --user 0 -3"))return new ResetPipeline.Result(0,remainingApp?"package:customer.app\n":"");
            if(cmd.startsWith("pm list packages"))return new ResetPipeline.Result(0,"package:"+cmd.substring(cmd.lastIndexOf(' ')+1).replace("'", "")+(cmd.contains(" --show-versioncode")?" versionCode:999999999":"")+"\n");
            if(cmd.startsWith("dumpsys wallpaper"))return new ResetPipeline.Result(0,"mName=WallpaperSetter");
            if(cmd.startsWith("dumpsys package " + ResetPipeline.LANGUAGE))return new ResetPipeline.Result(0,"android.permission.CHANGE_CONFIGURATION: granted=true");
            if(cmd.startsWith("cmd appops get --user 0 " + ResetPipeline.LANGUAGE))return new ResetPipeline.Result(0,"WRITE_SETTINGS: allow");
            return new ResetPipeline.Result(0,"ko-KR");
        }
    }
    @Test public void finalVerificationCannotHideRemainingCustomerAccountsOrApps() throws Exception {
        FinalFake fake=new FinalFake();fake.remainingAccount=true;fake.remainingApp=true;
        ResetPipeline p=new ResetPipeline(fake,x->{},Set.of());p.step(17,"ko-KR","SM-S938N");
        assertEquals(1,p.finalAccountCount);assertFalse(p.finalUserAppsClear);assertFalse(p.warnings.isEmpty());
        assertFalse(p.summaryText.contains("남은 비삼성 계정: 0개"));
    }
    @Test public void unknownAccountInventoryIsNotZero() throws Exception {
        FinalFake fake=new FinalFake();fake.brokenAccounts=true;
        ResetPipeline p=new ResetPipeline(fake,x->{},Set.of());p.step(17,"ko-KR","SM-S938N");
        assertEquals(-1,p.finalAccountCount);assertFalse(p.warnings.isEmpty());
        assertFalse(p.summaryText.contains("남은 비삼성 계정: 0개"));
    }
    @Test public void finalVerificationUsesFreshBatchAndStillRejectsDisabledApp() throws Exception {
        List<String> requiredPackages = List.of("com.nhn.android.nmap", "com.alphainventor.filemanager",
            ResetPipeline.SELF, ResetPipeline.SHIZUKU, ResetPipeline.LOCARORA, ResetPipeline.LANGUAGE);
        FinalFake fake = new FinalFake() {
            @Override public ResetPipeline.Result run(String cmd, int seconds) {
                if (cmd.equals("pm list packages --show-versioncode --user 0") || cmd.equals("pm list packages -e --user 0")) {
                    commands.add(cmd);
                    StringJoiner list = new StringJoiner("\n");
                    for (String pkg : requiredPackages) {
                        if (cmd.contains("--show-versioncode")) list.add("package:" + pkg + " versionCode:999999999");
                        else if (!pkg.equals(ResetPipeline.LOCARORA)) list.add("package:" + pkg);
                    }
                    return new ResetPipeline.Result(0, list.toString());
                }
                return super.run(cmd, seconds);
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.step(17, "ko-KR", "SM-S918N");
        assertEquals(3L, fake.commands.stream().filter(c -> c.startsWith("pm list packages")).count());
        assertEquals(1, pipeline.warnings.size());
        assertTrue(pipeline.warnings.get(0).contains(ResetPipeline.LOCARORA));
        assertTrue(pipeline.warnings.get(0).contains("활성 상태"));
    }

    @Test public void languageInstallProvisionsPermissionsAndDoesNotReinstallCurrentVersion() throws Exception {
        FinalFake fake = new FinalFake() {
            boolean installed;
            @Override public ResetPipeline.Result run(String command, int seconds) {
                if (command.startsWith("pm install -r --user 0 ") && command.contains("language.apk")) {
                    commands.add(command);
                    installed = true;
                    return new ResetPipeline.Result(0, "Success");
                }
                if (!installed && command.startsWith("pm list packages") && command.contains(ResetPipeline.LANGUAGE)) {
                    commands.add(command);
                    return new ResetPipeline.Result(0, "");
                }
                return super.run(command, seconds);
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.prepareLanguageApp();
        pipeline.prepareLanguageApp();
        assertEquals(1, fake.commands.stream().filter(c -> c.startsWith("pm install -r")).count());
        assertTrue(fake.commands.contains("pm grant --user 0 " + ResetPipeline.LANGUAGE + " android.permission.CHANGE_CONFIGURATION"));
        assertTrue(fake.commands.contains("cmd appops set --user 0 " + ResetPipeline.LANGUAGE + " WRITE_SETTINGS allow"));
        assertTrue(ResetPipeline.KEEP.contains(ResetPipeline.LANGUAGE));
    }

    @Test public void locaroraUpdatesOldVersionAndKeepsCurrentVersion() throws Exception {
        FinalFake fake = new FinalFake() {
            long version = BuildConfig.LOCARORA_VERSION_CODE - 1;
            @Override public ResetPipeline.Result run(String command, int seconds) {
                if (command.startsWith("pm install -r --user 0 ") && command.contains("locarora.apk")) {
                    commands.add(command);
                    version = BuildConfig.LOCARORA_VERSION_CODE;
                    return new ResetPipeline.Result(0, "Success");
                }
                if (command.startsWith("pm list packages --show-versioncode") && command.contains(ResetPipeline.LOCARORA)) {
                    commands.add(command);
                    return new ResetPipeline.Result(0, "package:" + ResetPipeline.LOCARORA + " versionCode:" + version);
                }
                return super.run(command, seconds);
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.prepareLocaroraApp();
        pipeline.prepareLocaroraApp();
        assertEquals(1, fake.commands.stream().filter(c -> c.startsWith("pm install -r")).count());
        assertTrue(ResetPipeline.KEEP.contains(ResetPipeline.LOCARORA));
    }

    @Test public void failedHomePlacementIsReportedAfterRecentTaskCleanup() throws Exception {
        FinalFake fake = new FinalFake() {
            @Override public ResetPipeline.Result run(String command, int seconds) {
                if (command.contains("RecentTasksCleaner") || command.contains("LanguageHomePlacement")
                        || command.startsWith("pm path")) {
                    commands.add(command);
                    if (command.contains("RecentTasksCleaner")) return new ResetPipeline.Result(0, "SUCCESS:RECENTS_EMPTY");
                    if (command.startsWith("pm path")) return new ResetPipeline.Result(0, "package:/data/app/test/base.apk");
                    return new ResetPipeline.Result(1, "FAIL:목표 칸이 사용 중입니다.");
                }
                return super.run(command, seconds);
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.step(18, "ja-JP", "SM-S918N");
        assertTrue(fake.commands.get(0).contains("RecentTasksCleaner"));
        assertTrue(fake.commands.get(fake.commands.size() - 1).contains("LanguageHomePlacement"));
        assertTrue(pipeline.manual);
        assertTrue(pipeline.warnings.stream().anyMatch(warning -> warning.contains("목표 칸")));
        assertFalse(pipeline.warnings.stream().anyMatch(warning -> warning.contains("최근 앱")));
    }

    @Test public void unverifiedRecentTaskCleanupStillRunsHomePlacement() throws Exception {
        FinalFake fake = new FinalFake() {
            @Override public ResetPipeline.Result run(String command, int seconds) {
                if (command.contains("RecentTasksCleaner")) return new ResetPipeline.Result(0, "SUCCESS: Removed 1 recent tasks");
                if (command.startsWith("pm path")) return new ResetPipeline.Result(0, "package:/data/app/test/base.apk");
                if (command.contains("LanguageHomePlacement")) return new ResetPipeline.Result(0, "SUCCESS:MAIN_HOME_LAYOUT");
                return super.run(command, seconds);
            }
        };
        ResetPipeline pipeline = new ResetPipeline(fake, p -> {}, Set.of());
        pipeline.step(18, "ja-JP", "SM-S918N");
        assertEquals(List.of("최근 앱 목록이 비어 있는지 확인 필요"), pipeline.warnings);
        assertTrue(pipeline.notes.stream().anyMatch(note -> note.contains("메인 홈 1페이지 확인")));
    }

}
