package de.devsven.jarvis.helfer;

import android.app.ActivityManager;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.net.wifi.WifiManager;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Environment;
import android.os.PowerManager;
import android.os.Process;
import android.os.StatFs;
import android.os.SystemClock;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.Locale;

/**
 * Messwerte und Schutz: Das Handy rechnet nur am Strom, mit kühlem Akku und mit genug freiem Speicher.
 * Ein alter Akku nimmt durch Hitze am schnellsten Schaden, darum liegt die Grenze weit unter der von Android (etwa 45 bis 60 °C).
 */
final class Handy implements Kern.Geraet {
    static final float AKKU_AUS = 40f, AKKU_AN = 36f;
    static final int AKKU_MIN = 20;
    private final Context c;
    private final ActivityManager am;
    private final PowerManager pm;
    private final PowerManager.WakeLock wach;
    private final WifiManager.WifiLock wlan;
    private boolean heiss;
    private long cpuT, cpuMs;
    private float cpu;
    /** Das Sprachmodell rechnet in einem eigenen Programm: dessen Rechenzeit gehört zur Anzeige dazu. */
    volatile Ki ki;
    volatile float akku;
    volatile int voll;
    volatile boolean strom;

    @SuppressWarnings("deprecation")
    Handy(Context c) {
        this.c = c.getApplicationContext();
        am = (ActivityManager) this.c.getSystemService(Context.ACTIVITY_SERVICE);
        pm = (PowerManager) this.c.getSystemService(Context.POWER_SERVICE);
        wach = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "jarvis:helfer");
        wach.setReferenceCounted(false);
        wlan = ((WifiManager) this.c.getSystemService(Context.WIFI_SERVICE)).createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "jarvis:helfer");
        wlan.setReferenceCounted(false);
    }

    @Override
    public synchronized String grund() {
        Intent b = c.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        if (b != null) {
            akku = b.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) / 10f;
            int s = b.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
            voll = s > 0 ? 100 * b.getIntExtra(BatteryManager.EXTRA_LEVEL, 0) / s : 0;
            strom = b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0;
        }
        wachHalten(strom);   // am Strom erreichbar bleiben, auf Akku darf das Handy schlafen
        if (akku >= AKKU_AUS) heiss = true;
        else if (akku <= AKKU_AN) heiss = false;
        if (heiss) return String.format(Locale.GERMANY, "Abkühlpause: Akku ist %.0f °C warm (weiter ab %.0f °C)", akku, AKKU_AN);
        if (Build.VERSION.SDK_INT >= 29 && pm.getCurrentThermalStatus() >= PowerManager.THERMAL_STATUS_SEVERE) return "Abkühlpause: Android meldet, dass das Handy zu warm ist";
        if (!strom) return "Nicht am Strom";
        if (voll < AKKU_MIN) return "Lädt erst auf (" + voll + " %, rechnet ab " + AKKU_MIN + " %)";
        ActivityManager.MemoryInfo m = speicher();
        if (m.lowMemory) return "Arbeitsspeicher ist knapp";
        return "";
    }

    void loslassen() {
        wachHalten(false);
    }

    private void wachHalten(boolean an) {
        if (an && !wach.isHeld()) {
            wach.acquire();
            wlan.acquire();
        } else if (!an && wach.isHeld()) {
            wach.release();
            wlan.release();
        }
    }

    private ActivityManager.MemoryInfo speicher() {
        ActivityManager.MemoryInfo m = new ActivityManager.MemoryInfo();
        am.getMemoryInfo(m);
        return m;
    }

    @Override
    public int kerne() {
        return Math.max(1, Runtime.getRuntime().availableProcessors());
    }

    /** Kerne, die schneller takten als die langsamsten (big.LITTLE). Sind alle gleich oder nichts lesbar: alle. */
    @Override
    public int schnelleKerne() {
        int n = kerne(), schnell = 0;
        long[] f = new long[n];
        long min = Long.MAX_VALUE;
        for (int i = 0; i < n; i++) {
            try (java.io.BufferedReader r = new java.io.BufferedReader(new java.io.FileReader("/sys/devices/system/cpu/cpu" + i + "/cpufreq/cpuinfo_max_freq"))) {
                f[i] = Long.parseLong(r.readLine().trim());
                min = Math.min(min, f[i]);
            } catch (Exception e) {
                return n;
            }
        }
        for (long x : f) if (x > min) schnell++;
        return schnell == 0 ? n : schnell;
    }

    @Override
    public long freiMb() {
        ActivityManager.MemoryInfo m = speicher();
        return Math.max(0, m.availMem - m.threshold) >> 20;
    }

    /** Android zeigt Apps die CPU-Last des ganzen Handys nicht mehr, hier läuft aber praktisch nur der Helfer. */
    private synchronized float cpu() {
        Ki k = ki;
        long t = SystemClock.elapsedRealtime(), ms = Process.getElapsedCpuTime() + (k == null ? 0 : k.cpuMs());
        if (t - cpuT >= 1000) {
            if (cpuT > 0) cpu = Math.min(100f, 100f * (ms - cpuMs) / (t - cpuT) / kerne());
            cpuT = t;
            cpuMs = ms;
        }
        return Math.round(cpu * 10) / 10f;
    }

    private static double gb(long b) {
        return Math.round(b / 107374182.4) / 10.0;
    }

    @Override
    public JSONObject werte() throws Exception {
        ActivityManager.MemoryInfo m = speicher();
        StatFs d = new StatFs(Environment.getDataDirectory().getPath());
        float last = cpu();
        return new JSONObject().put("os", "Android " + Build.VERSION.RELEASE).put("geraet", Build.MANUFACTURER + " " + Build.MODEL)
                .put("cpu", last).put("cpu_jarvis", last).put("ram_gb", gb(m.totalMem)).put("ram_belegt_gb", gb(m.totalMem - m.availMem))
                .put("disk_gb", d.getTotalBytes() >> 30).put("disk_belegt_gb", (d.getTotalBytes() - d.getAvailableBytes()) >> 30)
                .put("akku", voll).put("strom", strom).put("app", version(c))
                .put("schutz", new JSONObject().put("akku", new JSONObject().put("grad", Math.round(akku)).put("grenze", (int) AKKU_AUS)))
                .put("geheilt", new JSONArray());
    }

    static String version(Context c) {
        try {
            return c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "";
        }
    }

    @Override
    public void update(String version, String url, boolean jetzt) {
        Update.pruefen(c, version, url, jetzt);
    }
}
