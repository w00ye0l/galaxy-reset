package com.forholiday.galaxyreset;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;

/** Read-only, unindexed filesystem inventory shared by the phone and PC. */
public final class StorageInspector {
    static final String ROOT = "/storage/emulated/0";
    static final int LIMIT = 8;
    static final String HEADER = "STORAGE_SCAN_V1", END = "END_STORAGE_SCAN_V1";
    public static final class Inventory {
        long files, markers, errors;
        final List<String> blocked = new ArrayList<>(), reasons = new ArrayList<>(), samples = new ArrayList<>();
        void error(Path path, Exception error) {
            errors++;
            if (blocked.size() < LIMIT) {
                blocked.add(sample(path.toString())); reasons.add(error.getClass().getSimpleName());
            }
        }
        public boolean verifiedEmpty() { return files == 0 && errors == 0; }
    }
    static String sample(String path) { return path.length() <= 512 ? path : path.substring(0, 512) + "…"; }
    static boolean marker(String path) {
        return path.endsWith("/.nomedia") || (path.contains("/.thumbnails/") && path.endsWith("/.database_uuid"));
    }
    static Inventory scan(Path root) {
        final Inventory result = new Inventory();
        try {
            Files.walkFileTree(root, new SimpleFileVisitor<Path>() {
                @Override public FileVisitResult visitFile(Path file, BasicFileAttributes attributes) {
                    if (marker(file.toString())) result.markers++;
                    else { result.files++; if (result.samples.size() < LIMIT) result.samples.add(sample(file.toString())); }
                    return FileVisitResult.CONTINUE;
                }
                @Override public FileVisitResult visitFileFailed(Path path, IOException error) {
                    result.error(path, error); return FileVisitResult.CONTINUE;
                }
                @Override public FileVisitResult postVisitDirectory(Path path, IOException error) {
                    if (error != null) result.error(path, error);
                    return FileVisitResult.CONTINUE;
                }
            });
        } catch (Exception e) { result.error(root, e); }
        return result;
    }
    static String encode(String value) { return Base64.getEncoder().encodeToString(value.getBytes(StandardCharsets.UTF_8)); }
    static String report(Inventory result) {
        StringBuilder out = new StringBuilder(HEADER + "\nFILES=" + result.files + "\nMARKERS=" + result.markers + "\nERRORS=" + result.errors + "\n");
        for (int i = 0; i < result.blocked.size(); i++) out.append("BLOCKED=").append(encode(result.blocked.get(i))).append(':').append(result.reasons.get(i)).append('\n');
        for (String path : result.samples) out.append("SAMPLE=").append(encode(path)).append('\n');
        return out.append(END).append('\n').toString();
    }
    static long number(String value) throws IOException {
        if (!value.matches("0|[1-9][0-9]*")) throw new IOException("저장소 검사 숫자 형식 오류");
        try { return Long.parseLong(value); } catch (NumberFormatException e) { throw new IOException("저장소 검사 숫자 범위 오류", e); }
    }
    static String path(String encoded) throws IOException {
        try {
            String value = new String(Base64.getDecoder().decode(encoded), StandardCharsets.UTF_8);
            if (!value.equals(ROOT) && !value.startsWith(ROOT + "/")) throw new IllegalArgumentException();
            return value;
        } catch (IllegalArgumentException e) { throw new IOException("저장소 검사 경로 형식 오류", e); }
    }
    static Inventory parse(String output) throws IOException {
        String[] lines = output.trim().split("\\R");
        if (lines.length < 5 || !lines[0].equals(HEADER) || !lines[lines.length - 1].equals(END))
            throw new IOException("저장소 검사 결과가 불완전합니다.");
        Inventory result = new Inventory(); Set<String> seen = new HashSet<>();
        for (int i = 1; i < lines.length - 1; i++) {
            String line = lines[i]; int equals = line.indexOf('=');
            if (equals < 0) throw new IOException("저장소 검사 결과 형식 오류");
            String key = line.substring(0, equals), value = line.substring(equals + 1);
            switch (key) {
                case "FILES": case "MARKERS": case "ERRORS":
                    if (!seen.add(key)) throw new IOException("저장소 검사 결과 중복");
                    long count = number(value);
                    if (key.equals("FILES")) result.files = count;
                    else if (key.equals("MARKERS")) result.markers = count; else result.errors = count;
                    break;
                case "BLOCKED":
                    int colon = value.lastIndexOf(':');
                    if (colon < 0 || !value.substring(colon + 1).matches("[A-Za-z0-9_$]+")) throw new IOException("저장소 오류 경로 형식 오류");
                    result.blocked.add(path(value.substring(0, colon))); result.reasons.add(value.substring(colon + 1)); break;
                case "SAMPLE": result.samples.add(path(value)); break;
                default: throw new IOException("알 수 없는 저장소 검사 결과");
            }
        }
        if (seen.size() != 3 || result.blocked.size() != Math.min(LIMIT, result.errors)
                || result.samples.size() != Math.min(LIMIT, result.files)) throw new IOException("저장소 검사 집계 불일치");
        return result;
    }
    static Set<String> recoverablePackages(Inventory inventory) {
        return recoverableKinds(inventory).isEmpty() ? Collections.emptySet() : Collections.singleton("com.samsung.android.video");
    }
    static Set<String> recoverableKinds(Inventory inventory) {
        Set<String> result = new LinkedHashSet<>();
        for (String path : inventory.blocked) {
            for (String type : List.of("data", "obb")) {
                String root = ROOT + "/Android/" + type + "/com.samsung.android.video";
                if (path.equals(root) || path.startsWith(root + "/")) result.add(type);
            }
        }
        return result;
    }
    static String problem(Inventory result) {
        List<String> details = new ArrayList<>();
        if (result.files > 0) details.add("실제 잔여 파일 " + result.files + "개");
        if (result.errors > 0) details.add("조회·검증 불가 " + result.errors + "건: " + String.join(", ", result.blocked));
        return "내부 저장소 확인 필요 · " + String.join(" · ", details);
    }
    public static void main(String[] args) {
        if (args.length != 0) { System.err.println("Unsupported storage inspector arguments"); System.exit(1); }
        Inventory result = scan(Paths.get(ROOT));
        System.out.print(report(result)); System.exit(result.errors == 0 ? 0 : 2);
    }
}
