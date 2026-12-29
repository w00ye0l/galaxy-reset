package com.forholiday.galaxyreset;

import org.junit.Test;
import static org.junit.Assert.*;

public class VideoStorageRepairTest {
    @Test public void repairScopeIsFixedToOwnerUsersVideoAppOnly() {
        assertEquals("/storage/emulated/0/Android/data/com.samsung.android.video", VideoStorageRepair.pathFor("data"));
        assertEquals("/storage/emulated/0/Android/obb/com.samsung.android.video", VideoStorageRepair.pathFor("obb"));
        assertThrows(IllegalArgumentException.class, () -> VideoStorageRepair.pathFor("../data"));
        assertThrows(IllegalArgumentException.class, () -> VideoStorageRepair.pathFor("data/com.alphainventor.filemanager"));
    }
}
