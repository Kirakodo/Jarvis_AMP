package de.devsven.jarvis;

import android.app.Activity;
import android.app.admin.DeviceAdminReceiver;
import android.app.admin.DevicePolicyManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.Rect;
import android.os.Build;
import android.view.View;

import java.util.ArrayList;
import java.util.List;

/**
 * Jarvis-Gerät (Echo Spot, Rabbit R1): Jarvis ist das System (Sven 19.12.: „nichts darf mehr von Android zu sehen sein“,
 * auch nicht beim Tippen/Wischen am Rand). Jarvis am PC macht die App beim Einrichten per adb zum Geräte-Besitzer
 * (dpm set-device-owner …/.Besitzer). Dann sperrt sie das Gerät auf sich selbst (Lock-Task ohne Leisten, Benachrichtigungen,
 * Home, Übersicht, Aus-Menü) und sperrt die Statusleiste. Auf normalen Handys ist die App nie Besitzer und es ändert sich nichts.
 */
public class Besitzer extends DeviceAdminReceiver {

    static ComponentName admin(Context c) { return new ComponentName(c, Besitzer.class); }

    static boolean aktiv(Context c) {
        DevicePolicyManager dpm = (DevicePolicyManager) c.getSystemService(Context.DEVICE_POLICY_SERVICE);
        return dpm != null && dpm.isDeviceOwnerApp(c.getPackageName());
    }

    /** Notausgang vom PC (am start … --ez android_frei true): bis zum nächsten Einrichten nicht sperren. */
    static boolean frei(Context c) { return c.getSharedPreferences("jarvis_geraet", Context.MODE_PRIVATE).getBoolean("frei", false); }

    static void setFrei(Context c, boolean f) { c.getSharedPreferences("jarvis_geraet", Context.MODE_PRIVATE).edit().putBoolean("frei", f).apply(); }

    /** Gerät auf Jarvis sperren (nur als Geräte-Besitzer). Rückgabe: ob gesperrt. */
    static boolean sperren(Activity a) {
        if (!aktiv(a)) return false;
        DevicePolicyManager dpm = (DevicePolicyManager) a.getSystemService(Context.DEVICE_POLICY_SERVICE);
        ComponentName ad = admin(a);
        boolean frei = frei(a);
        try {
            dpm.setLockTaskPackages(ad, new String[]{a.getPackageName()});
            // Nichts von Android: keine Leisten-Inhalte, keine Benachrichtigungen, kein Home/Übersicht, kein Aus-Menü
            if (Build.VERSION.SDK_INT >= 28) dpm.setLockTaskFeatures(ad, DevicePolicyManager.LOCK_TASK_FEATURE_NONE);
            dpm.setStatusBarDisabled(ad, !frei);   // Statusleiste lässt sich nicht herunterziehen
            dpm.setKeyguardDisabled(ad, !frei);    // keine Android-Sperre nach dem Bildschirm-Aus
            // Home-Taste/Start immer Jarvis
            IntentFilter f = new IntentFilter(Intent.ACTION_MAIN);
            f.addCategory(Intent.CATEGORY_HOME);
            f.addCategory(Intent.CATEGORY_DEFAULT);
            dpm.addPersistentPreferredActivity(ad, f, new ComponentName(a, MainActivity.class));
        } catch (Exception ignored) { }
        try {
            if (frei) { a.stopLockTask(); return false; }
            android.app.ActivityManager am = (android.app.ActivityManager) a.getSystemService(Context.ACTIVITY_SERVICE);
            if (am == null || am.getLockTaskModeState() == android.app.ActivityManager.LOCK_TASK_MODE_NONE) a.startLockTask();
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    /** Wischen an linkem/rechtem Rand gehört Jarvis (zurück-Wischen im HUD), nicht der Android-Geste. */
    static void raender(View v) {
        if (v == null || Build.VERSION.SDK_INT < 29) return;
        v.post(() -> {
            int w = v.getWidth(), h = v.getHeight();
            if (w <= 0 || h <= 0) return;
            int rand = Math.max(1, (int) (40 * v.getResources().getDisplayMetrics().density));
            List<Rect> r = new ArrayList<>();
            r.add(new Rect(0, 0, rand, h));
            r.add(new Rect(w - rand, 0, w, h));
            v.setSystemGestureExclusionRects(r);
        });
    }
}
