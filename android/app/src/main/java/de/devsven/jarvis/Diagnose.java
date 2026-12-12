package de.devsven.jarvis;

import android.Manifest;
import android.app.ActivityManager;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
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
import java.util.Date;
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

    static String handle(Context ctx, String argsJson) {
        try {
            JSONObject a = new JSONObject(argsJson == null || argsJson.isEmpty() ? "{}" : argsJson);
            String akt = a.optString("aktion", "letzte");
            switch (akt) {
                case "letzte":
                    return (last != null ? last : scan(ctx)).toString();
                case "scan":
                    return scan(ctx).toString();
                case "beheben":
                    return fix(ctx, a.optString("punkt"), a.optString("fix"), a.optBoolean("endgueltig")).toString();
                case "sicherungen":
                    return new JSONObject().put("sicherungen", new JSONArray()).toString();
                case "admin":
                    return new JSONObject().put("admin", false).put("helfer", false).toString();
                case "plan_stop":
                    return new JSONObject().put("ok", true).toString();
                default:
                    return new JSONObject().put("fehler", "Am Handy gibt es keine Reparatur-Pläne mit Neustart.").toString();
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

    private static void open(Context ctx, Intent i) {
        new Handler(Looper.getMainLooper()).post(() -> {
            try { ctx.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); }
            catch (Exception e) { try { ctx.startActivity(new Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (Exception ignored) { } }
        });
    }

    static JSONObject fix(Context ctx, String punkt, String id, boolean endgueltig) throws Exception {
        Uri pkg = Uri.parse("package:" + ctx.getPackageName());
        switch (id) {
            case "storage": open(ctx, new Intent(Settings.ACTION_INTERNAL_STORAGE_SETTINGS)); return ok("Speicher-Einstellungen geöffnet.");
            case "sys": open(ctx, new Intent("android.settings.SYSTEM_UPDATE_SETTINGS")); return ok("System-Updates geöffnet.");
            case "overlay": open(ctx, new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, pkg)); return ok("Einstellung geöffnet.");
            case "battery": open(ctx, new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)); return ok("Akku-Einstellungen geöffnet: Jarvis auf „Nicht optimieren“ stellen.");
            case "app": open(ctx, new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, pkg)); return ok("App-Einstellungen geöffnet.");
            case "dev": open(ctx, new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS)); return ok("Entwickler-Optionen geöffnet.");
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
