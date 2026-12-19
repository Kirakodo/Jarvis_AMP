package de.devsven.jarvis;

import android.Manifest;
import android.app.ActivityManager;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.hardware.Sensor;
import android.hardware.SensorManager;
import android.hardware.display.DisplayManager;
import android.net.wifi.WifiInfo;
import android.net.wifi.WifiManager;
import android.view.Display;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.StatFs;
import android.os.SystemClock;
import android.provider.Settings;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * Gerätediagnose am Handy (api 12): gleiches Format wie server/hud/assets/jarvis_diag.py, damit das Diagnose-Fenster es zeigt.
 * Android lässt Apps nicht an SMART, Treiber oder den Bootloader: geprüft wird, was eine App sehen darf (Akku, Temperatur,
 * Speicher, Sicherheitsupdate, Jarvis-Berechtigungen, Entwickler-Optionen). "Beheben" öffnet meist die passende
 * Android-Einstellung, nur den Jarvis-Cache leert Jarvis selbst (nach Rückfrage, Cache geht nicht in einen Papierkorb).
 */
final class Diagnose {
    private Diagnose() {}

    private static volatile JSONObject last;
    /** Letzter Plan ("Sichere Punkte beheben"), bis er geschlossen wird; Android kennt keine Pläne mit Neustart. */
    private static volatile JSONObject plan;
    /** Während eines Plans sammelt open() die Einstellungs-Seiten, statt sie sofort zu öffnen (sonst verdeckt eine die andere). */
    private static List<Intent> collect;

    static String handle(Context ctx, String argsJson) {
        try {
            JSONObject a = new JSONObject(argsJson == null || argsJson.isEmpty() ? "{}" : argsJson);
            String akt = a.optString("aktion", "letzte");
            switch (akt) {
                case "letzte":
                    return withPlan(last != null ? last : scan(ctx)).toString();
                case "scan":
                    return withPlan(scan(ctx)).toString();
                case "beheben":
                    return fix(ctx, a.optString("punkt"), a.optString("fix"), a.optBoolean("endgueltig")).toString();
                case "sicherungen":
                    return new JSONObject().put("sicherungen", new JSONArray()).toString();
                case "admin":
                    return new JSONObject().put("admin", false).put("helfer", false).toString();
                case "plan":
                    return runPlan(ctx, a.optJSONArray("schritte")).toString();
                case "weiter":
                    return new JSONObject().put("plan", plan == null ? JSONObject.NULL : plan)
                            .put("meldung", plan == null ? "Kein Reparatur-Plan offen." : "Der Plan ist schon erledigt.").toString();
                case "job":
                    return new JSONObject().put("fehler", "Unbekannter Auftrag").toString();
                case "plan_stop":
                    plan = null;
                    return new JSONObject().put("ok", true).put("plan", JSONObject.NULL).toString();
                default:
                    return new JSONObject().put("fehler", "Diese Aktion gibt es am Handy nicht: " + akt).toString();
            }
        } catch (Exception e) {
            return "{\"fehler\":\"" + String.valueOf(e.getMessage()).replace("\"", "'") + "\"}";
        }
    }

    private static JSONObject fx(String id, String name, String gefahr, String was, String risiko, String sicherung) throws Exception {
        return new JSONObject().put("id", id).put("name", name).put("gefahr", gefahr).put("was", was).put("risiko", risiko).put("sicherung", sicherung);
    }

    private static JSONObject pt(String id, String bereich, String titel, String status, String wert, String text, JSONArray fixes) throws Exception {
        return new JSONObject().put("id", id).put("bereich", bereich).put("titel", titel).put("status", status).put("wert", wert)
                .put("text", text).put("details", new JSONArray()).put("fixes", fixes == null ? new JSONArray() : fixes).put("rat", "");
    }

    private static String gb(double b) {
        return b >= 1024L * 1024 * 1024 ? String.format(Locale.GERMANY, "%.1f GB", b / (1024.0 * 1024 * 1024)) : String.format(Locale.GERMANY, "%.0f MB", b / (1024.0 * 1024));
    }

    private static long dirSize(File f) {
        if (f == null || !f.exists()) return 0;
        if (f.isFile()) return f.length();
        long s = 0;
        File[] l = f.listFiles();
        if (l != null) for (File c : l) s += dirSize(c);
        return s;
    }

    private static JSONArray arr(JSONObject... o) {
        JSONArray a = new JSONArray();
        for (JSONObject x : o) a.put(x);
        return a;
    }

    static JSONObject scan(Context ctx) throws Exception {
        long t0 = SystemClock.elapsedRealtime();
        JSONArray p = new JSONArray();
        // Akku
        Intent bat = ctx.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        if (bat != null) {
            int health = bat.getIntExtra(BatteryManager.EXTRA_HEALTH, 0);
            int lvl = bat.getIntExtra(BatteryManager.EXTRA_LEVEL, -1), sc = bat.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
            double temp = bat.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) / 10.0;
            int cyc = bat.getIntExtra("android.os.extra.CYCLE_COUNT", -1);
            String h = health == BatteryManager.BATTERY_HEALTH_GOOD ? "gut" : health == BatteryManager.BATTERY_HEALTH_OVERHEAT ? "überhitzt"
                    : health == BatteryManager.BATTERY_HEALTH_DEAD ? "verbraucht" : health == BatteryManager.BATTERY_HEALTH_OVER_VOLTAGE ? "Überspannung" : "unbekannt";
            String st = health == BatteryManager.BATTERY_HEALTH_DEAD || health == BatteryManager.BATTERY_HEALTH_OVER_VOLTAGE ? "fehler"
                    : health == BatteryManager.BATTERY_HEALTH_OVERHEAT || temp >= 45 ? "warn" : "ok";
            p.put(pt("bat", "hardware", "Akku", st, (lvl >= 0 ? Math.round(100f * lvl / sc) + " % geladen · " : "") + "Zustand " + h + " · " + temp + " °C"
                    + (cyc > 0 ? " · " + cyc + " Ladezyklen" : ""), temp >= 45 ? "Der Akku ist sehr warm. Hülle abnehmen, nicht in der Sonne laden." : "", null));
        }
        // Temperatur / Drosselung
        PowerManager pm = ctx.getSystemService(PowerManager.class);
        if (Build.VERSION.SDK_INT >= 29 && pm != null) {
            int th = pm.getCurrentThermalStatus();
            String[] n = {"normal", "leicht warm", "warm (gedrosselt)", "heiß (stark gedrosselt)", "kritisch", "Notfall", "Abschaltung droht"};
            p.put(pt("temp", "hardware", "Temperatur", th >= 3 ? "fehler" : th >= 2 ? "warn" : "ok", "Wärmestatus: " + n[Math.min(th, n.length - 1)],
                    th >= 2 ? "Das Handy bremst sich wegen Wärme. Apps schließen, nicht beim Laden spielen." : "", null));
        }
        // RAM
        ActivityManager am = ctx.getSystemService(ActivityManager.class);
        if (am != null) {
            ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
            am.getMemoryInfo(mi);
            long used = Math.round(100.0 * (mi.totalMem - mi.availMem) / mi.totalMem);
            p.put(pt("ram", "hardware", "Arbeitsspeicher " + gb(mi.totalMem), mi.lowMemory ? "warn" : "ok", used + " % belegt · " + gb(mi.availMem) + " frei"
                    + (mi.lowMemory ? " · Speicher knapp" : ""), "", null));
        }
        // Speicher
        StatFs fs = new StatFs(Environment.getDataDirectory().getPath());
        long tot = fs.getTotalBytes(), free = fs.getAvailableBytes();
        double pc = 100.0 * free / Math.max(1, tot);
        p.put(pt("space", "software", "Speicherplatz", pc < 5 ? "fehler" : pc < 10 ? "warn" : "ok", gb(free) + " frei von " + gb(tot) + " (" + Math.round(pc) + " %)",
                pc < 10 ? "Wenig Platz macht das Handy langsam, Updates scheitern." : "",
                arr(fx("storage", "Speicher-Einstellungen öffnen", "gering", "Öffnet die Android-Speicherverwaltung (dort: „Speicher freigeben“).", "Keins: Android fragt dort selbst nach, bevor etwas gelöscht wird.", ""))));
        // Jarvis-Cache
        long cache = dirSize(ctx.getCacheDir()) + dirSize(ctx.getExternalCacheDir());
        p.put(pt("junk", "software", "Datenmüll (Jarvis-App)", cache > 200L * 1024 * 1024 ? "warn" : cache > 30L * 1024 * 1024 ? "info" : "ok", gb(cache) + " Zwischenspeicher",
                "Andere Apps darf Jarvis unter Android nicht aufräumen. Dafür die Speicher-Einstellungen nutzen.",
                cache > 1024 * 1024 ? arr(fx("cache", "Jarvis-Cache leeren (" + gb(cache) + ")", "gering", "Löscht den Zwischenspeicher der Jarvis-App (alte Bilder, Downloads, Vorschauen).",
                        "Bilder und Vorschauen werden bei Bedarf neu geladen. Der Cache geht nicht in einen Papierkorb, daher fragt Jarvis vorher.", "Keine (nur Zwischenspeicher).")
                        .put("endgueltig", true)) : null));
        // Sicherheitsupdate
        String patch = Build.VERSION.SECURITY_PATCH;
        long days = -1;
        try {
            Date d = new SimpleDateFormat("yyyy-MM-dd", Locale.US).parse(patch);
            if (d != null) days = (System.currentTimeMillis() - d.getTime()) / 86400000L;
        } catch (Exception ignored) { }
        boolean geraet = ctx.getSharedPreferences("jarvis_geraet", Context.MODE_PRIVATE).getBoolean("an", false);
        if (geraet) {  // Echo/R1 mit Jarvis: Android-Updates gibt es dort nicht, Jarvis spielt das neueste Image über den PC auf
            p.put(pt("upd", "software", "Android-Sicherheitsupdate", days > 90 ? "warn" : "ok", "Android " + Build.VERSION.RELEASE + " · Patch " + patch
                            + (days >= 0 ? " (vor " + days + " Tagen)" : ""),
                    "Auf diesem Jarvis-Gerät gibt es keine Android-Updates. Jarvis prüft das neueste Image für dieses Gerät und spielt es über den PC auf (Daten bleiben).",
                    arr(fx("img", "Update suchen und einspielen (über den PC)", "mittel", "Jarvis sucht das neueste Image für dieses Gerät und spielt es per USB über TWRP auf. Daten und Einstellungen bleiben.",
                            "Das Gerät startet ein paar Mal neu. Kabel und Strom bis zum Ende stecken lassen.", "Gibt es kein neueres Image, ändert sich nichts."))));
        } else
        p.put(pt("upd", "software", "Android-Sicherheitsupdate", days > 180 ? "fehler" : days > 90 ? "warn" : "ok", "Android " + Build.VERSION.RELEASE + " · Patch " + patch
                        + (days >= 0 ? " (vor " + days + " Tagen)" : ""), days > 90 ? "Das Sicherheitsupdate ist alt. Nach Updates suchen." : "",
                arr(fx("sys", "Nach System-Updates suchen", "gering", "Öffnet die Android-Systemupdates.", "Ein Update startet das Handy neu (erst nach deiner Bestätigung dort).", ""))));
        // Firmware
        p.put(pt("bios", "firmware", "Firmware: " + Build.MANUFACTURER + " " + Build.MODEL, "info", "Bootloader " + Build.BOOTLOADER + " · Modem " + String.valueOf(Build.getRadioVersion()),
                "Bootloader und Modem-Firmware kommen nur über die System-Updates des Herstellers. Eine App kann sie nicht selbst aktualisieren.",
                arr(fx("sys", "Nach System-Updates suchen", "gering", "Öffnet die Android-Systemupdates.", "Keins.", ""))));
        // Jarvis-Berechtigungen
        JSONArray f = new JSONArray();
        StringBuilder miss = new StringBuilder();
        if (Build.VERSION.SDK_INT >= 33 && ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) miss.append("Benachrichtigungen, ");
        if (ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) miss.append("Mikrofon, ");
        if (!Settings.canDrawOverlays(ctx)) { miss.append("Über anderen Apps (Kreis), "); f.put(fx("overlay", "„Über anderen Apps“ erlauben", "gering", "Öffnet die Einstellung, damit der Jarvis-Kreis schweben darf.", "Keins.", "")); }
        if (pm != null && !pm.isIgnoringBatteryOptimizations(ctx.getPackageName())) { miss.append("Akku-Optimierung aus, "); f.put(fx("battery", "Akku-Optimierung für Jarvis ausschalten", "gering", "Öffnet die Akku-Einstellung für Jarvis, damit Android Jarvis im Hintergrund nicht beendet.", "Jarvis verbraucht im Hintergrund etwas mehr Akku.", "")); }
        if (miss.length() > 0) f.put(fx("app", "App-Berechtigungen öffnen", "gering", "Öffnet die Android-Einstellungen der Jarvis-App.", "Keins.", ""));
        p.put(pt("perm", "system", "Jarvis-Berechtigungen", miss.length() > 0 ? "warn" : "ok", miss.length() > 0 ? "Fehlt: " + miss.substring(0, miss.length() - 2) : "Alles erlaubt", "", f));
        // Entwickler-Optionen / USB-Debugging
        boolean dev = Settings.Global.getInt(ctx.getContentResolver(), Settings.Global.DEVELOPMENT_SETTINGS_ENABLED, 0) == 1;
        boolean adb = Settings.Global.getInt(ctx.getContentResolver(), Settings.Global.ADB_ENABLED, 0) == 1;
        p.put(pt("sec", "system", "Sicherheit", adb ? "warn" : dev ? "info" : "ok", (dev ? "Entwickler-Optionen an" : "Entwickler-Optionen aus") + (adb ? " · USB-Debugging an" : ""),
                adb ? "USB-Debugging erlaubt an fremden PCs/Ladesäulen Zugriff, wenn du es bestätigst. Nur einschalten, wenn du es brauchst." : "",
                dev ? arr(fx("dev", "Entwickler-Optionen öffnen", "gering", "Öffnet die Entwickler-Optionen (dort USB-Debugging ausschalten).", "Keins.", "")) : null));
        // Bildschirm (Sven 19.12.: Flackern am Echo Spot). Häufige Ursachen: automatische Helligkeit springt (Lichtsensor),
        // sehr niedrige Helligkeit (PWM-Dimmung flackert sichtbar), wechselnde Bildwiederholrate, Hardware-Overlays im Grafiktreiber.
        try { p.put(display(ctx)); } catch (Exception ignored) { }
        try { JSONObject x = exits(ctx); if (x != null) p.put(x); } catch (Exception ignored) { }
        try { JSONObject x = wlan(ctx); if (x != null) p.put(x); } catch (Exception ignored) { }
        try { p.put(cpu()); } catch (Exception ignored) { }
        long up = SystemClock.elapsedRealtime() / 86400000L;
        p.put(pt("up", "system", "Laufzeit", up > 14 ? "info" : "ok", up + " Tage ohne Neustart", up > 14 ? "Ein Neustart ab und zu hält Android flott (am Handy: Ein/Aus-Taste lange drücken)." : "", null));
        int fe = 0, wa = 0, in = 0;
        for (int i = 0; i < p.length(); i++) { String s = p.getJSONObject(i).getString("status"); if ("fehler".equals(s)) fe++; else if ("warn".equals(s)) wa++; else if ("info".equals(s)) in++; }
        JSONObject out = new JSONObject().put("titel", Build.MANUFACTURER + " " + Build.MODEL).put("os", "Android " + Build.VERSION.RELEASE + " · " + (Build.VERSION.SDK_INT >= 31 ? Build.SOC_MODEL : Build.HARDWARE))
                .put("admin", false).put("plattform", "android").put("punkte", p).put("zeit", System.currentTimeMillis() / 1000.0)
                .put("dauer", (SystemClock.elapsedRealtime() - t0) / 1000).put("punktzahl", Math.max(5, 100 - fe * 8 - wa * 3 - in))
                .put("zaehler", new JSONObject().put("fehler", fe).put("warn", wa).put("info", in));
        last = out;
        return out;
    }

    static JSONObject display(Context ctx) throws Exception {
        DisplayManager dmg = ctx.getSystemService(DisplayManager.class);
        Display d = dmg == null ? null : dmg.getDisplay(Display.DEFAULT_DISPLAY);
        int mode = Settings.System.getInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS_MODE, 0);
        int br = Settings.System.getInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, 128);
        int brPc = Math.round(100f * br / 255f);
        boolean auto = mode == Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC;
        JSONArray det = new JSONArray();
        java.util.TreeSet<Float> rates = new java.util.TreeSet<>();
        float rate = 0;
        if (d != null) {
            rate = d.getRefreshRate();
            for (Display.Mode m : d.getSupportedModes()) rates.add(Math.round(m.getRefreshRate() * 10) / 10f);
            android.util.DisplayMetrics m = new android.util.DisplayMetrics();
            d.getRealMetrics(m);
            det.put("Auflösung: " + m.widthPixels + "×" + m.heightPixels + " · " + m.densityDpi + " dpi · " + String.format(Locale.GERMANY, "%.0f Hz", rate));
            if (Build.VERSION.SDK_INT >= 26 && d.isHdr()) det.put("HDR-Bildschirm");
        }
        if (rates.size() > 1) det.put("Mögliche Bildwiederholraten: " + rates);
        SensorManager sm = ctx.getSystemService(SensorManager.class);
        boolean light = sm != null && sm.getDefaultSensor(Sensor.TYPE_LIGHT) != null;
        det.put("Helligkeit: " + brPc + " %" + (auto ? " (automatisch" + (light ? ", Lichtsensor vorhanden)" : ", aber kein Lichtsensor!)") : " (fest)"));
        float anim = Settings.Global.getFloat(ctx.getContentResolver(), Settings.Global.ANIMATOR_DURATION_SCALE, 1f);
        det.put("Animationen: " + anim + "×");
        boolean canWrite = Settings.System.canWrite(ctx);
        if (!canWrite) det.put("Jarvis darf Systemeinstellungen noch nicht ändern (dann öffnet „Beheben“ die Freigabe).");
        StringBuilder why = new StringBuilder();
        if (auto) why.append("Automatische Helligkeit ist an: der Lichtsensor lässt die Helligkeit springen, das wirkt wie Flackern. ");
        if (brPc < 25) why.append("Die Helligkeit ist sehr niedrig (" + brPc + " %). Viele Displays dimmen dann mit schnellem An/Aus (PWM), das flackert sichtbar. ");
        if (rates.size() > 1) why.append("Das Display kann zwischen " + rates.size() + " Bildwiederholraten wechseln. Ein Wechsel kann kurz flackern. ");
        String text = why.length() > 0 ? why.toString().trim() : "Keine typische Flacker-Ursache in den Einstellungen gefunden. Flackert es trotzdem: Hardware-Overlays abschalten (geht über USB am PC) oder Netzteil prüfen.";
        JSONArray f = new JSONArray();
        if (auto) f.put(fx("autobright", "Automatische Helligkeit ausschalten", "gering", "Stellt die Helligkeit auf fest, damit der Lichtsensor sie nicht mehr springen lässt.",
                "Das Display passt sich nicht mehr an das Raumlicht an.", "Rückgängig in den Anzeige-Einstellungen."));
        if (brPc < 25) f.put(fx("bright", "Helligkeit auf 50 % stellen", "gering", "Setzt die Helligkeit auf 50 %. Darüber dimmen die meisten Displays ohne Flackern.",
                "Etwas mehr Stromverbrauch.", "Rückgängig mit dem Helligkeitsregler."));
        if (anim != 1f) f.put(fx("anim", "Animationen auf normal stellen", "gering", "Setzt die Animationsgeschwindigkeit auf 1× (öffnet die Entwickler-Optionen).", "Keins.", ""));
        f.put(fx("displayset", "Anzeige-Einstellungen öffnen", "gering", "Öffnet die Anzeige-Einstellungen am Gerät.", "Keins.", ""));
        JSONObject o = pt("display", "hardware", "Bildschirm", why.length() > 0 ? "warn" : "ok",
                brPc + " % Helligkeit" + (auto ? " (automatisch)" : "") + (rate > 0 ? String.format(Locale.GERMANY, " · %.0f Hz", rate) : ""), text, f);
        o.put("details", det);
        return o;
    }

    static JSONObject exits(Context ctx) throws Exception {
        if (Build.VERSION.SDK_INT < 30) return null;
        ActivityManager am = ctx.getSystemService(ActivityManager.class);
        if (am == null) return null;
        List<android.app.ApplicationExitInfo> l = am.getHistoricalProcessExitReasons(null, 0, 30);
        int crash = 0, anr = 0, mem = 0;
        JSONArray det = new JSONArray();
        long since = System.currentTimeMillis() - 7L * 86400000L;
        SimpleDateFormat df = new SimpleDateFormat("dd.MM. HH:mm", Locale.GERMANY);
        for (android.app.ApplicationExitInfo e : l) {
            if (e.getTimestamp() < since) continue;
            int r = e.getReason();
            String n = r == android.app.ApplicationExitInfo.REASON_CRASH || r == android.app.ApplicationExitInfo.REASON_CRASH_NATIVE ? "Absturz"
                    : r == android.app.ApplicationExitInfo.REASON_ANR ? "hing (ANR)" : r == android.app.ApplicationExitInfo.REASON_LOW_MEMORY ? "wegen Speichermangel beendet" : null;
            if (n == null) continue;
            if (n.startsWith("Abs")) crash++; else if (n.startsWith("hing")) anr++; else mem++;
            if (det.length() < 8) det.put(df.format(new Date(e.getTimestamp())) + ": Jarvis " + n + (e.getDescription() != null ? " – " + e.getDescription() : ""));
        }
        int n = crash + anr + mem;
        JSONObject o = pt("exits", "system", "Abstürze der Jarvis-App (7 Tage)", crash + anr > 2 ? "warn" : n > 0 ? "info" : "ok",
                n == 0 ? "Keine" : crash + "× Absturz · " + anr + "× hing · " + mem + "× Speichermangel",
                mem > 0 ? "Android beendet Jarvis wegen Speichermangel: andere Apps schließen oder Akku-Optimierung für Jarvis ausschalten." : "", null);
        o.put("details", det);
        return o;
    }

    static JSONObject wlan(Context ctx) throws Exception {
        WifiManager wm = (WifiManager) ctx.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
        if (wm == null || !wm.isWifiEnabled()) return null;
        @SuppressWarnings("deprecation") WifiInfo wi = wm.getConnectionInfo();
        if (wi == null || wi.getNetworkId() == -1) return null;
        int rssi = wi.getRssi();
        int ghz = wi.getFrequency();
        return pt("wlan", "system", "WLAN", rssi < -80 ? "fehler" : rssi < -70 ? "warn" : "ok",
                "Signal " + rssi + " dBm (" + (rssi >= -60 ? "gut" : rssi >= -70 ? "mittel" : "schwach") + ") · " + wi.getLinkSpeed() + " Mbit/s · " + (ghz > 4900 ? "5 GHz" : "2,4 GHz"),
                rssi < -70 ? "Schwaches WLAN macht Sprache und Fernsteuerung langsam. Gerät näher an den Router oder 2,4 GHz nutzen." : "",
                arr(fx("wifiset", "WLAN-Einstellungen öffnen", "gering", "Öffnet die WLAN-Einstellungen am Gerät.", "Keins.", "")));
    }

    static JSONObject cpu() throws Exception {
        int n = Runtime.getRuntime().availableProcessors();
        String max = "";
        try (java.io.BufferedReader r = new java.io.BufferedReader(new java.io.FileReader("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq"))) {
            max = String.format(Locale.GERMANY, " · bis %.1f GHz", Long.parseLong(r.readLine().trim()) / 1e6);
        } catch (Exception ignored) { }
        return pt("cpu", "hardware", "Prozessor", "ok", n + " Kerne" + max + " · " + Build.HARDWARE + (Build.VERSION.SDK_INT >= 31 ? " (" + Build.SOC_MODEL + ")" : ""), "", null);
    }

    private static JSONObject withPlan(JSONObject d) throws Exception {
        return plan == null ? d : new JSONObject(d.toString()).put("plan", plan);
    }

    private static JSONObject findFix(String punkt, String id) throws Exception {
        if (last == null) return null;
        JSONArray p = last.getJSONArray("punkte");
        for (int i = 0; i < p.length(); i++) {
            JSONObject x = p.getJSONObject(i);
            if (!x.optString("id").equals(punkt)) continue;
            JSONArray f = x.optJSONArray("fixes");
            for (int k = 0; f != null && k < f.length(); k++) if (f.getJSONObject(k).optString("id").equals(id)) return f.getJSONObject(k);
        }
        return null;
    }

    /**
     * "Sichere Punkte beheben": alle Schritte nacheinander. Die meisten Handy-Reparaturen öffnen eine Android-Seite; damit keine
     * die andere verdeckt, werden sie gesammelt und rückwärts gestapelt: Schritt 1 liegt oben, "Zurück" führt zum nächsten Schritt.
     */
    static synchronized JSONObject runPlan(Context ctx, JSONArray steps) throws Exception {
        if (steps == null || steps.length() == 0) return new JSONObject().put("fehler", "Keine Schritte im Plan.");
        if (last == null) scan(ctx);
        JSONArray out = new JSONArray();
        List<Intent> pages = new ArrayList<>();
        int ok = 0, bad = 0;
        collect = pages;
        try {
            for (int i = 0; i < steps.length(); i++) {
                JSONObject s = steps.getJSONObject(i);
                String punkt = s.optString("punkt"), id = s.optString("fix");
                JSONObject f = findFix(punkt, id);
                JSONObject st = new JSONObject().put("punkt", punkt).put("fix", id).put("name", f != null ? f.optString("name") : id).put("neustart", false);
                JSONObject r;
                try { r = fix(ctx, punkt, id, false); } catch (Exception e) { r = new JSONObject().put("fehler", String.valueOf(e.getMessage())); }
                if (r.has("fehler")) { st.put("status", "fehler").put("ergebnis", r.optString("fehler")); bad++; }
                else if (r.optBoolean("frage_endgueltig")) { st.put("status", "uebersprungen").put("ergebnis", "Übersprungen: " + r.optString("grund")); }
                else { st.put("status", "fertig").put("ergebnis", r.optString("meldung", "Erledigt.")); ok++; }
                out.put(st);
            }
        } finally {
            collect = null;
        }
        // Rückwärts öffnen: die zuletzt geöffnete Seite liegt oben, also kommt Schritt 1 zuerst.
        Handler h = new Handler(Looper.getMainLooper());
        for (int k = pages.size() - 1, n = 0; k >= 0; k--, n++) {
            Intent in = pages.get(k);
            h.postDelayed(() -> launch(ctx, in), n * 450L);
        }
        last = null;  // nach dem Zurückkommen neu prüfen
        plan = new JSONObject().put("schritte", out).put("fertig", true).put("wartet", "");
        String m = ok + " von " + out.length() + " Schritten erledigt" + (bad > 0 ? ", " + bad + " ging nicht" : "")
                + (pages.isEmpty() ? "." : ". Android zeigt jetzt " + (pages.size() == 1 ? "die Einstellung" : pages.size() + " Einstellungen nacheinander")
                + ": dort bestätigen, mit „Zurück“ kommst du zum nächsten Schritt und zu Jarvis.");
        return new JSONObject().put("ok", bad == 0).put("meldung", m).put("plan", plan);
    }

    private static void launch(Context ctx, Intent i) {
        try { ctx.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); return; } catch (Exception ignored) { }
        // Ersatz: direkte Akku-Abfrage fehlt -> Liste "Akku-Optimierung", sonst die allgemeinen Einstellungen
        if (Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS.equals(i.getAction())) {
            try { ctx.startActivity(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); return; } catch (Exception ignored) { }
        }
        try { ctx.startActivity(new Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (Exception ignored) { }
    }

    private static void open(Context ctx, Intent i) {
        if (collect != null) { collect.add(i); return; }
        new Handler(Looper.getMainLooper()).post(() -> launch(ctx, i));
    }

    static JSONObject fix(Context ctx, String punkt, String id, boolean endgueltig) throws Exception {
        Uri pkg = Uri.parse("package:" + ctx.getPackageName());
        switch (id) {
            case "storage": open(ctx, new Intent(Settings.ACTION_INTERNAL_STORAGE_SETTINGS)); return ok("Speicher-Einstellungen geöffnet.");
            case "sys": open(ctx, new Intent("android.settings.SYSTEM_UPDATE_SETTINGS")); return ok("System-Updates geöffnet.");
            case "img": return ok("Das Update spielt Jarvis über den PC auf: Gerät per USB an den PC, dann im Fenster Gerätediagnose „Update suchen und einspielen“.");
            case "overlay": open(ctx, new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, pkg)); return ok("Einstellung geöffnet.");
            case "battery": {
                PowerManager pm = ctx.getSystemService(PowerManager.class);
                if (pm != null && pm.isIgnoringBatteryOptimizations(ctx.getPackageName())) return ok("Akku-Optimierung ist für Jarvis schon aus.");
                // Direkte Android-Abfrage "Jarvis immer im Hintergrund laufen lassen?" (ein Tipp auf „Zulassen“), sonst die Liste.
                open(ctx, new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, pkg));
                return ok("Android fragt jetzt: bitte „Zulassen“ tippen, dann ist die Akku-Optimierung für Jarvis aus.");
            }
            case "app": open(ctx, new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, pkg)); return ok("App-Einstellungen geöffnet.");
            case "dev": open(ctx, new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS)); return ok("Entwickler-Optionen geöffnet.");
            case "anim": open(ctx, new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS)); return ok("Entwickler-Optionen geöffnet: dort die drei Animations-Werte auf 1× stellen.");
            case "displayset": open(ctx, new Intent(Settings.ACTION_DISPLAY_SETTINGS)); return ok("Anzeige-Einstellungen geöffnet.");
            case "wifiset": open(ctx, new Intent(Settings.ACTION_WIFI_SETTINGS)); return ok("WLAN-Einstellungen geöffnet.");
            case "autobright":
            case "bright": {
                if (!Settings.System.canWrite(ctx)) {
                    open(ctx, new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, pkg));
                    return ok("Android fragt jetzt, ob Jarvis Systemeinstellungen ändern darf: bitte erlauben und danach nochmal „Beheben“.");
                }
                if ("autobright".equals(id)) {
                    Settings.System.putInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL);
                    return ok("Automatische Helligkeit ist aus.");
                }
                Settings.System.putInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, 128);
                return ok("Helligkeit steht auf 50 %.");
            }
            case "cache":
                if (!endgueltig) return new JSONObject().put("frage_endgueltig", true).put("grund", "Der Jarvis-Cache geht nicht in einen Papierkorb.");
                long s = dirSize(ctx.getCacheDir()) + dirSize(ctx.getExternalCacheDir());
                del(ctx.getCacheDir());
                del(ctx.getExternalCacheDir());
                return ok(gb(s) + " Zwischenspeicher gelöscht.");
            default:
                return new JSONObject().put("fehler", "Diese Reparatur gibt es am Handy nicht.");
        }
    }

    private static void del(File f) {
        if (f == null || !f.exists()) return;
        File[] l = f.listFiles();
        if (l != null) for (File c : l) { if (c.isDirectory()) del(c); if (!c.delete()) c.deleteOnExit(); }
    }

    private static JSONObject ok(String m) throws Exception {
        return new JSONObject().put("ok", true).put("meldung", m);
    }
}
