package de.devsven.jarvis;

import android.app.ActivityManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * Sven (20.12.): „Jarvis hört mich am Echo nicht und stürzt immer wieder ab (ist auch relativ warm).“
 * Merkt jeden Absturz (Java-Fehler, gestorbene WebView) mit Grund und Zeit und liefert einen Bericht mit den
 * Android-Gründen (ApplicationExitInfo), Speicher und Temperatur. Der PC liest ihn per adb (logcat-Zeilen „JarvisAbsturz“
 * und dumpsys), das HUD über die Brücke (api 24). Nichts verlässt das Gerät außer zum eigenen Jarvis-Server.
 */
final class Absturz {
    private Absturz() { }

    private static final String PREFS = "jarvis_absturz";
    private static volatile boolean installiert;

    private static SharedPreferences prefs(Context c) { return c.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE); }

    /** Java-Abstürze mitschreiben (danach macht Android wie gewohnt weiter: App beendet, Neustart durch Lock-Task/Home). */
    static void installieren(Context c) {
        if (installiert) return;
        installiert = true;
        final Context app = c.getApplicationContext();
        final Thread.UncaughtExceptionHandler vorher = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((t, e) -> {
            try {
                StringWriter sw = new StringWriter();
                e.printStackTrace(new PrintWriter(sw));
                String st = sw.toString();
                Log.e("JarvisAbsturz", "Java: " + st);
                merkenSofort(app, "java", e.getClass().getSimpleName() + ": " + e.getMessage() + " @" + t.getName(),
                        st.length() > 3000 ? st.substring(0, 3000) : st);
            } catch (Throwable ignored) { }
            if (vorher != null) vorher.uncaughtException(t, e);
        });
    }

    static void merken(Context c, String art, String grund) { Log.w("JarvisAbsturz", art + ": " + grund); merkenSofort(c, art, grund, ""); }

    /**
     * Ganzes Gerät neu gestartet? Startzeit des Geräts (jetzt minus Laufzeit) mit der zuletzt gesehenen vergleichen.
     * Weicht sie um mehr als 2 Min ab, war ein Geräte-Neustart (Strom, Kernel, Android). Steht dann im Absturz-Bericht.
     */
    static void geraetStart(Context c) {
        try {
            long start = System.currentTimeMillis() - android.os.SystemClock.elapsedRealtime();
            SharedPreferences p = prefs(c);
            long alt = p.getLong("geraet_start", 0);
            if (alt != 0 && Math.abs(start - alt) > 120000) {
                long lauf = android.os.SystemClock.elapsedRealtime() / 60000;
                merken(c, "geraet", "Gerät neu gestartet (läuft seit " + lauf + " Min)");
            }
            if (alt == 0 || Math.abs(start - alt) > 120000) p.edit().putLong("geraet_start", start).apply();
        } catch (Exception ignored) { }
    }

    private static synchronized void merkenSofort(Context c, String art, String grund, String stapel) {
        try {
            SharedPreferences p = prefs(c);
            JSONArray alt = new JSONArray(p.getString("liste", "[]")), neu = new JSONArray();
            JSONObject o = new JSONObject().put("t", System.currentTimeMillis()).put("art", art).put("grund", grund);
            if (stapel != null && !stapel.isEmpty()) o.put("stapel", stapel);
            neu.put(o);
            for (int i = 0; i < alt.length() && neu.length() < 30; i++) neu.put(alt.get(i));
            p.edit().putString("liste", neu.toString()).commit();  // commit: der Prozess stirbt gleich
        } catch (Exception ignored) { }
    }

    /** Höchste Temperatur der Wärmefühler in °C (oder -1). */
    static float temperatur() {
        float max = -1;
        File[] z = new File("/sys/class/thermal").listFiles();
        if (z == null) return max;
        for (File f : z) {
            if (!f.getName().startsWith("thermal_zone")) continue;
            try {
                String s = new String(java.nio.file.Files.readAllBytes(new File(f, "temp").toPath()), StandardCharsets.UTF_8).trim();
                float v = Float.parseFloat(s);
                if (v > 1000) v /= 1000f;
                if (v > 0 && v < 150) max = Math.max(max, v);
            } catch (Exception ignored) { }
        }
        return max;
    }

    static JSONObject bericht(Context c) {
        JSONObject o = new JSONObject();
        SimpleDateFormat df = new SimpleDateFormat("dd.MM. HH:mm:ss", Locale.GERMANY);
        try {
            JSONArray eigene = new JSONArray(prefs(c).getString("liste", "[]")), aus = new JSONArray();
            long seit = System.currentTimeMillis() - 7L * 86400000L;
            for (int i = 0; i < eigene.length(); i++) {
                JSONObject e = eigene.getJSONObject(i);
                if (e.optLong("t") < seit) continue;
                aus.put(new JSONObject().put("zeit", df.format(new Date(e.optLong("t")))).put("art", e.optString("art"))
                        .put("grund", e.optString("grund")).put("stapel", e.optString("stapel")));
            }
            o.put("eigene", aus);
            JSONArray ex = new JSONArray();
            if (Build.VERSION.SDK_INT >= 30) {
                ActivityManager am = c.getSystemService(ActivityManager.class);
                List<android.app.ApplicationExitInfo> l = am == null ? null : am.getHistoricalProcessExitReasons(null, 0, 20);
                if (l != null) for (android.app.ApplicationExitInfo e : l) {
                    if (e.getTimestamp() < seit) continue;
                    ex.put(new JSONObject().put("zeit", df.format(new Date(e.getTimestamp()))).put("grund", grund(e.getReason()))
                            .put("text", e.getDescription() == null ? "" : e.getDescription()).put("pss_mb", e.getPss() / 1024)
                            .put("prozess", e.getProcessName()));
                }
            }
            o.put("android", ex);
            ActivityManager am = (ActivityManager) c.getSystemService(Context.ACTIVITY_SERVICE);
            if (am != null) {
                ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
                am.getMemoryInfo(mi);
                o.put("frei_mb", mi.availMem / 1048576).put("gesamt_mb", mi.totalMem / 1048576).put("knapp", mi.lowMemory);
            }
            o.put("temp", temperatur());
            o.put("mikro", c.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED);
        } catch (Exception e) {
            try { o.put("fehler", String.valueOf(e)); } catch (Exception ignored) { }
        }
        return o;
    }

    static String grund(int r) {
        switch (r) {
            case android.app.ApplicationExitInfo.REASON_CRASH: return "Absturz (Java)";
            case android.app.ApplicationExitInfo.REASON_CRASH_NATIVE: return "Absturz (nativ)";
            case android.app.ApplicationExitInfo.REASON_ANR: return "hing (ANR)";
            case android.app.ApplicationExitInfo.REASON_LOW_MEMORY: return "Speichermangel";
            case android.app.ApplicationExitInfo.REASON_EXCESSIVE_RESOURCE_USAGE: return "zu viel Last";
            case android.app.ApplicationExitInfo.REASON_SIGNALED: return "von Android beendet (Signal)";
            case android.app.ApplicationExitInfo.REASON_USER_REQUESTED: return "beendet (Befehl/Update)";
            case android.app.ApplicationExitInfo.REASON_PERMISSION_CHANGE: return "Berechtigung geändert";
            case android.app.ApplicationExitInfo.REASON_DEPENDENCY_DIED: return "WebView/Abhängigkeit gestorben";
            case android.app.ApplicationExitInfo.REASON_INITIALIZATION_FAILURE: return "Start fehlgeschlagen";
            case android.app.ApplicationExitInfo.REASON_EXIT_SELF: return "selbst beendet";
            case android.app.ApplicationExitInfo.REASON_OTHER: return "anderer Grund";
            default: return "Grund " + r;
        }
    }
}
