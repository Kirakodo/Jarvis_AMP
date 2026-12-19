package de.devsven.jarvis;

import android.app.ActivityManager;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Environment;
import android.os.StatFs;
import android.os.SystemClock;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.FileReader;

/** Werte dieses Handys (für HUD und Hintergrund-Dienst). */
final class DeviceInfo {
    private DeviceInfo() {}

    private static long readLong(String file) {
        try (BufferedReader r = new BufferedReader(new FileReader(file))) { return Long.parseLong(r.readLine().trim()); }
        catch (Exception e) { return -1; }
    }

    /**
     * Werte dieses Handys als JSON. Android lässt Apps die echte CPU-Auslastung nicht lesen (seit Android 8),
     * deshalb melden wir den aktuellen Takt im Verhältnis zum Höchsttakt als Ersatz.
     */
    static String get(Context ctx) {
        JSONObject o = new JSONObject();
        try {
            o.put("app", "android");
            o.put("host", Build.MANUFACTURER + " " + Build.MODEL);
            o.put("os", "Android " + Build.VERSION.RELEASE + " (API " + Build.VERSION.SDK_INT + ")");
            o.put("arch", Build.SUPPORTED_ABIS.length > 0 ? Build.SUPPORTED_ABIS[0] : "");
            o.put("cpu_name", Build.VERSION.SDK_INT >= 31 ? Build.SOC_MANUFACTURER + " " + Build.SOC_MODEL : Build.HARDWARE);
            int cores = Runtime.getRuntime().availableProcessors();
            o.put("cpu_count", cores);
            long cur = 0, max = 0;
            for (int i = 0; i < cores; i++) {
                long c = readLong("/sys/devices/system/cpu/cpu" + i + "/cpufreq/scaling_cur_freq");
                long m = readLong("/sys/devices/system/cpu/cpu" + i + "/cpufreq/cpuinfo_max_freq");
                if (c > 0 && m > 0) { cur += c; max += m; }
            }
            if (max > 0) o.put("cpu_freq_percent", Math.round(100.0 * cur / max));
            double gb = 1024.0 * 1024 * 1024;
            ActivityManager am = ctx.getSystemService(ActivityManager.class);
            if (am != null) {
                ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
                am.getMemoryInfo(mi);
                o.put("ram_total_gb", Math.round(mi.totalMem / gb * 10) / 10.0);
                o.put("ram_used_gb", Math.round((mi.totalMem - mi.availMem) / gb * 10) / 10.0);
                o.put("ram_percent", Math.round(100.0 * (mi.totalMem - mi.availMem) / mi.totalMem));
                o.put("ram_low", mi.lowMemory);
            }
            StatFs fs = new StatFs(Environment.getDataDirectory().getPath());
            long tot = fs.getTotalBytes(), free = fs.getAvailableBytes();
            o.put("disk_total_gb", Math.round(tot / gb));
            o.put("disk_used_gb", Math.round((tot - free) / gb));
            o.put("disk_percent", Math.round(100.0 * (tot - free) / tot));
            Intent b = ctx.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if (b != null) {
                int lvl = b.getIntExtra(BatteryManager.EXTRA_LEVEL, -1), sc = b.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
                int st = b.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
                JSONObject bat = new JSONObject();
                bat.put("percent", Math.round(100f * lvl / sc));
                bat.put("plugged", st == BatteryManager.BATTERY_STATUS_CHARGING || st == BatteryManager.BATTERY_STATUS_FULL);
                int t = b.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, Integer.MIN_VALUE);
                if (t != Integer.MIN_VALUE) bat.put("temp_c", t / 10.0);
                o.put("battery", bat);
            }
            ConnectivityManager cm = ctx.getSystemService(ConnectivityManager.class);
            if (cm != null && cm.getActiveNetwork() != null) {
                NetworkCapabilities nc = cm.getNetworkCapabilities(cm.getActiveNetwork());
                if (nc != null) o.put("net", nc.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) ? "WLAN"
                        : nc.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) ? "Mobilfunk"
                        : nc.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) ? "LAN" : "andere");
            }
            o.put("uptime_s", SystemClock.elapsedRealtime() / 1000);
            o.put("app_version", BuildConfigLite.version(ctx));
            o.put("app_api", 20);          // Geräte-Fenster: welche Befehle die App kann
            o.put("root", hasRoot());      // Neustart des ganzen Geräts geht nur mit Root (z. B. umgeflashter Echo Spot)
        } catch (Exception ignored) { }
        return o.toString();
    }

    private static final String[] SU = {"/system/bin/su", "/system/xbin/su", "/sbin/su", "/su/bin/su", "/system_ext/bin/su",
            "/debug_ramdisk/su", "/data/adb/ksu/bin/su", "/data/adb/ap/bin/su"};

    static boolean hasRoot() {
        for (String p : SU) { if (new java.io.File(p).exists()) return true; }
        return false;
    }

    /** Ganzes Gerät neu starten. Apps dürfen das nur mit Root (su); sonst ehrliche Meldung. */
    static String reboot() {
        JSONObject o = new JSONObject();
        try {
            if (!hasRoot()) { o.put("fehler", "Neustart geht hier nur mit Root. Ohne Root bitte am Gerät neu starten."); return o.toString(); }
            Process p = Runtime.getRuntime().exec(new String[]{"su", "-c", "reboot"});
            if (p.waitFor(4, java.util.concurrent.TimeUnit.SECONDS) && p.exitValue() != 0) {
                o.put("fehler", "Root hat den Neustart abgelehnt (Root-Freigabe für Jarvis erteilen).");
            } else {
                o.put("meldung", "Das Gerät startet neu.");
            }
        } catch (Exception e) {
            try { o.put("fehler", "Neustart ging nicht: " + e.getMessage()); } catch (Exception ignored) { }
        }
        return o.toString();
    }
}
