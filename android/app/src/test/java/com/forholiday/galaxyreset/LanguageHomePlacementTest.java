package com.forholiday.galaxyreset;

import java.io.IOException;
import org.junit.Test;
import static org.junit.Assert.*;

public class LanguageHomePlacementTest {
    @Test public void longPressRespectsTheDevicesAccessibilityDelay() throws Exception {
        assertEquals(850, LanguageHomePlacement.configuredHoldMillis("400"));
        assertEquals(850, LanguageHomePlacement.configuredHoldMillis("null\n"));
        assertEquals(1750, LanguageHomePlacement.configuredHoldMillis("1500\n"));
        assertEquals(3250, LanguageHomePlacement.configuredHoldMillis("3000"));
    }
    @Test public void unreadableLongPressSettingDoesNotBecomeAnOrdinaryTap() {
        assertThrows(IOException.class, () -> LanguageHomePlacement.configuredHoldMillis("Permission denied"));
        assertThrows(IOException.class, () -> LanguageHomePlacement.configuredHoldMillis("-1"));
    }
}
