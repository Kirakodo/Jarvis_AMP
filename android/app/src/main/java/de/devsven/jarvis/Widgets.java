package de.devsven.jarvis;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.view.View;
import android.widget.RemoteViews;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.Date;
import java.util.Locale;

/**
 * Startbildschirm-Widgets. Jedes Widget hat eigene Einstellungen (WidgetSetup): Hintergrund, Farbe, Titel, Knöpfe …
 * Daten (Wetter, Termine, Aufgaben, Server, letzte Antwort) kommen gesammelt von GET /j/widget.
 * Der Jarvis-Kern zeigt die Verbindung wie im HUD: Akzentfarbe = verbunden, Rot = keine Verbindung, Gelb = Anmeldung fehlt.
 */
public final class Widgets {
    private Widgets() {}

    static final String ACTION_CHECK = "de.devsven.jarvis.WIDGET_CHECK";
    static final int RED = Color.parseColor("#F87171"), AMBER = Color.parseColor("#FBBF24"), MUTED = Color.parseColor("#7FA9C0"),
            TEXT = Color.parseColor("#E6FDFF");

    // ---------- Arten ----------
    static final String KLEIN = "klein", LEISTE = "leiste", BEFEHLE = "befehle", WETTER = "wetter", TERMINE = "termine",
            AUFGABEN = "aufgaben", SERVER = "server", ANTWORT = "antwort", AMP = "amp", ROOTSRV = "rootserver", MC = "mc", CHALLENGE = "challenge";

    public abstract static class Base extends AppWidgetProvider {
        abstract String kind();

        @Override public void onUpdate(Context c, AppWidgetManager m, int[] ids) {
            draw(c);
            // Nach einem Neustart meldet Android jede Widget-Art einzeln: eine Prüfung reicht für alle
            long now = android.os.SystemClock.elapsedRealtime();
            if (geprueft != 0 && now - geprueft < 10_000) return;
            geprueft = now;
            check(c, goAsync(), false);
        }

        @Override public void onReceive(Context c, Intent i) {
            super.onReceive(c, i);
            if (ACTION_CHECK.equals(i.getAction())) check(c, goAsync(), true);
        }

        @Override public void onDeleted(Context c, int[] ids) {
            SharedPreferences.Editor e = prefs(c).edit();
            for (int id : ids) for (String k : prefs(c).getAll().keySet()) if (k.startsWith("w" + id + "_")) e.remove(k);
            e.apply();
        }

        @Override public void onAppWidgetOptionsChanged(Context c, AppWidgetManager m, int id, android.os.Bundle o) { draw(c); }
    }

    public static class Klein extends Base { @Override String kind() { return KLEIN; } }
    public static class Leiste extends Base { @Override String kind() { return LEISTE; } }
    public static class Befehle extends Base { @Override String kind() { return BEFEHLE; } }
    public static class Wetter extends Base { @Override String kind() { return WETTER; } }
    public static class Termine extends Base { @Override String kind() { return TERMINE; } }
    public static class Aufgaben extends Base { @Override String kind() { return AUFGABEN; } }
    public static class Server extends Base { @Override String kind() { return SERVER; } }
    public static class Antwort extends Base { @Override String kind() { return ANTWORT; } }
    public static class Amp extends Base { @Override String kind() { return AMP; } }
    public static class RootServer extends Base { @Override String kind() { return ROOTSRV; } }
    public static class Mc extends Base { @Override String kind() { return MC; } }
    public static class Challenge extends Base { @Override String kind() { return CHALLENGE; } }

    static final Class<?>[] ALL = {Klein.class, Leiste.class, Befehle.class, Wetter.class, Termine.class, Aufgaben.class, Server.class, Antwort.class, Amp.class, RootServer.class, Mc.class, Challenge.class};

    static String kindOf(Context c, int id) {
        android.appwidget.AppWidgetProviderInfo info = AppWidgetManager.getInstance(c).getAppWidgetInfo(id);
        String n = info == null ? "" : info.provider.getClassName();
        for (Class<?> k : ALL) {
            if (k.getName().equals(n)) {
                try { return ((Base) k.getDeclaredConstructor().newInstance()).kind(); } catch (Exception ignored) {}
            }
        }
        return KLEIN;
    }

    // ---------- Knöpfe (Aktionen) ----------
    static final class Act {
        final String id, name, group, ask;
        final int icon;
        Act(String g, String id, String name, int icon) { this(g, id, name, icon, null); }
        /** ask = fester Satz: Knopf öffnet den Chat-Startbildschirm und fragt Jarvis. */
        Act(String g, String id, String name, int icon, String ask) { this.group = g; this.id = id; this.name = name; this.icon = icon; this.ask = ask; }
    }

    /** Gruppen in den Widget-Einstellungen (Reihenfolge wie hier). */
    static final String[] GROUPS = {"Jarvis", "Fenster", "Werkzeuge", "Kacheln", "Fragen", "Eigene Befehle"};

    static final Act[] ACTS = {
            new Act("Jarvis", "mic", "Sprechen", R.drawable.w_mic),
            new Act("Jarvis", "chat", "Chat", R.drawable.w_chat),
            new Act("Jarvis", "type", "Tippen", R.drawable.w_keys),
            new Act("Jarvis", "listen", "Zuhören", R.drawable.w_ear),
            new Act("Jarvis", "meeting", "Meeting", R.drawable.w_users),
            new Act("Jarvis", "tiles", "Kacheln", R.drawable.w_grid),
            new Act("Jarvis", "open", "Öffnen", R.drawable.w_open),
            new Act("Jarvis", "convs", "Unterhaltungen", R.drawable.w_chat),
            new Act("Jarvis", "cam", "Kamera", R.drawable.w_cam),
            new Act("Jarvis", "screen", "Bildschirm", R.drawable.w_screen),
            new Act("Jarvis", "doc", "Dokument", R.drawable.w_doc),
            new Act("Fenster", "mem", "Gedächtnis", R.drawable.w_brain),
            new Act("Fenster", "challenges", "Challenges", R.drawable.w_trophy),
            new Act("Fenster", "think", "Gedanken", R.drawable.w_think),
            new Act("Fenster", "hist", "Verlauf", R.drawable.w_hist),
            new Act("Fenster", "kg", "Gehirn", R.drawable.w_brain),
            new Act("Fenster", "wb", "Weltblick", R.drawable.w_globe),
            new Act("Fenster", "scan3d", "3D-Scan", R.drawable.w_cube),
            new Act("Fenster", "show", "Anzeige", R.drawable.w_img),
            new Act("Fenster", "claude", "Claude-Aufträge", R.drawable.w_spark),
            new Act("Fenster", "voice", "Stimme", R.drawable.w_wave),
            new Act("Fenster", "designer", "Designer", R.drawable.w_brush),
            new Act("Fenster", "settings", "Einstellungen", R.drawable.w_gear),
            new Act("Fenster", "sms", "SMS", R.drawable.w_sms),
            new Act("Werkzeuge", "amp", "AMP", R.drawable.w_cpu),
            new Act("Werkzeuge", "rootsrv", "Root-Server", R.drawable.w_server),
            new Act("Werkzeuge", "mcn", "Minecraft-Netzwerk", R.drawable.w_cube),
            new Act("Werkzeuge", "espdev", "ESP-Geräte", R.drawable.w_plug),
            new Act("Werkzeuge", "ruview", "WLAN-Sensor", R.drawable.w_wifi),
            new Act("Werkzeuge", "daten", "Daten-Labor", R.drawable.w_chart),
            new Act("Werkzeuge", "sim", "Simulationen", R.drawable.w_flask),
            new Act("Werkzeuge", "re", "RE-Labor", R.drawable.w_code),
            new Act("Werkzeuge", "fern", "Fernsteuerung", R.drawable.w_remote),
            new Act("Werkzeuge", "diag", "Diagnose", R.drawable.w_cpu),
            new Act("Werkzeuge", "android", "Android", R.drawable.w_phone),
            new Act("Werkzeuge", "windows", "Windows", R.drawable.w_pc),
            new Act("Werkzeuge", "linux", "Linux", R.drawable.w_pc),
            new Act("Werkzeuge", "assist", "Werkzeuge", R.drawable.w_wrench),
            new Act("Kacheln", "k_mail", "Mails", R.drawable.w_mail),
            new Act("Kacheln", "k_home", "Home Assistant", R.drawable.w_home),
            new Act("Kacheln", "k_calendar", "Termine", R.drawable.w_cal),
            new Act("Kacheln", "k_notes", "Aufgaben", R.drawable.w_check),
            new Act("Kacheln", "k_weather", "Wetter", R.drawable.w_sun),
            new Act("Kacheln", "k_timers", "Timer", R.drawable.w_timer),
            new Act("Kacheln", "k_system", "Systeme", R.drawable.w_server),
            new Act("Kacheln", "k_news", "Nachrichten", R.drawable.w_news),
            new Act("Kacheln", "k_challenges", "Challenges", R.drawable.w_trophy),
            new Act("Kacheln", "k_mcn", "Minecraft", R.drawable.w_cube),
            new Act("Fragen", "q_tag", "Mein Tag", R.drawable.w_cal, "Was steht heute an? Termine, Aufgaben und Wetter kurz zusammengefasst."),
            new Act("Fragen", "q_mail", "Neue Mails?", R.drawable.w_mail, "Habe ich neue wichtige E-Mails?"),
            new Act("Fragen", "q_server", "Server-Check", R.drawable.w_server, "Wie geht es dem Server und den AMP-Instanzen?"),
            new Act("Fragen", "q_claude", "Was macht Claude?", R.drawable.w_spark, "Was macht Claude gerade?"),
            new Act("Fragen", "q_musik", "Musik", R.drawable.w_music, "Spiel Musik."),
            new Act("Fragen", "q_film", "Film-Tipp", R.drawable.w_film, "Empfiehl mir einen Film oder eine Serie für heute."),
            new Act("Fragen", "q_wlan", "Wer ist da?", R.drawable.w_wifi, "Ist gerade jemand im Raum? Frag den WLAN-Sensor."),
            new Act("Eigene Befehle", "cmd1", "Befehl 1", R.drawable.w_bolt),
            new Act("Eigene Befehle", "cmd2", "Befehl 2", R.drawable.w_bolt),
            new Act("Eigene Befehle", "cmd3", "Befehl 3", R.drawable.w_bolt),
            new Act("Eigene Befehle", "cmd4", "Befehl 4", R.drawable.w_bolt),
            new Act("Eigene Befehle", "cmd5", "Befehl 5", R.drawable.w_bolt),
            new Act("Eigene Befehle", "cmd6", "Befehl 6", R.drawable.w_bolt),
    };

    /** Anzahl eigener Befehle (cmd1 … cmdN). */
    static final int CMDS = 6;
    /** Höchstzahl Knöpfe im Kurzbefehle-Widget; sichtbar sind so viele, wie in die Größe passen. */
    static final int MAX_BEFEHLE = 12;

    static Act act(String id) {
        for (Act a : ACTS) if (a.id.equals(id)) return a;
        return ACTS[0];
    }

    /** Name eines Knopfs, bei eigenen Befehlen der vergebene Name oder der Satz. */
    static String actName(Context c, String id) {
        if (id.startsWith("cmd")) {
            SharedPreferences p = prefs(c);
            String n = p.getString(id + "_name", ""), t = p.getString(id + "_text", "");
            return !n.isEmpty() ? n : !t.isEmpty() ? t : act(id).name;
        }
        return act(id).name;
    }

    static final String DEF_LEISTE = "mic,type,listen,tiles", DEF_BEFEHLE = "chat,listen,cam,scan3d";

    private static final int FLAGS = PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE;

    static PendingIntent intentFor(Context c, String id) {
        switch (id) {
            case "mic": {
                Intent i = new Intent(c, MainActivity.class).setAction(Intent.ACTION_ASSIST).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                return PendingIntent.getActivity(c, 1, i, FLAGS);
            }
            case "screen": {
                Intent i = new Intent(c, ProjectionActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION);
                return PendingIntent.getActivity(c, 2, i, FLAGS);
            }
            case "cmd1": case "cmd2": case "cmd3": case "cmd4": case "cmd5": case "cmd6": {
                // Eigener Befehl: Chat-Startbildschirm, Jarvis antwortet dort (ohne Satz: wie bisher im Hintergrund)
                String t = prefs(c).getString(id + "_text", "").trim();
                if (!t.isEmpty()) return open(c, id, "/?tab=chat&act=chatonly&ask=" + Uri.encode(t));
                Intent i = new Intent(c, Command.class).setAction("de.devsven.jarvis.CMD").setData(Uri.parse("jarvis-cmd://" + id))
                        .putExtra("cmd", id);
                return PendingIntent.getBroadcast(c, 30 + id.charAt(3), i, FLAGS);
            }
            case "chat": return open(c, "chat", "/?tab=chat&act=chatonly");  // nur die Unterhaltung als Vollbild, ohne Tastatur
            case "type": return open(c, "type", "/?tab=chat&act=type");     // Chat-Startbildschirm mit Tastatur
            case "tiles": return open(c, "tiles", "/?tab=tiles");
            case "open": return open(c, "open", "/");
            default: {
                Act a = act(id);
                // feste Frage: Chat-Startbildschirm, Jarvis antwortet dort
                if (a.id.equals(id) && a.ask != null) return open(c, id, "/?tab=chat&act=chatonly&ask=" + Uri.encode(a.ask));
                // Alle anderen (Zuhören, Meeting, Kamera, Fenster, Werkzeuge, Kacheln k_…): eigener Vollbild-Startbildschirm wie der Chat (HUD: SOLO)
                return open(c, id, "/?solo=" + id);
            }
        }
    }

    static PendingIntent open(Context c, String key, String path) {
        Intent i = new Intent(c, MainActivity.class).setAction(Intent.ACTION_VIEW)
                .setData(Uri.parse("jarvis-widget://" + key)) // eindeutig, damit sich die Knöpfe nicht überschreiben
                .putExtra("path", path).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return PendingIntent.getActivity(c, 100 + Math.abs(key.hashCode() % 1000), i, FLAGS);
    }

    private static PendingIntent recheck(Context c) {
        Intent i = new Intent(c, Leiste.class).setAction(ACTION_CHECK);
        return PendingIntent.getBroadcast(c, 20, i, FLAGS);
    }

    // ---------- Einstellungen ----------
    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("widgets", Context.MODE_PRIVATE);
    }

    static final int[] COLORS = {0xFF22D3EE, 0xFF60A5FA, 0xFF34D399, 0xFFA78BFA, 0xFFF472B6, 0xFFFB923C, 0xFFFBBF24, 0xFFE6FDFF};
    static final String[] COLOR_NAMES = {"Cyan", "Blau", "Grün", "Lila", "Pink", "Orange", "Gelb", "Weiß"};
    static final int[] ALPHAS = {255, 217, 153, 77, 0};
    static final String[] ALPHA_NAMES = {"Voll", "85 %", "60 %", "30 %", "Aus"};

    /* Farbthemen wie im HUD-Designer (gleiche ids): Akzent + Hintergrund-Verlauf. "hud" = wie im HUD eingestellt. */
    static final String[] THEMES = {"cyan", "nachtblau", "maroon", "wald", "petrol", "violett", "kupfer", "graphit"};
    static final String[] THEME_NAMES = {"Cyan", "Nachtblau", "Maroon-Rot", "Waldgrün", "Petrol", "Mitternachtsviolett", "Kupfer", "Graphit"};
    static final int[] THEME_ACCENTS = {0xFF22D3EE, 0xFF6B95FF, 0xFFE0566B, 0xFF4CC27A, 0xFF2CC4B5, 0xFFA283FF, 0xFFE8963F, 0xFFC8CED8};
    static final int[][] THEME_BG = {{0xFF0B2238, 0xFF050B14}, {0xFF000000, 0xFF0A1A4A}, {0xFF2A0A12, 0xFF0A0304}, {0xFF0F2A1A, 0xFF020705},
            {0xFF0A2E35, 0xFF01080A}, {0xFF1E1440, 0xFF05030C}, {0xFF2E1A0A, 0xFF0A0603}, {0xFF1D1F24, 0xFF070708}};
    static final int[] THEME_FILL = {R.drawable.w_fill, R.drawable.w_fill_nachtblau, R.drawable.w_fill_maroon, R.drawable.w_fill_wald,
            R.drawable.w_fill_petrol, R.drawable.w_fill_violett, R.drawable.w_fill_kupfer, R.drawable.w_fill_graphit};

    static final int[] STROKE_COLORS = {0xFF22D3EE, 0xFF60A5FA, 0xFF34D399, 0xFFA78BFA, 0xFFF472B6, 0xFFFB923C, 0xFFFBBF24, 0xFFE6FDFF,
            0xFF6B95FF, 0xFFE0566B, 0xFF4CC27A, 0xFF2CC4B5, 0xFFA283FF, 0xFFE8963F, 0xFFC8CED8};
    static final int[] STROKE_RES = {R.drawable.w_stroke_c0, R.drawable.w_stroke_c1, R.drawable.w_stroke_c2, R.drawable.w_stroke_c3,
            R.drawable.w_stroke_c4, R.drawable.w_stroke_c5, R.drawable.w_stroke_c6, R.drawable.w_stroke_c7, R.drawable.w_stroke_c8,
            R.drawable.w_stroke_c9, R.drawable.w_stroke_c10, R.drawable.w_stroke_c11, R.drawable.w_stroke_c12, R.drawable.w_stroke_c13,
            R.drawable.w_stroke_c14};
    /** Rand-Grafik in der naechstliegenden festen Farbe. */
    static int strokeRes(int col) {
        int best = 0; long bd = Long.MAX_VALUE;
        for (int i = 0; i < STROKE_COLORS.length; i++) {
            int o = STROKE_COLORS[i];
            long dr = Color.red(o) - Color.red(col), dg = Color.green(o) - Color.green(col), db = Color.blue(o) - Color.blue(col);
            long d = dr * dr + dg * dg + db * db;
            if (d < bd) { bd = d; best = i; }
        }
        return STROKE_RES[best];
    }

    static String themeSetting(Context c, int id) { return prefs(c).getString("w" + id + "_theme", "hud"); }
    static String hudTheme(Context c) {
        JSONObject t = data(c).optJSONObject("theme");
        return t == null ? "cyan" : t.optString("theme", "cyan");
    }
    /** Index in THEMES, das fuer dieses Widget gilt. */
    static int theme(Context c, int id) {
        String t = themeSetting(c, id);
        if ("hud".equals(t)) t = hudTheme(c);
        for (int i = 0; i < THEMES.length; i++) if (THEMES[i].equals(t)) return i;
        return 0;
    }
    /** Eigene Farbe hat Vorrang, sonst die Farbe des Themas. */
    static int accent(Context c, int id) {
        SharedPreferences p = prefs(c);
        return p.contains("w" + id + "_color") ? p.getInt("w" + id + "_color", COLORS[0]) : THEME_ACCENTS[theme(c, id)];
    }
    static int alpha(Context c, int id) { return prefs(c).getInt("w" + id + "_alpha", 240); }
    static boolean showTitle(Context c, int id) { return prefs(c).getBoolean("w" + id + "_title", true); }
    static boolean showBorder(Context c, int id) { return prefs(c).getBoolean("w" + id + "_border", true); }
    static int count(Context c, int id) { return prefs(c).getInt("w" + id + "_count", 4); }
    static String tap(Context c, int id) { return prefs(c).getString("w" + id + "_tap", "mic"); }

    // ---------- Challenge-Widget: eigene Einstellungen ----------
    /** Welche Challenge ("" = die erste, die noch offen ist). */
    static String chWahl(Context c, int id) { return prefs(c).getString("w" + id + "_ch_id", ""); }
    /** 0 = Schnell-Knöpfe und Geschafft, 1 = nur Geschafft, 2 = nur Schnell-Knöpfe, 3 = keine. */
    static int chBtns(Context c, int id) { return prefs(c).getInt("w" + id + "_ch_btns", 0); }
    /** Mengen der Schnell-Knöpfe: 0 = wie in der Challenge, sonst CH_MENGEN. */
    static int chMenge(Context c, int id) { return prefs(c).getInt("w" + id + "_ch_menge", 0); }
    /** Wie viele weitere Challenges darunter stehen (0 bis 4). */
    static int chMehr(Context c, int id) { return prefs(c).getInt("w" + id + "_ch_mehr", 2); }
    static boolean chSerie(Context c, int id) { return prefs(c).getBoolean("w" + id + "_ch_serie", true); }
    /** Weitere Challenge antippen: 0 = öffnen, 1 = als geschafft eintragen. */
    static int chRow(Context c, int id) { return prefs(c).getInt("w" + id + "_ch_row", 0); }
    /** Widget antippen: 0 = Fenster, 1 = Kachel groß, 2 = neu laden. */
    static int chTap(Context c, int id) { return prefs(c).getInt("w" + id + "_ch_tap", 0); }
    static final double[][] CH_MENGEN = {{}, {1, 5, 10}, {5, 10, 20}, {10, 25, 50}};

    /** Challenges aus den letzten Daten, für die Auswahl in den Einstellungen. */
    static java.util.List<JSONObject> chListe(JSONObject d) {
        java.util.List<JSONObject> l = new java.util.ArrayList<>();
        JSONArray a = d.optJSONArray("challenges");
        if (a != null) for (int i = 0; i < a.length(); i++) if (a.optJSONObject(i) != null) l.add(a.optJSONObject(i));
        return l;
    }

    // ---------- Minecraft-Widget: eigene Einstellungen ----------
    /** Knöpfe Start/Stopp/Neustart/Öffnen zeigen. */
    static boolean mcButtons(Context c, int id) { return prefs(c).getBoolean("w" + id + "_mc_btns", true); }
    /** Adresse: 0 = Java, 1 = Bedrock, 2 = beide, 3 = aus. */
    static int mcAdr(Context c, int id) { return prefs(c).getInt("w" + id + "_mc_adr", 0); }
    static boolean mcProxy(Context c, int id) { return prefs(c).getBoolean("w" + id + "_mc_proxy", true); }
    static boolean mcPlayers(Context c, int id) { return prefs(c).getBoolean("w" + id + "_mc_players", true); }
    /** Stopp/Neustart erst nach zweitem Tippen. */
    static boolean mcConfirm(Context c, int id) { return prefs(c).getBoolean("w" + id + "_mc_confirm", true); }
    /** Welches Netzwerk ("" = das erste). */
    static String mcNetz(Context c, int id) { return prefs(c).getString("w" + id + "_mc_netz", ""); }
    /** Widget antippen: 0 = Netzwerk-Fenster, 1 = Kachel groß, 2 = neu laden. */
    static int mcTap(Context c, int id) { return prefs(c).getInt("w" + id + "_mc_tap", 0); }
    /** Server-Zeile antippen: 0 = wie Widget, 1 = Server starten/stoppen. */
    static int mcRow(Context c, int id) { return prefs(c).getInt("w" + id + "_mc_row", 0); }
    /** Nur Server zeigen, die nicht laufen. */
    static boolean mcOnlyOff(Context c, int id) { return prefs(c).getBoolean("w" + id + "_mc_off", false); }
    /** Namen der Netzwerke aus den letzten Daten (für die Einstellungen). */
    static java.util.List<String> mcNetze(Context c) {
        java.util.List<String> l = new java.util.ArrayList<>();
        JSONArray a = data(c).optJSONArray("mc");
        if (a != null) for (int i = 0; i < a.length(); i++) if (a.optJSONObject(i) != null) l.add(a.optJSONObject(i).optString("name"));
        return l;
    }

    static String[] buttons(Context c, int id, String kind) {
        String def = BEFEHLE.equals(kind) ? DEF_BEFEHLE : DEF_LEISTE;
        return prefs(c).getString("w" + id + "_buttons", def).split(",");
    }

    /** Wie oft Daten neu geholt werden (Minuten, für alle Widgets). */
    static int interval(Context c) { return prefs(c).getInt("interval", 15); }

    // ---------- Verbindung und Daten ----------
    /** Vom Hintergrund-Dienst: Ergebnis der letzten Anfrage übernehmen (kein eigener Netzaufruf). */
    static void report(Context c, int state) {
        save(c, state);
        // Nur neu zeichnen, wenn sich etwas geändert hat (früher jede Minute alle Widgets). Alle 30 Min trotzdem (heute/morgen).
        long daten = prefs(c).getLong("data_t", 0), now = System.currentTimeMillis();
        if (state == bildState && daten == bildDaten && now - bildT < 30 * 60_000L && now >= bildT) return;
        draw(c);
    }

    private static volatile long geprueft, bildDaten = -1, bildT;
    private static volatile int bildState = -99;

    /** Liegt überhaupt ein Jarvis-Widget auf dem Startbildschirm? */
    static boolean vorhanden(Context c) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        for (Class<?> k : ALL) if (m.getAppWidgetIds(new ComponentName(c, k)).length > 0) return true;
        return false;
    }

    /** Aus dem 15-Minuten-Job (PushJob), statt updatePeriodMillis je Widget-Art. */
    static void auffrischen(Context c) {
        if (!vorhanden(c)) return;
        if (hasData(c)) {
            // Android verschiebt den Job um einige Minuten: etwas früher zählt auch, sonst fiele jeder zweite Lauf aus
            if (System.currentTimeMillis() - prefs(c).getLong("data_t", 0) >= (interval(c) - 5) * 60_000L) { fetch(c); draw(c); }
            return;
        }
        if (System.currentTimeMillis() - Pin.prefs(c).getLong("w_ok", 0) > 25 * 60_000L) { pruefen(c); draw(c); }
    }

    /** Vom Hintergrund-Dienst (jede Minute): Daten neu holen, wenn die eingestellte Zeit um ist. */
    static void tick(Context c) {
        if (!hasData(c)) return;
        if (System.currentTimeMillis() - prefs(c).getLong("data_t", 0) < interval(c) * 60_000L) return;
        fetch(c);
        draw(c);
    }

    /** 0 = verbunden, 1 = keine Verbindung, 2 = Anmeldung fehlt, 3 = nicht eingerichtet. */
    static int stateOf(Net.Result r) {
        if (r.code >= 200 && r.code < 300) return 0;
        if (r.code == 401 || r.code == 403 || (r.code >= 300 && r.code < 400)) return 2;
        return 1;
    }

    /** Gibt es ein Widget, das Daten vom Server braucht? */
    static boolean hasData(Context c) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        for (Class<?> k : new Class<?>[]{Wetter.class, Termine.class, Aufgaben.class, Server.class, Antwort.class, Amp.class, RootServer.class, Mc.class, Challenge.class})
            if (m.getAppWidgetIds(new ComponentName(c, k)).length > 0) return true;
        return false;
    }

    private static void fetch(Context c) {
        if (Pin.base(c).isEmpty()) { save(c, 3); return; }
        try {
            Net.Result r = Net.get(c, "/j/widget?events=5&tasks=5");
            int st = stateOf(r);
            save(c, st);
            if (st == 0 && r.body.startsWith("{"))
                prefs(c).edit().putString("data", r.body).putLong("data_t", System.currentTimeMillis()).apply();
        } catch (Exception e) {
            save(c, 1);
        }
    }

    /** Daten sofort holen (Einstellungen eines neuen Widgets). Nicht im Haupt-Thread. */
    static void laden(Context c) { fetch(c); }

    private static void check(Context c, BroadcastReceiver.PendingResult pr, boolean force) {
        Context app = c.getApplicationContext();
        new Thread(() -> {
            try {
                if (hasData(app) && (force || System.currentTimeMillis() - prefs(app).getLong("data_t", 0) > 60_000)) {
                    fetch(app);
                } else pruefen(app);
                draw(app);
            } finally {
                pr.finish();
            }
        }).start();
    }

    private static void pruefen(Context c) {
        int st;
        if (Pin.base(c).isEmpty()) st = 3;
        else {
            try { st = stateOf(Net.get(c, "/j/status")); } catch (Exception e) { st = 1; }
        }
        save(c, st);
    }

    private static void save(Context c, int st) {
        SharedPreferences p = Pin.prefs(c);
        long now = System.currentTimeMillis();
        if (p.getInt("w_state", -1) == st && (st != 0 || Math.abs(now - p.getLong("w_ok", 0)) < 55_000)) return;  // nichts Neues: nicht schreiben
        SharedPreferences.Editor e = p.edit().putInt("w_state", st);
        if (st == 0) e.putLong("w_ok", now);
        e.apply();
    }

    static JSONObject data(Context c) {
        try { return new JSONObject(prefs(c).getString("data", "{}")); } catch (Exception e) { return new JSONObject(); }
    }

    /** Nach Einrichtung/Anmeldung aufrufen, damit die Widgets sofort neu prüfen. */
    static void refresh(Context c) {
        if (vorhanden(c))
        c.sendBroadcast(new Intent(c, Leiste.class).setAction(ACTION_CHECK));
    }

    // ---------- Zeichnen ----------
    static void draw(Context c) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        SharedPreferences p = Pin.prefs(c);
        int st = p.getInt("w_state", -1);
        JSONObject d = data(c);
        bildState = st; bildDaten = prefs(c).getLong("data_t", 0); bildT = System.currentTimeMillis();
        for (Class<?> k : ALL) {
            for (int id : m.getAppWidgetIds(new ComponentName(c, k))) {
                try {
                    RemoteViews v = build(c, id, kindOf(c, id), st, d);
                    if (v != null) m.updateAppWidget(id, v);
                } catch (Exception ignored) {
                    // ein kaputtes Widget soll die anderen nicht aufhalten
                }
            }
        }
    }

    static String stateText(Context c, int st) {
        switch (st) {
            case 0: return "Verbunden";
            case 1:
                long ok = Pin.prefs(c).getLong("w_ok", 0);
                return "Keine Verbindung" + (ok > 0 ? " · zuletzt " + new SimpleDateFormat("HH:mm", Locale.GERMANY).format(new Date(ok)) : "");
            case 2: return "Bitte in der App anmelden";
            case 3: return "Nicht eingerichtet";
            default: return "Prüfe Verbindung …";
        }
    }

    static int stateColor(int st, int accent) {
        return st == 0 ? accent : st == 1 ? RED : st == 2 ? AMBER : MUTED;
    }

    private static void frame(RemoteViews v, Context c, int id) {
        int acc = accent(c, id);
        v.setImageViewResource(R.id.w_fill, THEME_FILL[theme(c, id)]);
        v.setInt(R.id.w_fill, "setImageAlpha", alpha(c, id));
        v.setViewVisibility(R.id.w_stroke, showBorder(c, id) ? View.VISIBLE : View.GONE);
        v.setImageViewResource(R.id.w_stroke, strokeRes(acc));  // fester Rand statt Farbfilter: manche Startbildschirme (Samsung) fuellten sonst die ganze Flaeche
        v.setInt(R.id.w_stroke, "setImageAlpha", 150);
    }

    private static void head(RemoteViews v, Context c, int id, String title, String sub) {
        boolean on = showTitle(c, id);
        v.setViewVisibility(R.id.w_head, on ? View.VISIBLE : View.GONE);
        v.setTextViewText(R.id.w_title, title);
        v.setTextColor(R.id.w_title, accent(c, id));
        v.setTextViewText(R.id.w_sub, sub == null ? "" : sub);
    }

    private static void button(RemoteViews v, Context c, int view, String act, int acc) {
        v.setImageViewResource(view, act(act).icon);
        v.setInt(view, "setColorFilter", acc);
        v.setContentDescription(view, actName(c, act));
        v.setOnClickPendingIntent(view, intentFor(c, act));
    }

    static RemoteViews build(Context c, int id, String kind, int st, JSONObject d) {
        String pkg = c.getPackageName();
        int acc = accent(c, id);
        RemoteViews v;
        switch (kind) {
            case KLEIN: {
                v = new RemoteViews(pkg, R.layout.widget_klein);
                frame(v, c, id);
                v.setInt(R.id.w_ring, "setColorFilter", stateColor(st, acc));
                v.setViewVisibility(R.id.w_label, showTitle(c, id) ? View.VISIBLE : View.GONE);
                v.setOnClickPendingIntent(R.id.w_click, intentFor(c, tap(c, id)));
                return v;
            }
            case LEISTE: {
                v = new RemoteViews(pkg, R.layout.widget_leiste);
                frame(v, c, id);
                v.setInt(R.id.w_ring, "setColorFilter", stateColor(st, acc));
                v.setViewVisibility(R.id.w_label, showTitle(c, id) ? View.VISIBLE : View.GONE);
                v.setTextViewText(R.id.w_status, stateText(c, st));
                v.setTextColor(R.id.w_status, st == 0 ? MUTED : stateColor(st, acc));
                v.setOnClickPendingIntent(R.id.w_ring, intentFor(c, "open"));
                v.setOnClickPendingIntent(R.id.w_info, recheck(c));
                String[] b = buttons(c, id, kind);
                int[] views = {R.id.w_b0, R.id.w_b1, R.id.w_b2, R.id.w_b3};
                for (int i = 0; i < views.length; i++) {
                    String a = i < b.length ? b[i].trim() : "";
                    if (a.isEmpty() || "none".equals(a)) { v.setViewVisibility(views[i], View.GONE); continue; }
                    v.setViewVisibility(views[i], View.VISIBLE);
                    button(v, c, views[i], a, acc);
                }
                return v;
            }
            case BEFEHLE: {
                // Design B "Kern + Befehle"; ist das Widget nur eine Zeile hoch, die flache Leiste.
                // Knöpfe werden je nach Größe eingesetzt: größer ziehen = mehr Knöpfe (bis MAX_BEFEHLE).
                android.os.Bundle o = AppWidgetManager.getInstance(c).getAppWidgetOptions(id);
                int h = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 0), w = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 0);
                boolean flat = h > 0 && h < 100;
                v = new RemoteViews(pkg, flat ? R.layout.widget_befehle_flach : R.layout.widget_befehle);
                frame(v, c, id);
                java.util.List<String> list = new java.util.ArrayList<>();
                for (String x : buttons(c, id, kind)) { x = x.trim(); if (!x.isEmpty() && !"none".equals(x)) list.add(x); }
                int[] g = grid(w, h, flat, list.size());
                int cols = g[0], n = Math.min(list.size(), g[0] * g[1]);
                boolean labels = showTitle(c, id);
                v.removeAllViews(R.id.w_grid);
                if (flat) {
                    for (int i = 0; i < n; i++) v.addView(R.id.w_grid, cell(c, pkg, R.layout.widget_befehle_fknopf, list.get(i), acc, labels));
                } else {
                    for (int r = 0; r * cols < n; r++) {
                        RemoteViews row = new RemoteViews(pkg, R.layout.widget_befehle_zeile);
                        for (int k = 0; k < cols; k++) {
                            int i = r * cols + k;
                            row.addView(R.id.w_row, i < n ? cell(c, pkg, R.layout.widget_befehle_knopf, list.get(i), acc, true)
                                    : new RemoteViews(pkg, R.layout.widget_befehle_leer));
                        }
                        v.addView(R.id.w_grid, row);
                    }
                    // Kern links: Farbe = Verbindung, Tipp = eingestellte Aktion (Standard: Sprechen)
                    v.setInt(R.id.w_ring, "setColorFilter", stateColor(st, acc));
                    v.setViewVisibility(R.id.w_label, labels ? View.VISIBLE : View.GONE);
                    v.setTextViewText(R.id.w_status, st == 0 ? "● verbunden" : stateText(c, st));
                    v.setTextColor(R.id.w_status, st < 0 ? MUTED : stateColor(st, acc));
                    v.setOnClickPendingIntent(R.id.w_core, intentFor(c, tap(c, id)));
                }
                return v;
            }
            case WETTER: {
                v = new RemoteViews(pkg, R.layout.widget_wetter);
                frame(v, c, id);
                JSONObject w = d.optJSONObject("weather");
                head(v, c, id, "WETTER", w == null ? "" : w.optString("place"));
                if (w == null) {
                    v.setTextViewText(R.id.w_icon, "·");
                    v.setTextViewText(R.id.w_temp, "–");
                    v.setTextViewText(R.id.w_desc, st == 0 || d.length() > 0 ? "Kein Standort bekannt" : stateText(c, st));
                    v.setTextViewText(R.id.w_more, "Standort im HUD freigeben (Wetter-Kachel)");
                } else {
                    v.setTextViewText(R.id.w_icon, w.optString("icon", "·"));
                    v.setTextViewText(R.id.w_temp, w.optInt("temp") + "°");
                    String nc = w.optString("nowcast", "");  // Regen-Vorhersage vom WeatherNow-Server
                    v.setTextViewText(R.id.w_desc, w.optString("desc") + (nc.isEmpty() || "null".equals(nc) ? "" : " · " + nc));
                    StringBuilder more = new StringBuilder();
                    if (!w.isNull("min") && !w.isNull("max")) more.append(w.optInt("min")).append("° / ").append(w.optInt("max")).append("°");
                    if (!w.isNull("rain")) more.append(more.length() > 0 ? " · " : "").append("Regen ").append(w.optInt("rain")).append(" %");
                    more.append(more.length() > 0 ? " · " : "").append("gefühlt ").append(w.optInt("feel")).append("°");
                    v.setTextViewText(R.id.w_more, more.toString());
                }
                v.setTextColor(R.id.w_temp, TEXT);
                v.setOnClickPendingIntent(R.id.w_click, intentFor(c, "tiles"));
                return v;
            }
            case TERMINE: {
                v = new RemoteViews(pkg, R.layout.widget_termine);
                frame(v, c, id);
                JSONArray ev = d.optJSONArray("events");
                head(v, c, id, "TERMINE", ev == null ? "" : ev.length() == 0 ? "" : null);
                rows(v, c, id, ev, true, st, d);
                v.setOnClickPendingIntent(R.id.w_click, open(c, "termine", "/?ask=" + Uri.encode("Was steht in den nächsten Tagen an?")));
                return v;
            }
            case AUFGABEN: {
                v = new RemoteViews(pkg, R.layout.widget_aufgaben);
                frame(v, c, id);
                JSONArray t = d.optJSONArray("tasks");
                int open = d.optInt("tasks_open", t == null ? 0 : t.length());
                head(v, c, id, "AUFGABEN", open > 0 ? open + " offen" : "");
                rows(v, c, id, t, false, st, d);
                v.setOnClickPendingIntent(R.id.w_click, intentFor(c, "mem"));
                return v;
            }
            case SERVER: {
                v = new RemoteViews(pkg, R.layout.widget_server);
                frame(v, c, id);
                JSONObject s = d.optJSONObject("server");
                head(v, c, id, "SERVER", stateText(c, st));
                v.setTextColor(R.id.w_sub, st == 0 ? MUTED : stateColor(st, acc));
                int[][] bars = {{R.id.w_s0p, R.id.w_s0v}, {R.id.w_s1p, R.id.w_s1v}, {R.id.w_s2p, R.id.w_s2v}};
                String[] keys = {"cpu", "ram", "disk"};
                for (int i = 0; i < 3; i++) {
                    int val = s == null ? 0 : s.optInt(keys[i]);
                    v.setProgressBar(bars[i][0], 100, val, false);
                    v.setTextViewText(bars[i][1], s == null ? "–" : val + " %");
                    if (Build.VERSION.SDK_INT >= 31) {
                        int col = val >= 90 ? RED : val >= 75 ? AMBER : acc;
                        v.setColorStateList(bars[i][0], "setProgressTintList", ColorStateList.valueOf(col));
                    }
                }
                v.setOnClickPendingIntent(R.id.w_click, recheck(c));
                return v;
            }
            case AMP:
            case ROOTSRV: {
                // AMP-Instanzen bzw. eigene Root-Server: je Zeile Punkt (grün/rot) + Name · Zustand
                boolean amp = AMP.equals(kind);
                v = new RemoteViews(pkg, R.layout.widget_aufgaben);
                frame(v, c, id);
                JSONArray l = d.optJSONArray(amp ? "amp" : "rootserver");
                int on = 0;
                if (l != null) for (int i = 0; i < l.length(); i++) if (l.optJSONObject(i) != null && l.optJSONObject(i).optBoolean("ok")) on++;
                head(v, c, id, amp ? "AMP" : "ROOT-SERVER", l == null || l.length() == 0 ? "" : on + "/" + l.length() + (amp ? " laufen" : " online"));
                int n = Math.min(count(c, id), ROWS.length), shown = 0;
                for (int i = 0; i < ROWS.length; i++) {
                    JSONObject o = l == null || i >= l.length() || i >= n ? null : l.optJSONObject(i);
                    if (o == null) { v.setViewVisibility(ROWS[i][0], View.GONE); continue; }
                    v.setViewVisibility(ROWS[i][0], View.VISIBLE);
                    boolean ok = o.optBoolean("ok");
                    v.setTextViewText(ROWS[i][1], "● " + o.optString("name"));
                    v.setTextColor(ROWS[i][1], ok ? acc : RED);
                    v.setTextViewText(ROWS[i][2], o.optString("txt"));
                    shown++;
                }
                String empty = "";
                if (shown == 0) {
                    if (d.length() == 0) empty = stateText(c, st);
                    else if (l == null) empty = amp ? "AMP-Steuerung nicht eingerichtet (Einstellungen → Alle Geräte)" : "Noch kein Root-Server eingetragen";
                    else empty = amp ? "Keine Instanzen" : "Noch kein Root-Server eingetragen";
                }
                v.setViewVisibility(R.id.w_empty, empty.isEmpty() ? View.GONE : View.VISIBLE);
                v.setTextViewText(R.id.w_empty, empty);
                v.setOnClickPendingIntent(R.id.w_click, open(c, amp ? "w_amp" : "w_rootsrv", "/?run=" + (amp ? "amp" : "rootsrv")));
                return v;
            }
            case MC: return buildMc(c, id, st, d, acc);
            case CHALLENGE: return buildChallenge(c, id, st, d, acc);
            case ANTWORT: {
                v = new RemoteViews(pkg, R.layout.widget_antwort);
                frame(v, c, id);
                JSONObject l = d.optJSONObject("last");
                String when = "";
                if (l != null && l.optDouble("ts", 0) > 0)
                    when = new SimpleDateFormat("dd.MM. HH:mm", Locale.GERMANY).format(new Date((long) (l.optDouble("ts") * 1000)));
                head(v, c, id, "JARVIS", when);
                if (l == null) {
                    v.setTextViewText(R.id.w_q, "");
                    v.setTextViewText(R.id.w_a, st == 0 || d.length() > 0 ? "Noch keine Antwort. Tippen Sie auf das Mikrofon." : stateText(c, st));
                } else {
                    String q = l.optString("question");
                    v.setTextViewText(R.id.w_q, q.isEmpty() ? "" : "„" + q + "“");
                    v.setTextViewText(R.id.w_a, l.optString("answer"));
                }
                button(v, c, R.id.w_b0, "type", acc);
                button(v, c, R.id.w_b1, "mic", acc);
                v.setOnClickPendingIntent(R.id.w_click, intentFor(c, "hist"));
                return v;
            }
            default:
                return null;
        }
    }

    /**
     * Wie viele Knöpfe passen: {Spalten, Zeilen}. Größe in dp aus den Widget-Optionen (0 = unbekannt → wie bisher 2 Spalten, 3 Zeilen).
     * Breite Knöpfe brauchen ca. 100 dp Breite und 46 dp Höhe, flache ca. 62 dp Breite.
     */
    static int[] grid(int w, int h, boolean flat, int want) {
        if (flat) return new int[]{Math.max(1, Math.min(MAX_BEFEHLE, w > 0 ? (w - 8) / 62 : 5)), 1};
        int cols = w > 0 ? Math.max(1, Math.min(4, (w - 20 - 96) / 100)) : 2;
        int rows = h > 0 ? Math.max(1, Math.min(6, (h - 20) / 46)) : 3;
        // wenige Knöpfe: lieber 2 Spalten als eine lange Zeile
        if (want > 0 && want <= cols * (rows - 1) && cols > 2) cols = Math.max(2, (int) Math.ceil(want / (double) rows));
        return new int[]{cols, rows};
    }

    private static RemoteViews cell(Context c, String pkg, int layout, String a, int acc, boolean label) {
        RemoteViews b = new RemoteViews(pkg, layout);
        b.setImageViewResource(R.id.w_ci, act(a).icon);
        b.setInt(R.id.w_ci, "setColorFilter", acc);
        b.setTextViewText(R.id.w_ct, actName(c, a));
        b.setViewVisibility(R.id.w_ct, label ? View.VISIBLE : View.GONE);
        b.setContentDescription(R.id.w_cell, actName(c, a));
        b.setOnClickPendingIntent(R.id.w_cell, intentFor(c, a));
        return b;
    }

    private static final int[][] MROWS = {{R.id.w_m0, R.id.w_m0a, R.id.w_m0b}, {R.id.w_m1, R.id.w_m1a, R.id.w_m1b}, {R.id.w_m2, R.id.w_m2a, R.id.w_m2b},
            {R.id.w_m3, R.id.w_m3a, R.id.w_m3b}, {R.id.w_m4, R.id.w_m4a, R.id.w_m4b}, {R.id.w_m5, R.id.w_m5a, R.id.w_m5b}};

    private static final int[][] CROWS = {{R.id.w_c0, R.id.w_c0a, R.id.w_c0b}, {R.id.w_c1, R.id.w_c1a, R.id.w_c1b}, {R.id.w_c2, R.id.w_c2a, R.id.w_c2b}, {R.id.w_c3, R.id.w_c3a, R.id.w_c3b}};
    private static final int[] CBTN = {R.id.w_cb0, R.id.w_cb1, R.id.w_cb2};
    private static final int GREEN = Color.parseColor("#4BE39A");

    private static boolean chLos(JSONObject o) { return "laeuft".equals(o.optString("zustand")) && !o.optBoolean("frei"); }

    private static String chZahl(double v) {
        return v == Math.rint(v) ? String.valueOf((long) v) : String.format(Locale.GERMANY, "%.2f", v).replaceAll("0+$", "");
    }

    /** Challenge: Fortschritt von heute, Serie, Knöpfe zum Eintragen ohne App, weitere Challenges darunter. */
    static RemoteViews buildChallenge(Context c, int id, int st, JSONObject d, int acc) {
        RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget_challenge);
        frame(v, c, id);
        java.util.List<JSONObject> l = chListe(d);
        String want = chWahl(c, id);
        JSONObject n = null;
        for (JSONObject o : l) if (o.optString("id").equals(want)) n = o;
        if (n == null) for (JSONObject o : l) if (n == null && chLos(o) && !o.optBoolean("fertig")) n = o;
        if (n == null && !l.isEmpty()) n = l.get(0);
        int zu = 0, da = 0;
        for (JSONObject o : l) if (chLos(o) && "mind".equals(o.optString("richtung"))) { zu++; if (o.optBoolean("fertig")) da++; }
        head(v, c, id, "CHALLENGES", st != 0 && st != -1 ? stateText(c, st) : zu == 0 ? "" : da + " von " + zu);
        v.setViewVisibility(R.id.w_cmain, n == null ? View.GONE : View.VISIBLE);
        v.setViewVisibility(R.id.w_cbar, View.GONE);
        if (n != null) {
            String cid = n.optString("id");
            boolean fertig = n.optBoolean("fertig"), los = chLos(n), hoechst = "hoechst".equals(n.optString("richtung"));
            v.setTextViewText(R.id.w_cs, n.optString("symbol"));
            v.setTextViewText(R.id.w_cn, n.optString("name"));
            v.setTextViewText(R.id.w_ct1, n.optString("text"));
            v.setTextColor(R.id.w_ct1, fertig ? GREEN : TEXT);
            String s = chSerie(c, id) && n.optInt("serie") > 1 ? "Serie " + n.optString("serie_text") : "";
            String m = fertig ? n.optString("naechst") : "";
            v.setTextViewText(R.id.w_ct2, s + (s.isEmpty() || m.isEmpty() ? "" : " · ") + m);
            v.setViewVisibility(R.id.w_ct2, s.isEmpty() && m.isEmpty() ? View.GONE : View.VISIBLE);
            v.setProgressBar(R.id.w_cp, 100, n.optInt("prozent"), false);
            if (Build.VERSION.SDK_INT >= 31) v.setColorStateList(R.id.w_cp, "setProgressTintList", ColorStateList.valueOf(fertig ? GREEN : acc));
            int art = chBtns(c, id);
            boolean haken = "haken".equals(n.optString("art")), schnell = los && !haken && (art == 0 || art == 2), gut = los && !fertig && !hoechst && (art == 0 || art == 1);
            double[] w = CH_MENGEN[Math.max(0, Math.min(CH_MENGEN.length - 1, chMenge(c, id)))];
            JSONArray eigen = n.optJSONArray("schnell");
            for (int i = 0; i < CBTN.length; i++) {
                double menge = !schnell ? 0 : w.length > 0 ? w[i] : eigen == null ? 0 : eigen.optDouble(i, 0);
                v.setViewVisibility(CBTN[i], menge > 0 ? View.VISIBLE : View.GONE);
                if (menge <= 0) continue;
                v.setTextViewText(CBTN[i], "+" + chZahl(menge));
                v.setContentDescription(CBTN[i], chZahl(menge) + " " + n.optString("einheit") + " eintragen");
                v.setOnClickPendingIntent(CBTN[i], chIntent(c, id, i, cid, menge));
            }
            v.setViewVisibility(R.id.w_cb3, gut ? View.VISIBLE : View.GONE);
            v.setTextColor(R.id.w_cb3, acc);
            v.setOnClickPendingIntent(R.id.w_cb3, chIntent(c, id, 3, cid, 0));
            v.setViewVisibility(R.id.w_cbar, schnell || gut ? View.VISIBLE : View.GONE);
        }
        int max = chMehr(c, id), k = 0;
        for (JSONObject o : l) {
            if (o == n || k >= max || k >= CROWS.length || !chLos(o)) continue;
            boolean fertig = o.optBoolean("fertig");
            v.setViewVisibility(CROWS[k][0], View.VISIBLE);
            v.setTextViewText(CROWS[k][1], o.optString("symbol") + " " + o.optString("name"));
            v.setTextViewText(CROWS[k][2], o.optString("text"));
            v.setTextColor(CROWS[k][2], fertig ? GREEN : MUTED);
            if (chRow(c, id) == 1 && !fertig && "mind".equals(o.optString("richtung"))) v.setOnClickPendingIntent(CROWS[k][0], chIntent(c, id, 10 + k, o.optString("id"), 0));
            else v.setOnClickPendingIntent(CROWS[k][0], open(c, "w_chwin", "/?run=challenges"));
            k++;
        }
        for (; k < CROWS.length; k++) v.setViewVisibility(CROWS[k][0], View.GONE);
        String empty = n != null ? "" : d.length() == 0 ? stateText(c, st) : !d.has("challenges") ? "Der Jarvis-Server braucht zuerst ein Update." : "Noch keine Challenge. Antippen und eine anlegen.";
        v.setViewVisibility(R.id.w_empty, empty.isEmpty() ? View.GONE : View.VISIBLE);
        v.setTextViewText(R.id.w_empty, empty);
        int tap = chTap(c, id);
        v.setOnClickPendingIntent(R.id.w_click, tap == 1 ? open(c, "w_chk", "/?solo=k_challenges") : tap == 2 ? recheck(c) : open(c, "w_chwin", "/?run=challenges"));
        return v;
    }

    /** menge 0 = „Geschafft“. Der Platz (Knopf oder Zeile) macht den Intent eindeutig. */
    private static PendingIntent chIntent(Context c, int id, int platz, String cid, double menge) {
        Intent i = new Intent(c, ChAction.class).setAction("de.devsven.jarvis.CHALLENGE")
                .setData(Uri.parse("jarvis-challenge://" + id + "/" + platz)).putExtra("cid", cid).putExtra("menge", menge);
        return PendingIntent.getBroadcast(c, 9000, i, FLAGS);
    }

    /** Knopf im Challenge-Widget: POST /j/challenges/aktion im Hintergrund, Ergebnis als kurze Meldung. */
    public static class ChAction extends BroadcastReceiver {
        @Override
        public void onReceive(Context c, Intent i) {
            Context app = c.getApplicationContext();
            String cid = i.getStringExtra("cid");
            double menge = i.getDoubleExtra("menge", 0);
            if (cid == null) return;
            PendingResult pr = goAsync();
            new Thread(() -> {
                String msg;
                try {
                    JSONObject b = new JSONObject().put("aktion", "eintragen").put("id", cid);
                    if (menge > 0) b.put("menge", menge); else b.put("fertig", true);
                    Net.Result r = Net.json(app, "/j/challenges/aktion", b.toString(), 8000);
                    JSONObject j = r.body != null && r.body.startsWith("{") ? new JSONObject(r.body) : new JSONObject();
                    if (r.code == 400 && j.has("detail")) msg = j.optString("detail");
                    else {
                        int st = stateOf(r);
                        save(app, st);
                        msg = st == 2 ? "Bitte in der Jarvis-App anmelden." : st != 0 ? "Jarvis antwortet nicht (Fehler " + r.code + ")." : j.optString("msg", "Eingetragen.");
                        if (st == 0) fetch(app);
                    }
                } catch (Exception e) {
                    save(app, 1);
                    msg = "Keine Verbindung, nicht eingetragen.";
                }
                final String m = msg;
                new android.os.Handler(android.os.Looper.getMainLooper()).post(() ->
                        android.widget.Toast.makeText(app, m, android.widget.Toast.LENGTH_LONG).show());
                draw(app);
                pr.finish();
            }).start();
        }
    }

    /** Minecraft-Netzwerk: Kopf (Name, x/y an, Spieler), Adresse, Fortschritt, Knöpfe, Server-Zeilen. */
    static RemoteViews buildMc(Context c, int id, int st, JSONObject d, int acc) {
        RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget_mc);
        frame(v, c, id);
        JSONArray l = d.optJSONArray("mc");
        JSONObject n = null;
        String want = mcNetz(c, id);
        if (l != null) for (int i = 0; i < l.length(); i++) {
            JSONObject o = l.optJSONObject(i);
            if (o != null && (n == null && want.isEmpty() || o.optString("name").equals(want))) n = o;
        }
        if (n == null && l != null && l.length() > 0) n = l.optJSONObject(0);
        String netz = n == null ? "" : n.optString("name");
        boolean pl = mcPlayers(c, id);
        head(v, c, id, n == null ? "MINECRAFT" : netz.toUpperCase(Locale.GERMANY),
                n == null ? "" : n.optInt("an") + "/" + n.optInt("gesamt") + " an" + (pl ? " · " + n.optInt("spieler") + " Spieler" : ""));
        if (n != null) v.setTextColor(R.id.w_sub, n.optBoolean("ok") ? MUTED : RED);
        // Adresse
        int am = mcAdr(c, id);
        String adr = n == null ? "" : am == 0 ? n.optString("adresse") : am == 1 ? n.optString("bedrock_adresse")
                : am == 2 ? (n.optString("adresse") + (n.optString("bedrock_adresse").isEmpty() ? "" : "\nBedrock " + n.optString("bedrock_adresse"))) : "";
        v.setViewVisibility(R.id.w_adr, adr.isEmpty() ? View.GONE : View.VISIBLE);
        v.setTextViewText(R.id.w_adr, adr);
        // Fortschritt (Anlegen, Starten …)
        JSONObject job = d.optJSONObject("mc_job");
        String jt = job == null ? "" : "⏳ " + job.optString("titel") + " · " + job.optInt("prozent") + " %";
        v.setViewVisibility(R.id.w_job, jt.isEmpty() ? View.GONE : View.VISIBLE);
        v.setTextViewText(R.id.w_job, jt);
        // Knöpfe
        boolean btn = mcButtons(c, id) && n != null;
        v.setViewVisibility(R.id.w_mbar, btn ? View.VISIBLE : View.GONE);
        if (btn) {
            int[] b = {R.id.w_mb0, R.id.w_mb1, R.id.w_mb2};
            String[] a = {"start", "stop", "neustart"};
            for (int i = 0; i < 3; i++) {
                v.setOnClickPendingIntent(b[i], mcIntent(c, id, a[i], netz, ""));
                v.setTextColor(b[i], i == 0 ? acc : TEXT);
            }
            v.setOnClickPendingIntent(R.id.w_mb3, open(c, "w_mcwin", "/?run=mcn"));
        }
        // Server-Zeilen
        JSONArray sv = n == null ? null : n.optJSONArray("server");
        java.util.List<JSONObject> rows = new java.util.ArrayList<>();
        if (sv != null) for (int i = 0; i < sv.length(); i++) {
            JSONObject o = sv.optJSONObject(i);
            if (o == null) continue;
            if (!mcProxy(c, id) && "proxy".equals(o.optString("rolle"))) continue;
            if (mcOnlyOff(c, id) && o.optBoolean("ok")) continue;
            rows.add(o);
        }
        int max = Math.min(count(c, id) + 1, MROWS.length);
        for (int i = 0; i < MROWS.length; i++) {
            JSONObject o = i < rows.size() && i < max ? rows.get(i) : null;
            if (o == null) { v.setViewVisibility(MROWS[i][0], View.GONE); continue; }
            v.setViewVisibility(MROWS[i][0], View.VISIBLE);
            boolean ok = o.optBoolean("ok");
            v.setTextViewText(MROWS[i][1], "● " + o.optString("name"));
            v.setTextColor(MROWS[i][1], ok ? acc : RED);
            String r = o.optString("rolle"), role = "proxy".equals(r) ? "Proxy" : "hub".equals(r) ? "Hub" : "Spiel";
            v.setTextViewText(MROWS[i][2], role + (pl && !o.isNull("spieler") ? " · " + o.optInt("spieler") : "") + (ok ? "" : " · aus"));
            if (mcRow(c, id) == 1) v.setOnClickPendingIntent(MROWS[i][0], mcIntent(c, id, ok ? "server_stop" : "server_start", netz, o.optString("name")));
        }
        String empty = "";
        if (n == null) {
            if (d.length() == 0) empty = stateText(c, st);
            else if (d.has("mc_err")) empty = d.optString("mc_err");
            else empty = "Noch kein Minecraft-Netzwerk. Anlegen geht auf devsven.de unter Netzwerk.";
        } else if (rows.isEmpty()) empty = mcOnlyOff(c, id) ? "Alle Server laufen." : "Keine Server.";
        v.setViewVisibility(R.id.w_empty, empty.isEmpty() ? View.GONE : View.VISIBLE);
        v.setTextViewText(R.id.w_empty, empty);
        int tap = mcTap(c, id);
        v.setOnClickPendingIntent(R.id.w_click, tap == 1 ? open(c, "w_mck", "/?solo=k_mcn") : tap == 2 ? recheck(c) : open(c, "w_mcwin", "/?run=mcn"));
        return v;
    }

    static PendingIntent mcIntent(Context c, int id, String aktion, String netz, String server) {
        Intent i = new Intent(c, McAction.class).setAction("de.devsven.jarvis.MC")
                .setData(Uri.parse("jarvis-mc://" + id + "/" + aktion + "/" + Uri.encode(server)))
                .putExtra("id", id).putExtra("aktion", aktion).putExtra("netz", netz).putExtra("server", server);
        return PendingIntent.getBroadcast(c, 2000 + Math.abs((id + aktion + server).hashCode() % 5000), i, FLAGS);
    }

    private static void mcArm(Context app, int id, String key) {
        prefs(app).edit().putString("w" + id + "_mc_arm", key).putLong("w" + id + "_mc_arm_t", System.currentTimeMillis()).apply();
    }

    /** Knopf im Minecraft-Widget: POST /j/amp/mcnetz im Hintergrund, Ergebnis als kurze Meldung, danach neu laden. */
    public static class McAction extends BroadcastReceiver {
        @Override
        public void onReceive(Context c, Intent i) {
            Context app = c.getApplicationContext();
            int id = i.getIntExtra("id", 0);
            String a = i.getStringExtra("aktion"), netz = i.getStringExtra("netz"), server = i.getStringExtra("server");
            if (a == null) return;
            String key = a + "|" + server;
            boolean risky = a.endsWith("stop") || a.endsWith("neustart");
            SharedPreferences p = prefs(app);
            // Zweites Tippen = Ja. Merker "?key": der Server hat gefragt (Spieler online), nur dann geht ok mit. Merker key: eigene Nachfrage (Einstellung).
            String arm = System.currentTimeMillis() - p.getLong("w" + id + "_mc_arm_t", 0) < 15000 ? p.getString("w" + id + "_mc_arm", "") : "";
            final boolean ja = risky && arm.equals("?" + key);
            if (ja || (risky && arm.equals(key))) p.edit().remove("w" + id + "_mc_arm").apply();
            else if (risky && mcConfirm(app, id)) {
                mcArm(app, id, key);
                String wer = server == null || server.isEmpty() ? "Netzwerk" : server;
                android.widget.Toast.makeText(app, "Nochmal tippen: " + wer + (a.endsWith("stop") ? " stoppen" : " neu starten"),
                        android.widget.Toast.LENGTH_SHORT).show();
                return;
            }
            android.widget.Toast.makeText(app, "Minecraft: " + (a.endsWith("start") ? "starte" : a.endsWith("stop") ? "stoppe" : "starte neu") + " …",
                    android.widget.Toast.LENGTH_SHORT).show();
            PendingResult pr = goAsync();
            new Thread(() -> {
                String msg;
                try {
                    JSONObject body = new JSONObject().put("aktion", a).put("netz", netz == null ? "" : netz);
                    if (server != null && !server.isEmpty()) body.put("server", server);
                    if (ja) body.put("ok", true);
                    Net.Result r = Net.json(app, "/j/amp/mcnetz", body.toString(), 20000);
                    int st = stateOf(r);
                    save(app, st);
                    if (st != 0) msg = st == 2 ? "Bitte in der Jarvis-App anmelden." : "Jarvis antwortet nicht (Fehler " + r.code + ").";
                    else {
                        JSONObject j = new JSONObject(r.body);
                        if (j.has("frage")) {
                            mcArm(app, id, "?" + key);
                            msg = j.optString("frage") + " Nochmal tippen = ja.";
                        } else msg = j.has("fehler") ? j.optString("fehler") : j.optString("meldung", "Erledigt.");
                    }
                } catch (Exception e) {
                    save(app, 1);
                    msg = "Keine Verbindung zum Jarvis-Server.";
                }
                final String m = msg;
                new android.os.Handler(android.os.Looper.getMainLooper()).post(() ->
                        android.widget.Toast.makeText(app, m, android.widget.Toast.LENGTH_LONG).show());
                try { Thread.sleep(4000); } catch (InterruptedException ignored) {}
                fetch(app);
                draw(app);
                pr.finish();
            }).start();
        }
    }

    private static final int[][] ROWS = {{R.id.w_r0, R.id.w_r0a, R.id.w_r0b}, {R.id.w_r1, R.id.w_r1a, R.id.w_r1b},
            {R.id.w_r2, R.id.w_r2a, R.id.w_r2b}, {R.id.w_r3, R.id.w_r3a, R.id.w_r3b}, {R.id.w_r4, R.id.w_r4a, R.id.w_r4b}};

    private static void rows(RemoteViews v, Context c, int id, JSONArray list, boolean events, int st, JSONObject d) {
        int n = Math.min(count(c, id), ROWS.length), shown = 0, acc = accent(c, id);
        for (int i = 0; i < ROWS.length; i++) {
            JSONObject o = list == null || i >= list.length() || i >= n ? null : list.optJSONObject(i);
            if (o == null) { v.setViewVisibility(ROWS[i][0], View.GONE); continue; }
            v.setViewVisibility(ROWS[i][0], View.VISIBLE);
            v.setTextColor(ROWS[i][1], acc);
            if (events) {
                v.setTextViewText(ROWS[i][1], when(o.optString("start"), o.optBoolean("allday")));
                v.setTextViewText(ROWS[i][2], o.optString("title"));
            } else {
                double due = o.optDouble("due", 0);
                v.setTextViewText(ROWS[i][1], due > 0 ? due((long) (due * 1000)) : "•");
                v.setTextViewText(ROWS[i][2], o.optString("text"));
            }
            shown++;
        }
        String empty = "";
        if (shown == 0) {
            if (d.length() == 0) empty = stateText(c, st);
            else empty = events ? "Keine Termine in den nächsten 7 Tagen" : "Keine offenen Aufgaben";
        }
        v.setViewVisibility(R.id.w_empty, empty.isEmpty() ? View.GONE : View.VISIBLE);
        v.setTextViewText(R.id.w_empty, empty);
    }

    private static final String[] WD = {"Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"};

    static String when(String iso, boolean allday) {
        try {
            OffsetDateTime t = OffsetDateTime.parse(iso).atZoneSameInstant(ZoneId.systemDefault()).toOffsetDateTime();
            LocalDate day = t.toLocalDate(), today = LocalDate.now();
            String d = day.equals(today) ? "Heute" : day.equals(today.plusDays(1)) ? "Morgen"
                    : WD[day.getDayOfWeek().getValue() - 1] + " " + day.getDayOfMonth() + "." + day.getMonthValue() + ".";
            return allday ? d : d + " " + String.format(Locale.GERMANY, "%02d:%02d", t.getHour(), t.getMinute());
        } catch (Exception e) {
            return iso.length() >= 16 ? iso.substring(11, 16) : iso;
        }
    }

    static String due(long ms) {
        LocalDate day = new Date(ms).toInstant().atZone(ZoneId.systemDefault()).toLocalDate(), today = LocalDate.now();
        if (day.isBefore(today)) return "Überfällig";
        if (day.equals(today)) return "Heute";
        if (day.equals(today.plusDays(1))) return "Morgen";
        return WD[day.getDayOfWeek().getValue() - 1] + " " + day.getDayOfMonth() + "." + day.getMonthValue() + ".";
    }

    /** Eigener Befehl („Licht aus“): im Hintergrund an Jarvis, Antwort als Mitteilung. App bleibt zu. */
    public static class Command extends BroadcastReceiver {
        @Override
        public void onReceive(Context c, Intent i) {
            String id = i.getStringExtra("cmd");
            if (id == null) return;
            String text = prefs(c).getString(id + "_text", "").trim();
            Context app = c.getApplicationContext();
            if (text.isEmpty()) {
                android.widget.Toast.makeText(app, "Noch kein Satz hinterlegt: Widget lange drücken → Einstellungen",
                        android.widget.Toast.LENGTH_LONG).show();
                return;
            }
            PendingResult pr = goAsync();
            android.widget.Toast.makeText(app, "Jarvis: " + text, android.widget.Toast.LENGTH_SHORT).show();
            new Thread(() -> {
                String ans;
                try {
                    JSONArray msgs = new JSONArray().put(new JSONObject().put("role", "user").put("content", text));
                    Net.Result r = Net.json(app, "/j/chat", new JSONObject().put("messages", msgs).toString(), 60000);
                    int st = stateOf(r);
                    save(app, st);
                    if (st == 2) ans = "Bitte in der Jarvis-App anmelden.";
                    else if (st != 0) ans = "Jarvis antwortet gerade nicht (Fehler " + r.code + ").";
                    else {
                        JSONObject j = new JSONObject(r.body);
                        String show = j.optString("display", "");
                        ans = !show.isEmpty() ? show : j.optString("text", "");
                        if (ans.isEmpty()) ans = "Gerade ist keine KI erreichbar.";
                        else prefs(app).edit().putString("data", data(app).put("last", new JSONObject()
                                .put("question", text).put("answer", ans).put("ts", System.currentTimeMillis() / 1000.0)).toString()).apply();
                    }
                } catch (Exception e) {
                    save(app, 1);
                    ans = "Keine Verbindung zum Jarvis-Server.";
                }
                notify(app, text, ans);
                draw(app);
                pr.finish();
            }).start();
        }

        private static void notify(Context c, String q, String a) {
            android.app.NotificationManager nm = c.getSystemService(android.app.NotificationManager.class);
            nm.createNotificationChannel(new android.app.NotificationChannel("jarvis", "Jarvis", android.app.NotificationManager.IMPORTANCE_HIGH));
            PendingIntent open = PendingIntent.getActivity(c, 3, new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), FLAGS);
            nm.notify(7700 + Math.abs(q.hashCode() % 100), new android.app.Notification.Builder(c, "jarvis")
                    .setSmallIcon(R.drawable.ic_stat_jarvis)
                    .setContentTitle(q)
                    .setContentText(a)
                    .setStyle(new android.app.Notification.BigTextStyle().bigText(a))
                    .setContentIntent(open)
                    .setAutoCancel(true)
                    .build());
        }
    }
}
