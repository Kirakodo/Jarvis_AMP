package de.devsven.jarvis;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.drawable.Icon;
import android.net.Uri;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Unsichtbar im Hintergrund, auch wenn die App zu ist und „Im Hintergrund“ aus ist: Android startet diesen Job
 * etwa alle 15 Minuten (sobald Netz da ist, auch nach einem Neustart). Er holt neue Jarvis-Benachrichtigungen
 * vom eigenen Server und prüft, ob es eine neue App-Version gibt. Keine dauerhafte Benachrichtigung nötig.
 * Läuft der Hintergrund-Dienst (Long-Poll, sofortige Zustellung), tut der Job nur die Update-Prüfung.
 */
public class PushJob extends JobService {
    private static final int JOB_ID = 4711;
    private volatile Thread worker;

    /** Job einplanen (idempotent). */
    static void schedule(Context c) {
        if (Pin.base(c).isEmpty() || Pin.prefs(c).getString("device", "").isEmpty()) return;
        JobScheduler js = c.getSystemService(JobScheduler.class);
        if (js == null || js.getPendingJob(JOB_ID) != null) return;
        try {
            js.schedule(new JobInfo.Builder(JOB_ID, new ComponentName(c, PushJob.class))
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setPeriodic(15 * 60_000L, 5 * 60_000L)
                    .setPersisted(true)
                    .build());
        } catch (Exception ignored) {}
    }

    @Override
    public boolean onStartJob(JobParameters params) {
        if (Pin.prefs(this).getBoolean("quit", false)) return false;  // per „Beenden“ ganz aus
        worker = new Thread(() -> {
            try { check(getApplicationContext(), !Push.running()); } catch (Exception ignored) {}
            jobFinished(params, false);
        }, "jarvis-push-job");
        worker.start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        if (worker != null) worker.interrupt();
        return true;
    }

    /** Neue Meldungen abholen (ohne Warten) und App-Update prüfen. */
    static void check(Context c, boolean fetch) throws Exception {
        if (fetch) {
            long since = Pin.prefs(c).getLong("pushLast", -1);
            Net.Result r = Net.get(c, "/j/push/wait?wait=0&since=" + since, 20000);
            if (r.code == 200) {
                JSONObject j = new JSONObject(r.body);
                JSONArray items = j.optJSONArray("items");
                long last = j.optLong("last", since);
                if (items != null) for (int i = 0; i < items.length(); i++) {
                    JSONObject it = items.getJSONObject(i);
                    try { Push.show(c, it); } catch (Exception ignored) {}
                    last = Math.max(last, it.optLong("id", last));
                }
                Pin.prefs(c).edit().putLong("pushLast", last).apply();
            }
        }
        // App-Update: einmal je Version melden (auch wenn der Server die Meldung schon geschickt hat, nicht doppelt)
        String have = BuildConfigLite.version(c);
        Net.Result u = Net.get(c, "/j/app/latest?have=" + Uri.encode(have) + "&geraet=" + Uri.encode(Geraet.art(c)), 20000);
        if (u.code != 200) return;
        JSONObject j = new JSONObject(u.body);
        String v = j.optString("version", "");
        if (!j.optBoolean("available", false) || v.isEmpty()) return;
        if (!j.optBoolean("notify", true) && !Updater.auto(c)) return;  // Update-Meldungen aus und kein Auto-Update
        if (v.equals(Pin.prefs(c).getString("updNotified", ""))) return;
        Pin.prefs(c).edit().putString("updNotified", v).apply();
        offer(c, j.optString("url", ""), v, true);
    }

    /** Neue Version: automatisch laden + installieren (Standard) oder Hinweis „Tippen installiert“. */
    static void offer(Context c, String url, String v, boolean blocking) {
        if (Updater.auto(c)) {
            if (blocking) Updater.run(c, url, v, true);   // im Job: warten, sonst beendet Android den Prozess zu früh
            else Updater.start(c, url, v, true);
            return;
        }
        Push.channels(c);
        PendingIntent inst = Updater.installIntent(c, v);
        c.getSystemService(NotificationManager.class).notify(Updater.NID, new Notification.Builder(c, "p_update")
                .setSmallIcon(R.drawable.ic_stat_jarvis)
                .setColor(Push.ACCENT)
                .setContentTitle("App-Update " + v)
                .setContentText("Neue Jarvis-App ist da. Tippen installiert sie.")
                .setSubText("Jarvis")
                .setAutoCancel(true)
                .setContentIntent(inst)
                .setCategory(Notification.CATEGORY_STATUS)
                .addAction(new Notification.Action.Builder(Icon.createWithResource(c, R.drawable.w_open), "Installieren", inst).build())
                .build());
    }
}
