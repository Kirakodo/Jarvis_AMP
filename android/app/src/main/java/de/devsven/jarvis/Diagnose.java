package de.devsven.jarvis;

import android.Manifest;
import android.app.ActivityManager;
import android.app.AlarmManager;
import android.app.PendingIntent;
import android.app.admin.DevicePolicyManager;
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

    /** Echo Spot / R1 mit Jarvis: Jarvis ist das System, Android-Einstellungen erscheinen dort nicht (Sperrmodus). */
    static boolean jarvisGeraet(Context ctx) {
        String a = Geraet.art(ctx);
        return "spot".equals(a) || "r1".equals(a) || ctx.getSharedPreferences("jarvis_geraet", Context.MODE_PRIVATE).getBoolean("an", false);
    }

    private static boolean besitzer(Context ctx) {
        try { return Besitzer.aktiv(ctx); } catch (Exception e) { return false; }
    }

    private static DevicePolicyManager dpm(Context ctx) {
        return (DevicePolicyManager) ctx.getSystemService(Context.DEVICE_POLICY_SERVICE);
    }

    /** Reparaturen, die nur eine Android-Einstellungsseite öffnen: auf Echo/R1 unsichtbar (Sperrmodus), dort gehen sie über USB. */
    private static final java.util.Set<String> SEITEN = new java.util.HashSet<>(java.util.Arrays.asList(
            "storage", "sys", "overlay", "app", "dev", "anim", "displayset", "wifiset", "bt", "uhrapp"));

    private static JSONObject fxReboot(Context ctx) throws Exception {
        return fx("reboot", "Gerät neu starten", "mittel", "Startet " + (jarvisGeraet(ctx) ? "das Gerät" : "das Handy") + " neu"
                + (besitzer(ctx) ? " (Jarvis darf das als Geräte-Besitzer)." : " (braucht Root, sonst Ein/Aus-Taste lange drücken)."),
                "Das Gerät ist etwa 1 Minute weg. Offene Apps schließen sich.", "Nicht nötig.").put("manuell", true);
    }

    private static JSONObject fxJarvisNeu() throws Exception {
        return fx("jarvisneu", "Jarvis-App neu starten", "gering", "Beendet Jarvis und startet es nach einer Sekunde wieder.", "Jarvis ist etwa 5 Sekunden weg.", "Nicht nötig.");
    }

    private static JSONObject fxDimmen() throws Exception {
        return fx("dimmen", "Helligkeit auf 40 % (weniger Wärme)", "gering", "Das Display ist die größte Wärmequelle: Jarvis stellt die Helligkeit fest auf 40 %.",
                "Das Bild ist dunkler.", "Rückgängig mit dem Helligkeitsregler.");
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
                    + (cyc > 0 ? " · " + cyc + " Ladezyklen" : ""), temp >= 45 ? "Der Akku ist sehr warm. Hülle abnehmen, nicht in der Sonne laden." : "",
                    temp >= 45 ? arr(fxDimmen(), fx("killall", "Hintergrund-Apps beenden", "gering", "Beendet Apps, die im Hintergrund laufen und das Gerät aufheizen.", "Sie starten beim nächsten Öffnen neu.", "Nicht nötig.")) : null));
        }
        // Temperatur / Drosselung
        PowerManager pm = ctx.getSystemService(PowerManager.class);
        if (Build.VERSION.SDK_INT >= 29 && pm != null) {
            int th = pm.getCurrentThermalStatus();
            String[] n = {"normal", "leicht warm", "warm (gedrosselt)", "heiß (stark gedrosselt)", "kritisch", "Notfall", "Abschaltung droht"};
            p.put(pt("temp", "hardware", "Temperatur", th >= 3 ? "fehler" : th >= 2 ? "warn" : "ok", "Wärmestatus: " + n[Math.min(th, n.length - 1)],
                    th >= 2 ? "Das Gerät bremst sich wegen Wärme. Apps schließen, nicht beim Laden spielen." : "",
                    th >= 2 ? arr(fxDimmen(), fx("killall", "Hintergrund-Apps beenden", "gering", "Beendet Apps, die im Hintergrund laufen und das Gerät aufheizen.", "Sie starten beim nächsten Öffnen neu.", "Nicht nötig."), fxReboot(ctx)) : null));
        }
        // RAM
        ActivityManager am = ctx.getSystemService(ActivityManager.class);
        if (am != null) {
            ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
            am.getMemoryInfo(mi);
            long used = Math.round(100.0 * (mi.totalMem - mi.availMem) / mi.totalMem);
            boolean knapp = mi.lowMemory || used >= 90;
            p.put(pt("ram", "hardware", "Arbeitsspeicher " + gb(mi.totalMem), knapp ? "warn" : "ok", used + " % belegt · " + gb(mi.availMem) + " frei"
                    + (mi.lowMemory ? " · Speicher knapp" : ""), knapp ? "Ist der Speicher knapp, beendet Android Jarvis im Hintergrund." : "",
                    knapp ? arr(fx("killall", "Hintergrund-Apps beenden", "gering", "Beendet Apps im Hintergrund und gibt ihren Speicher frei. Jarvis bleibt.", "Sie starten beim nächsten Öffnen neu.", "Nicht nötig."),
                            fxJarvisNeu(), fxReboot(ctx)) : null));
        }
        // Speicher
        StatFs fs = new StatFs(Environment.getDataDirectory().getPath());
        long tot = fs.getTotalBytes(), free = fs.getAvailableBytes();
        double pc = 100.0 * free / Math.max(1, tot);
        p.put(pt("space", "software", "Speicherplatz", pc < 5 ? "fehler" : pc < 10 ? "warn" : "ok", gb(free) + " frei von " + gb(tot) + " (" + Math.round(pc) + " %)",
                pc < 10 ? "Wenig Platz macht das Handy langsam, Updates scheitern." : "",
                pc < 10 && jarvisGeraet(ctx) ? arr(fx("cache", "Jarvis-Zwischenspeicher leeren", "gering", "Löscht den Zwischenspeicher der Jarvis-App.", "Bilder und Vorschauen laden neu. Der Cache geht nicht in einen Papierkorb, daher fragt Jarvis vorher.", "Keine (nur Zwischenspeicher).").put("endgueltig", true))
                : arr(fx("storage", "Speicher-Einstellungen öffnen", "gering", "Öffnet die Android-Speicherverwaltung (dort: „Speicher freigeben“).", "Keins: Android fragt dort selbst nach, bevor etwas gelöscht wird.", ""))));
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
        boolean bes = besitzer(ctx), jg = jarvisGeraet(ctx);
        boolean mic = ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED;
        boolean noti = Build.VERSION.SDK_INT >= 33 && ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED;
        if (bes && (mic || noti)) f.put(fx("permgrant", "Fehlende Rechte direkt erteilen", "gering", "Jarvis ist Geräte-Besitzer und erteilt sich Mikrofon/Benachrichtigungen selbst, ohne Einstellungsseite.",
                "Keins.", "Rückgängig in den App-Einstellungen."));
        if (!jg && !Settings.canDrawOverlays(ctx)) { miss.append("Über anderen Apps (Kreis), "); f.put(fx("overlay", "„Über anderen Apps“ erlauben", "gering", "Öffnet die Einstellung, damit der Jarvis-Kreis schweben darf.", "Keins.", "")); }
        if (pm != null && !pm.isIgnoringBatteryOptimizations(ctx.getPackageName())) { miss.append("Akku-Optimierung aus, "); f.put(fx("battery", "Akku-Optimierung für Jarvis ausschalten", "gering", "Öffnet die Akku-Einstellung für Jarvis, damit Android Jarvis im Hintergrund nicht beendet.", "Jarvis verbraucht im Hintergrund etwas mehr Akku.", "")); }
        if (miss.length() > 0 && !jg) f.put(fx("app", "App-Berechtigungen öffnen", "gering", "Öffnet die Android-Einstellungen der Jarvis-App.", "Keins.", ""));
        p.put(pt("perm", "system", "Jarvis-Berechtigungen", miss.length() > 0 ? "warn" : "ok", miss.length() > 0 ? "Fehlt: " + miss.substring(0, miss.length() - 2) : "Alles erlaubt", "", f));
        // Entwickler-Optionen / USB-Debugging
        boolean dev = Settings.Global.getInt(ctx.getContentResolver(), Settings.Global.DEVELOPMENT_SETTINGS_ENABLED, 0) == 1;
        boolean adb = Settings.Global.getInt(ctx.getContentResolver(), Settings.Global.ADB_ENABLED, 0) == 1;
        if (jg) p.put(pt("sec", "system", "Sicherheit", "ok", (adb ? "USB-Debugging an" : "USB-Debugging aus") + (bes ? " · Jarvis ist Geräte-Besitzer" : ""),
                adb ? "Auf diesem Jarvis-Gerät gewollt: darüber repariert Jarvis Display, Kernel und System vom PC aus." : "", null));
        else p.put(pt("sec", "system", "Sicherheit", adb ? "warn" : dev ? "info" : "ok", (dev ? "Entwickler-Optionen an" : "Entwickler-Optionen aus") + (adb ? " · USB-Debugging an" : ""),
                adb ? "USB-Debugging erlaubt an fremden PCs/Ladesäulen Zugriff, wenn du es bestätigst. Nur einschalten, wenn du es brauchst." : "",
                dev ? arr(fx("dev", "Entwickler-Optionen öffnen", "gering", "Öffnet die Entwickler-Optionen (dort USB-Debugging ausschalten).", "Keins.", "")) : null));
        // Bildschirm (Sven 19.12.: Flackern am Echo Spot). Häufige Ursachen: automatische Helligkeit springt (Lichtsensor),
        // sehr niedrige Helligkeit (PWM-Dimmung flackert sichtbar), wechselnde Bildwiederholrate, Hardware-Overlays im Grafiktreiber.
        try { p.put(display(ctx)); } catch (Exception ignored) { }
        try { JSONObject x = exits(ctx); if (x != null) p.put(x); } catch (Exception ignored) { }
        try { JSONObject x = wlan(ctx); if (x != null) p.put(x); } catch (Exception ignored) { }
        try { p.put(cpu()); } catch (Exception ignored) { }
        long up = SystemClock.elapsedRealtime() / 86400000L;
        p.put(pt("up", "system", "Laufzeit", up > 14 ? "info" : "ok", up + " Tage ohne Neustart", up > 14 ? "Ein Neustart ab und zu hält Android flott." : "",
                up > 14 ? arr(fxReboot(ctx)) : null));
        try { JSONObject x = uhr(ctx); if (x != null) p.put(x); } catch (Exception ignored) { }
        int fe = 0, wa = 0, in = 0;
        for (int i = 0; i < p.length(); i++) { String s = p.getJSONObject(i).getString("status"); if ("fehler".equals(s)) fe++; else if ("warn".equals(s)) wa++; else if ("info".equals(s)) in++; }
        JSONObject out = new JSONObject().put("titel", Build.MANUFACTURER + " " + Build.MODEL).put("os", "Android " + Build.VERSION.RELEASE + " · " + (Build.VERSION.SDK_INT >= 31 ? Build.SOC_MODEL : Build.HARDWARE))
                .put("admin", besitzer(ctx)).put("plattform", "android").put("punkte", p)
                .put("host_id", DiagHost.hostId(ctx).substring(4)).put("geraet_art", Geraet.art(ctx)).put("besitzer", besitzer(ctx)).put("zeit", System.currentTimeMillis() / 1000.0)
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
        if (rate > 0 && rate < 55) why.append(String.format(Locale.GERMANY, "Das Display läuft nur mit %.0f Hz (normal 60). Viele LCDs flackern dann sichtbar. ", rate));
        boolean prob = why.length() > 0;
        String text = why.length() > 0 ? why.toString().trim() : "Keine typische Flacker-Ursache in den Einstellungen gefunden. Flackert es trotzdem: Hardware-Overlays abschalten (geht über USB am PC) oder Netzteil prüfen.";
        JSONArray f = new JSONArray();
        if (auto) f.put(fx("autobright", "Automatische Helligkeit ausschalten", "gering", "Stellt die Helligkeit auf fest, damit der Lichtsensor sie nicht mehr springen lässt.",
                "Das Display passt sich nicht mehr an das Raumlicht an.", "Rückgängig in den Anzeige-Einstellungen."));
        if (brPc < 25) f.put(fx("bright", "Helligkeit auf 50 % stellen", "gering", "Setzt die Helligkeit auf 50 %. Darüber dimmen die meisten Displays ohne Flackern.",
                "Etwas mehr Stromverbrauch.", "Rückgängig mit dem Helligkeitsregler."));
        if (anim != 1f) f.put(fx("anim", "Animationen auf normal stellen", "gering", "Setzt die Animationsgeschwindigkeit auf 1× (öffnet die Entwickler-Optionen).", "Keins.", ""));
        if (jarvisGeraet(ctx)) {
            f.put(fx("bright100", "Helligkeit 100 % (ohne Dimmen)", "gering", "Viele Displays dimmen per schnellem An/Aus (PWM). Auf 100 % gibt es kein Dimmen und damit kein PWM-Flackern.",
                    "Heller und etwas wärmer.", "Rückgängig mit dem Helligkeitsregler."));
            why.append("Flackert der ganze Bildschirm gleichmäßig, liegt es meist an der Bildwiederholrate des Display-Treibers (Echo Spot: 50 statt 60 Hz). "
                    + "Das behebt Jarvis über USB vom PC: Punkt „Bildschirm / Flackern · USB-Tiefenprüfung“ (🔌). ");
            text = (prob ? "" : "In den Einstellungen ist nichts auffällig. ") + why.toString().trim();
        } else f.put(fx("displayset", "Anzeige-Einstellungen öffnen", "gering", "Öffnet die Anzeige-Einstellungen am Gerät.", "Keins.", ""));
        JSONObject o = pt("display", "hardware", "Bildschirm", prob ? "warn" : "ok",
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
                mem > 0 ? "Android beendet Jarvis wegen Speichermangel: andere Apps schließen oder Akku-Optimierung für Jarvis ausschalten."
                        : crash + anr > 0 ? "Jarvis ist abgestürzt oder hing. Ein Neustart der App hilft meist, die Absturz-Zeilen unten helfen bei der Ursache." : "",
                n > 0 ? (jarvisGeraet(ctx) ? arr(fxJarvisNeu(), fxReboot(ctx)) : arr(fxJarvisNeu(), fx("battery", "Akku-Optimierung für Jarvis ausschalten", "gering",
                        "Android beendet Jarvis dann nicht mehr im Hintergrund.", "Etwas mehr Akkuverbrauch.", "")))
                        : null);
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
                rssi < -70 || jarvisGeraet(ctx) ? arr(fx("wlanneu", "WLAN neu verbinden", "gering", "Trennt das WLAN kurz und verbindet neu (holt oft ein besseres Signal/einen näheren Zugangspunkt).",
                        "Jarvis ist ein paar Sekunden offline.", "Nicht nötig."), fx("wifiset", "WLAN-Einstellungen öffnen", "gering", "Öffnet die WLAN-Einstellungen am Gerät.", "Keins.", ""))
                : arr(fx("wifiset", "WLAN-Einstellungen öffnen", "gering", "Öffnet die WLAN-Einstellungen am Gerät.", "Keins.", "")));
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
        if (SEITEN.contains(id) && jarvisGeraet(ctx) && !Besitzer.frei(ctx)) {
            return new JSONObject().put("ok", false).put("meldung", "Auf diesem Gerät zeigt Android keine Einstellungsseiten (Jarvis-Sperre). "
                    + "Diese Reparatur macht Jarvis über USB vom PC aus: Gerät an den PC mit Jarvis stecken, dann erscheinen die Punkte mit 🔌.");
        }
        switch (id) {
            case "reboot": {
                if (besitzer(ctx) && Build.VERSION.SDK_INT >= 24) {
                    new Handler(Looper.getMainLooper()).postDelayed(() -> { try { dpm(ctx).reboot(Besitzer.admin(ctx)); } catch (Exception ignored) { } }, 1500);
                    return ok("Das Gerät startet in 2 Sekunden neu.");
                }
                JSONObject r = new JSONObject(DeviceInfo.reboot());
                return r.has("fehler") ? new JSONObject().put("ok", false).put("meldung", r.optString("fehler")) : ok(r.optString("meldung", "Das Gerät startet neu."));
            }
            case "jarvisneu": {
                Intent i = new Intent(ctx, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                PendingIntent pi = PendingIntent.getActivity(ctx, 4711, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_CANCEL_CURRENT);
                AlarmManager am = ctx.getSystemService(AlarmManager.class);
                if (am != null) am.set(AlarmManager.RTC, System.currentTimeMillis() + 1500, pi);
                new Handler(Looper.getMainLooper()).postDelayed(() -> android.os.Process.killProcess(android.os.Process.myPid()), 600);
                return ok("Jarvis startet neu.");
            }
            case "killall": {
                ActivityManager am = ctx.getSystemService(ActivityManager.class);
                int n = 0;
                if (am != null) for (android.content.pm.ApplicationInfo ai : ctx.getPackageManager().getInstalledApplications(0)) {
                    if (ai.packageName.equals(ctx.getPackageName()) || (ai.flags & android.content.pm.ApplicationInfo.FLAG_SYSTEM) != 0) continue;
                    try { am.killBackgroundProcesses(ai.packageName); n++; } catch (Exception ignored) { }
                }
                return ok("Hintergrund-Apps beendet (" + n + " geprüft). Android gibt ihren Speicher frei.");
            }
            case "dimmen": return helligkeit(ctx, 102, "Helligkeit steht auf 40 %.");
            case "bright100": return helligkeit(ctx, 255, "Helligkeit steht auf 100 %. Flackert es noch? Dann ist es die Bildwiederholrate: Punkt mit 🔌 über USB.");
            case "permgrant": {
                if (!besitzer(ctx) || Build.VERSION.SDK_INT < 23) return new JSONObject().put("ok", false).put("meldung", "Das geht nur, wenn Jarvis Geräte-Besitzer ist.");
                DevicePolicyManager d = dpm(ctx);
                int n = 0;
                java.util.List<String> perms = new ArrayList<>(java.util.Arrays.asList(Manifest.permission.RECORD_AUDIO, Manifest.permission.CAMERA));
                if (Build.VERSION.SDK_INT >= 33) perms.add(Manifest.permission.POST_NOTIFICATIONS);
                for (String perm : perms) {
                    try { if (d.setPermissionGrantState(Besitzer.admin(ctx), ctx.getPackageName(), perm, DevicePolicyManager.PERMISSION_GRANT_STATE_GRANTED)) n++; } catch (Exception ignored) { }
                }
                return ok(n + " Rechte erteilt.");
            }
            case "wlanneu": {
                WifiManager wm = (WifiManager) ctx.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
                boolean ok;
                try { ok = wm != null && (jarvisGeraet(ctx) ? WlanWaechter.neu(wm) : wm.disconnect() && wm.reconnect()); } catch (Exception e) { ok = false; }
                if (ok) return ok("WLAN wird neu verbunden (ein paar Sekunden).");
                if (jarvisGeraet(ctx)) return new JSONObject().put("ok", false).put("meldung", "Android lässt das hier nicht zu. Über USB vom PC: Punkt „Einrichtung vom PC“ › „WLAN vom PC übernehmen“ (🔌).");
                open(ctx, new Intent(Settings.ACTION_WIFI_SETTINGS));
                return ok("Android lässt Apps das WLAN nicht neu verbinden: WLAN-Einstellungen geöffnet, dort kurz aus- und einschalten.");
            }
            case "bt": open(ctx, new Intent(Settings.ACTION_BLUETOOTH_SETTINGS)); return ok("Bluetooth-Einstellungen geöffnet.");
            case "uhrping": return uhrPing(ctx);
            case "uhrapp": {
                for (String pk : new String[]{"com.samsung.android.app.watchmanager", "com.google.android.apps.wear.companion", "com.google.android.wearable.app"}) {
                    Intent i = ctx.getPackageManager().getLaunchIntentForPackage(pk);
                    if (i != null) { open(ctx, i); return ok("Uhr-App geöffnet: dort prüfen, ob die Uhr verbunden ist."); }
                }
                return new JSONObject().put("ok", false).put("meldung", "Keine Uhr-App (Galaxy Wearable / Wear OS) gefunden.");
            }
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
                if (besitzer(ctx) && Build.VERSION.SDK_INT >= 28) {
                    DevicePolicyManager d = dpm(ctx);
                    d.setSystemSetting(Besitzer.admin(ctx), Settings.System.SCREEN_BRIGHTNESS_MODE, "0");
                    if ("bright".equals(id)) d.setSystemSetting(Besitzer.admin(ctx), Settings.System.SCREEN_BRIGHTNESS, "128");
                    return ok("autobright".equals(id) ? "Automatische Helligkeit ist aus." : "Helligkeit steht auf 50 %.");
                }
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

    /** Helligkeit fest setzen: als Geräte-Besitzer direkt, sonst mit der Freigabe „Systemeinstellungen ändern“. */
    private static JSONObject helligkeit(Context ctx, int wert, String msg) throws Exception {
        if (besitzer(ctx) && Build.VERSION.SDK_INT >= 28) {
            DevicePolicyManager d = dpm(ctx);
            d.setSystemSetting(Besitzer.admin(ctx), Settings.System.SCREEN_BRIGHTNESS_MODE, "0");
            d.setSystemSetting(Besitzer.admin(ctx), Settings.System.SCREEN_BRIGHTNESS, String.valueOf(wert));
            return ok(msg);
        }
        if (!Settings.System.canWrite(ctx)) {
            if (jarvisGeraet(ctx)) return new JSONObject().put("ok", false).put("meldung", "Jarvis darf die Helligkeit hier noch nicht ändern. Über USB vom PC geht es (Punkt 🔌 „Helligkeit 100 %“).");
            open(ctx, new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + ctx.getPackageName())));
            return ok("Android fragt jetzt, ob Jarvis Systemeinstellungen ändern darf: bitte erlauben und danach nochmal „Beheben“.");
        }
        Settings.System.putInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL);
        Settings.System.putInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, wert);
        return ok(msg);
    }

    /** Wear-OS-Uhr am Handy: verbunden? Antwortet sie? (Sven 20.12.: Diagnose auf jedem Gerät, auch der Uhr.) */
    static JSONObject uhr(Context ctx) throws Exception {
        if (jarvisGeraet(ctx)) return null;
        android.content.SharedPreferences sp = Pin.prefs(ctx);
        long ping = sp.getLong("uhr_ping", 0);
        java.util.List<com.google.android.gms.wearable.Node> nodes;
        try {
            nodes = com.google.android.gms.tasks.Tasks.await(com.google.android.gms.wearable.Wearable.getNodeClient(ctx).getConnectedNodes(), 5, java.util.concurrent.TimeUnit.SECONDS);
        } catch (Exception e) {
            nodes = new ArrayList<>();
        }
        if (nodes.isEmpty() && ping == 0) return null;   // nie eine Uhr gehabt: kein Punkt
        JSONArray det = new JSONArray();
        for (com.google.android.gms.wearable.Node n : nodes) det.put("Verbunden: " + n.getDisplayName() + (n.isNearby() ? " (in der Nähe)" : " (über WLAN/Cloud)"));
        long ago = ping > 0 ? (System.currentTimeMillis() - ping) / 60000 : -1;
        if (ping > 0) det.put("Letzte Meldung der Jarvis-Uhr-App: " + new SimpleDateFormat("dd.MM. HH:mm", Locale.GERMANY).format(new Date(ping)));
        String st = nodes.isEmpty() ? "warn" : "ok";
        JSONArray f = new JSONArray();
        f.put(fx("uhrping", "Verbindung zur Uhr testen", "gering", "Schickt der Jarvis-Uhr-App eine Statusmeldung und prüft, ob sie ankommt.", "Keins.", ""));
        if (nodes.isEmpty()) {
            f.put(fx("bt", "Bluetooth-Einstellungen öffnen", "gering", "Öffnet Bluetooth: dort prüfen, ob es an ist und die Uhr gekoppelt ist.", "Keins.", ""));
            f.put(fx("uhrapp", "Uhr-App öffnen (Galaxy Wearable / Wear OS)", "gering", "Öffnet die Begleit-App der Uhr, dort „Verbinden“.", "Keins.", ""));
        }
        JSONObject o = pt("uhr", "hardware", "Uhr (Wear OS)", st, nodes.isEmpty() ? "nicht verbunden" : nodes.size() + " verbunden" + (ago >= 0 ? " · zuletzt vor " + (ago < 60 ? ago + " Min" : ago / 60 + " Std") : ""),
                nodes.isEmpty() ? "Die Uhr ist gerade nicht mit dem Handy verbunden: Fragen von der Uhr kommen dann nicht an. Bluetooth an, Uhr in der Nähe, Uhr-App verbunden." : "", f);
        o.put("details", det);
        return o;
    }

    private static JSONObject uhrPing(Context ctx) throws Exception {
        java.util.List<com.google.android.gms.wearable.Node> nodes;
        try {
            nodes = com.google.android.gms.tasks.Tasks.await(com.google.android.gms.wearable.Wearable.getNodeClient(ctx).getConnectedNodes(), 5, java.util.concurrent.TimeUnit.SECONDS);
        } catch (Exception e) {
            return new JSONObject().put("ok", false).put("meldung", "Die Uhr-Verbindung von Google antwortet nicht: " + e.getMessage());
        }
        if (nodes.isEmpty()) return new JSONObject().put("ok", false).put("meldung", "Keine Uhr verbunden. Bluetooth und die Uhr-App prüfen.");
        int ok = 0;
        byte[] msg = "{\"state\":0}".getBytes(java.nio.charset.StandardCharsets.UTF_8);
        for (com.google.android.gms.wearable.Node n : nodes) {
            try { com.google.android.gms.tasks.Tasks.await(com.google.android.gms.wearable.Wearable.getMessageClient(ctx).sendMessage(n.getId(), "/jarvis/status", msg), 5, java.util.concurrent.TimeUnit.SECONDS); ok++; }
            catch (Exception ignored) { }
        }
        return ok > 0 ? ok("Die Uhr hat die Meldung bekommen (" + ok + " von " + nodes.size() + "). Die Verbindung steht.")
                : new JSONObject().put("ok", false).put("meldung", "Die Meldung kam nicht an. Ist die Jarvis-App auf der Uhr installiert? Sonst Uhr neu starten.");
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
