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
        leistenPflegen(a, dpm, ad, frei);
        try {
            if (frei) { a.stopLockTask(); return false; }
            android.app.ActivityManager am = (android.app.ActivityManager) a.getSystemService(Context.ACTIVITY_SERVICE);
            if (am == null || am.getLockTaskModeState() == android.app.ActivityManager.LOCK_TASK_MODE_NONE) a.startLockTask();
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    /**
     * Sven (20.12.): „Jarvis hört mich am Echo nicht.“ Im gesperrten Modus kann Android die Frage nach dem Mikrofon nicht zeigen
     * (keine System-Oberfläche, Lock-Task nur für Jarvis). Als Geräte-Besitzer gibt sich die App das Mikrofon selbst frei.
     */
    static void mikroFrei(Context c) {
        if (!aktiv(c)) return;
        try {
            DevicePolicyManager dpm = (DevicePolicyManager) c.getSystemService(Context.DEVICE_POLICY_SERVICE);
            dpm.setPermissionGrantState(admin(c), c.getPackageName(), android.Manifest.permission.RECORD_AUDIO,
                    DevicePolicyManager.PERMISSION_GRANT_STATE_GRANTED);
        } catch (Exception e) {
            android.util.Log.w("JarvisAbsturz", "Mikro-Freigabe: " + e);
        }
    }

    static final String SYSUI = "com.android.systemui";

    /** Leisten zur Fehlersuche zurück? Nur der PC setzt das (Intent android_leisten), am Gerät gibt es keinen Schalter. Standard: nein. */
    static boolean leistenAn(Context c) { return c.getSharedPreferences("jarvis_geraet", Context.MODE_PRIVATE).getBoolean("leisten_an", false); }

    static String leistenStand(Context c) { return c.getSharedPreferences("jarvis_geraet", Context.MODE_PRIVATE).getString("leisten_stand", ""); }

    /**
     * Sven (20.12.): „Der Echo zeigt beim Wischen immer noch Android, schalte es endlich komplett ab.“ Immersiv ausgeblendete Leisten
     * holt Android beim Wischen am Rand zurück, im Sperrmodus bleibt der Zurück-Pfeil. Ganz weg sind sie nur ohne System-Oberfläche.
     * Als Geräte-Besitzer blendet die App sie selbst aus (setApplicationHidden), ganz ohne PC/USB. Nur auf Echo/R1, nie auf Handys.
     * Klappt das auf einem Gerät nicht, macht es der PC per USB mit root (pm disable-user). Zurück nur vom PC: --ez android_leisten true oder android_frei.
     */
    static void leistenPflegen(Context c, DevicePolicyManager dpm, ComponentName ad, boolean frei) {
        String art = Geraet.art(c);
        if (!"spot".equals(art) && !"r1".equals(art)) return;
        boolean weg = !frei && !leistenAn(c);
        String stand;
        try {
            boolean ist = dpm.isApplicationHidden(ad, SYSUI);
            boolean ok = ist == weg || dpm.setApplicationHidden(ad, SYSUI, weg);
            stand = ok ? (weg ? "weg" : "an") : (weg ? "ging nicht (Android erlaubt es nicht)" : "zurückholen ging nicht");
        } catch (Exception e) {
            stand = "Fehler: " + e.getClass().getSimpleName() + " " + e.getMessage();
        }
        c.getSharedPreferences("jarvis_geraet", Context.MODE_PRIVATE).edit().putString("leisten_stand", stand).apply();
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
