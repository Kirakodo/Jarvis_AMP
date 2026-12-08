package de.devsven.jarvis;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.widget.RemoteViews;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * Startbildschirm-Widgets. Klein: Jarvis-Kern (tippen = sprechen). Leiste: Kern, Zustand und Knöpfe.
 * Der Kern zeigt die Verbindung wie im HUD: Cyan = verbunden, Rot = keine Verbindung, Gelb = Anmeldung fehlt.
 */
public final class Widgets {
    private Widgets() {}

    static final String ACTION_CHECK = "de.devsven.jarvis.WIDGET_CHECK";
    private static final int CYAN = Color.parseColor("#22D3EE"), RED = Color.parseColor("#F87171"),
            AMBER = Color.parseColor("#FBBF24"), MUTED = Color.parseColor("#7FA9C0");

    /** Klein, 1x1. */
    public static class Klein extends AppWidgetProvider {
        @Override public void onUpdate(Context c, AppWidgetManager m, int[] ids) { draw(c); check(c, goAsync()); }
        @Override public void onReceive(Context c, Intent i) {
            super.onReceive(c, i);
            if (ACTION_CHECK.equals(i.getAction())) check(c, goAsync());
        }
    }

    /** Breit, 4x1. */
    public static class Leiste extends AppWidgetProvider {
        @Override public void onUpdate(Context c, AppWidgetManager m, int[] ids) { draw(c); check(c, goAsync()); }
        @Override public void onReceive(Context c, Intent i) {
            super.onReceive(c, i);
            if (ACTION_CHECK.equals(i.getAction())) check(c, goAsync());
        }
    }

    /** Vom Hintergrund-Dienst: Ergebnis der letzten Anfrage übernehmen (kein eigener Netzaufruf). */
    static void report(Context c, int state) {
        save(c, state);
        draw(c);
    }

    /** 0 = verbunden, 1 = keine Verbindung, 2 = Anmeldung fehlt, 3 = nicht eingerichtet. */
    static int stateOf(Net.Result r) {
        if (r.code >= 200 && r.code < 300) return 0;
        if (r.code == 401 || r.code == 403 || (r.code >= 300 && r.code < 400)) return 2;
        return 1;
    }

    private static void check(Context c, android.content.BroadcastReceiver.PendingResult pr) {
        Context app = c.getApplicationContext();
        new Thread(() -> {
            try {
                int st;
                if (Pin.base(app).isEmpty()) st = 3;
                else {
                    try { st = stateOf(Net.get(app, "/j/status")); } catch (Exception e) { st = 1; }
                }
                save(app, st);
                draw(app);
            } finally {
                pr.finish();
            }
        }).start();
    }

    private static void save(Context c, int st) {
        SharedPreferences.Editor e = Pin.prefs(c).edit().putInt("w_state", st);
        if (st == 0) e.putLong("w_ok", System.currentTimeMillis());
        e.apply();
    }

    static void draw(Context c) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        SharedPreferences p = Pin.prefs(c);
        int st = p.getInt("w_state", -1);
        int color = st == 0 ? CYAN : st == 1 ? RED : st == 2 ? AMBER : MUTED;
        String text;
        switch (st) {
            case 0: text = "Verbunden"; break;
            case 1:
                long ok = p.getLong("w_ok", 0);
                text = "Keine Verbindung" + (ok > 0 ? " · zuletzt " + new SimpleDateFormat("HH:mm", Locale.GERMANY).format(new Date(ok)) : "");
                break;
            case 2: text = "Bitte in der App anmelden"; break;
            case 3: text = "Nicht eingerichtet"; break;
            default: text = "Prüfe Verbindung …";
        }

        int[] small = m.getAppWidgetIds(new ComponentName(c, Klein.class));
        if (small.length > 0) {
            RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget_klein);
            v.setInt(R.id.w_ring, "setColorFilter", color);
            v.setOnClickPendingIntent(R.id.w_root, speak(c));
            m.updateAppWidget(small, v);
        }
        int[] wide = m.getAppWidgetIds(new ComponentName(c, Leiste.class));
        if (wide.length > 0) {
            RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget_leiste);
            v.setInt(R.id.w_ring, "setColorFilter", color);
            v.setTextViewText(R.id.w_status, text);
            v.setTextColor(R.id.w_status, st == 0 ? MUTED : color);
            v.setOnClickPendingIntent(R.id.w_ring, open(c, 10, "/"));
            v.setOnClickPendingIntent(R.id.w_info, recheck(c));
            v.setOnClickPendingIntent(R.id.w_mic, speak(c));
            v.setOnClickPendingIntent(R.id.w_keys, open(c, 11, "/?tab=chat&act=type"));
            v.setOnClickPendingIntent(R.id.w_ear, open(c, 12, "/?tab=chat&act=listen"));
            v.setOnClickPendingIntent(R.id.w_grid, open(c, 13, "/?tab=tiles"));
            m.updateAppWidget(wide, v);
        }
    }

    private static final int FLAGS = PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE;

    private static PendingIntent speak(Context c) {
        Intent i = new Intent(c, MainActivity.class).setAction(Intent.ACTION_ASSIST)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return PendingIntent.getActivity(c, 1, i, FLAGS);
    }

    private static PendingIntent open(Context c, int code, String path) {
        Intent i = new Intent(c, MainActivity.class).setAction(Intent.ACTION_VIEW)
                .setData(Uri.parse("jarvis-widget://" + code)) // eindeutig, damit sich die Knöpfe nicht überschreiben
                .putExtra("path", path).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return PendingIntent.getActivity(c, code, i, FLAGS);
    }

    private static PendingIntent recheck(Context c) {
        Intent i = new Intent(c, Leiste.class).setAction(ACTION_CHECK);
        return PendingIntent.getBroadcast(c, 20, i, FLAGS);
    }

    /** Nach Einrichtung/Anmeldung aufrufen, damit die Widgets sofort neu prüfen. */
    static void refresh(Context c) {
        c.sendBroadcast(new Intent(c, Klein.class).setAction(ACTION_CHECK));
        c.sendBroadcast(new Intent(c, Leiste.class).setAction(ACTION_CHECK));
    }
}
