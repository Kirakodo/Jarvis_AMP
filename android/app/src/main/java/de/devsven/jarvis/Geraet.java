package de.devsven.jarvis;

import android.content.ComponentName;
import android.content.Context;
import android.content.pm.PackageManager;
import android.os.Build;

/**
 * Welche Jarvis-App gehört auf dieses Gerät: "handy", "spot" (Echo Spot) oder "r1" (Rabbit R1).
 * Jede hat ihre eigene APK und Versionsnummer (Release android-app: jarvis.apk, jarvis-spot.apk, jarvis-r1.apk).
 * Die Handy-App erkennt einen Spot oder R1 selbst und holt beim nächsten Update die passende App (gleiche Kennung,
 * also ohne Neuinstallieren).
 */
final class Geraet {
    private Geraet() {}

    static String art(Context c) {
        if (!"handy".equals(GeraetArt.NAME)) return GeraetArt.NAME;
        String dev = (Build.DEVICE + " " + Build.PRODUCT).toLowerCase();
        if (dev.contains("rook")) return "spot";                           // Echo Spot 1. Gen (LineageOS)
        try {                                                              // R1: Jarvis schaltet beim Umflashen R1Home ein
            int st = c.getPackageManager().getComponentEnabledSetting(new ComponentName(c, c.getPackageName() + ".R1Home"));
            if (st == PackageManager.COMPONENT_ENABLED_STATE_ENABLED) return "r1";
        } catch (Exception ignored) {
        }
        return "handy";
    }
}
