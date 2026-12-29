package com.forholiday.galaxyreset;

/** Requests Android's normal app-directory ownership repair for the approved video app only. */
public final class VideoStorageRepair {
    static String pathFor(String kind) {
        if (!kind.equals("data") && !kind.equals("obb")) throw new IllegalArgumentException("Unsupported video storage directory");
        return "/storage/emulated/0/Android/" + kind + "/com.samsung.android.video";
    }
    public static void main(String[] args) throws Exception {
        if (args.length != 1 || android.os.Process.myUid() != 2000)
            throw new SecurityException("Shell-only fixed video directory repair");
        String path = pathFor(args[0]);
        Object binder = Class.forName("android.os.ServiceManager").getMethod("getService", String.class).invoke(null, "mount");
        if (binder == null) throw new IllegalStateException("Storage manager unavailable");
        Object service = Class.forName("android.os.storage.IStorageManager$Stub")
            .getMethod("asInterface", android.os.IBinder.class).invoke(null, binder);
        Class.forName("android.os.storage.IStorageManager").getMethod("fixupAppDir", String.class).invoke(service, path);
        // The service may log an unsupported repair without throwing. Only a
        // subsequent complete physical inventory may certify cleanup success.
        System.out.println("REQUESTED:VIDEO_STORAGE_DIRECTORY_REPAIR");
    }
}
