package de.devsven.jarvis.helfer;

import android.app.Activity;
import android.app.ActivityManager;
import android.app.admin.DeviceAdminReceiver;
import android.app.admin.DevicePolicyManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.os.Build;
import android.provider.Settings;
import android.util.Log;

import java.util.HashSet;
import java.util.Set;

/**
 * Jarvis-Firmware: Nach dem kompletten Löschen macht Jarvis die App per USB zum Geräte-Besitzer (dpm set-device-owner). Dann zeigt das Handy
 * nur noch die Konsole, Home und Benachrichtigungen sind gesperrt. Offen bleiben die Android-Einstellungen (Knopf „Android“), damit WLAN und Zurücksetzen
 * am Handy gehen. Ohne Löschen eingerichtete Handys sind nie Besitzer, dort ändert sich nichts.
 */
public final class Besitzer extends DeviceAdminReceiver {
    static ComponentName admin(Context c) {
        return new ComponentName(c, Besitzer.class);
    }

    private static DevicePolicyManager dpm(Context c) {
        return (DevicePolicyManager) c.getSystemService(Context.DEVICE_POLICY_SERVICE);
    }

    static boolean aktiv(Context c) {
        DevicePolicyManager d = dpm(c);
        return d != null && d.isDeviceOwnerApp(c.getPackageName());
    }

    @Override
    public void onProfileProvisioningComplete(Context c, Intent i) {
        kabel(c);
    }

    /** Nach der Einrichtung per QR-Code: USB-Debugging an, dann übernimmt Jarvis am Kabel. Die Konsole sperrt das Handy hier noch nicht. */
    static void kabel(Context c) {
        if (!aktiv(c)) return;
        try {
            dpm(c).setGlobalSetting(admin(c), Settings.Global.ADB_ENABLED, "1");
            Log.i("Jarvis-Helfer", "USB-Debugging eingeschaltet");
        } catch (RuntimeException e) {
            Log.w("Jarvis-Helfer", "USB-Debugging ging nicht an", e);
        }
    }

    static boolean gesperrt(Context c) {
        return ((ActivityManager) c.getSystemService(Context.ACTIVITY_SERVICE)).getLockTaskModeState() != ActivityManager.LOCK_TASK_MODE_NONE;
    }

    /** Welche App hinter den Android-Einstellungen steckt, heißt nicht überall gleich. */
    private static String einstellungen(Context c) {
        ComponentName n = new Intent(Settings.ACTION_SETTINGS).resolveActivity(c.getPackageManager());
        return n == null ? "com.android.settings" : n.getPackageName();
    }

    static void sperren(Activity a) {
        if (!aktiv(a)) return;
        DevicePolicyManager d = dpm(a);
        ComponentName ich = admin(a);
        try {
            d.setLockTaskPackages(ich, new String[]{a.getPackageName(), einstellungen(a)});
            if (Build.VERSION.SDK_INT >= 28) d.setLockTaskFeatures(ich, DevicePolicyManager.LOCK_TASK_FEATURE_GLOBAL_ACTIONS | DevicePolicyManager.LOCK_TASK_FEATURE_HOME);   // Ausschalten geht noch, Home führt zur Konsole
            d.setStatusBarDisabled(ich, true);
            d.setKeyguardDisabled(ich, true);
            IntentFilter f = new IntentFilter(Intent.ACTION_MAIN);
            f.addCategory(Intent.CATEGORY_HOME);
            f.addCategory(Intent.CATEGORY_DEFAULT);
            d.addPersistentPreferredActivity(ich, f, new ComponentName(a, Konsole.class));
            if (!gesperrt(a)) a.startLockTask();
        } catch (RuntimeException e) {
            Dienst.LOG.zeile("Sperre auf die Konsole ging nicht: " + Kern.kurz(e));
        }
    }

    /** Alle Apps mit einem Symbol verschwinden, bis auf Konsole und Einstellungen. Sie laufen dann auch nicht mehr im Hintergrund und geben Speicher frei. */
    static int ausblenden(Context c) {
        if (!aktiv(c)) return 0;
        DevicePolicyManager d = dpm(c);
        Set<String> weg = new HashSet<>();
        for (ResolveInfo r : c.getPackageManager().queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), PackageManager.MATCH_ALL)) weg.add(r.activityInfo.packageName);
        weg.remove(c.getPackageName());
        weg.remove(einstellungen(c));
        weg.remove("com.android.settings");
        int n = 0;
        for (String p : weg) {
            try {
                if (d.setApplicationHidden(admin(c), p, true)) n++;
            } catch (RuntimeException ignored) {
                // manche Systemteile gibt Android nicht her
            }
        }
        return n;
    }
}
