package de.devsven.jarvis;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.graphics.drawable.Icon;
import android.net.Uri;
import android.os.Build;

import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * App-Update direkt in der App: neue jarvis.apk laden und über den Android-Paket-Installer
 * über die laufende App installieren. Kein Browser, kein Downloads-Ordner, kein Antippen der Datei.
 *
 * Android fragt beim allerersten Mal, ob Jarvis Apps installieren darf („Unbekannte Apps installieren“),
 * danach nur noch „Aktualisieren?“. Ab Android 12 geht es meist ganz ohne Rückfrage, sobald Jarvis sich
 * einmal selbst installiert hat (Jarvis ist dann „Installationsquelle“ der App).
 * Android lässt nur eine APK mit demselben Schlüssel zu: eine fremde Datei kann Jarvis nicht ersetzen.
 */
final class Updater {
    private Updater() {}

    static final String APK_URL = "https://github.com/Kirakodo/Jarvis_AMP/releases/download/android-app/jarvis.apk";

    /** Eigene App je Gerät: Handy jarvis.apk, Echo Spot jarvis_echo.apk, Rabbit R1 jarvis_r1.apk (jarvis.apk nur Handy). */
    static String apkUrl(Context c) {
        String g = Geraet.art(c);
        if ("spot".equals(g)) return APK_URL.replace("jarvis.apk", "jarvis_echo.apk");
        if ("r1".equals(g)) return APK_URL.replace("jarvis.apk", "jarvis_r1.apk");
        return APK_URL;
    }
    static final int NID = 4713;
    private static final String ACT_INSTALL = "de.devsven.jarvis.UPD_INSTALL";
    private static final String ACT_STATUS = "de.devsven.jarvis.UPD_STATUS";

    // Zustand fürs HUD (updateState): idle | laden | installieren | bestaetigen | fertig | fehler | aktuell
    private static volatile String state = "idle";
    private static volatile int pct = 0;
    private static volatile String msg = "";
    private static volatile String ver = "";
    private static volatile Thread worker;
    // Offene Android-Abfrage „Aktualisieren?“: zum erneuten Zeigen, falls sie weggewischt wurde
    private static volatile Intent confirm;
    private static volatile long confirmAt;
    private static final long CONFIRM_MAX_MS = 10 * 60_000L;

    static boolean auto(Context c) { return Pin.prefs(c).getBoolean("autoUpdate", true); }

    static void setAuto(Context c, boolean on) { Pin.prefs(c).edit().putBoolean("autoUpdate", on).apply(); }

    static String stateJson(Context c) {
        // Abfrage kam nie zurück (z. B. Handy gesperrt, Dialog verschwunden): nicht ewig „bestätigen“ zeigen
        if ("bestaetigen".equals(state) && System.currentTimeMillis() - confirmAt > CONFIRM_MAX_MS) {
            confirm = null;
            set("idle", 0, "");
        }
        try {
            return new JSONObject().put("state", state).put("pct", pct).put("msg", msg).put("version", ver)
                    .put("auto", auto(c)).put("allowed", allowed(c)).toString();
        } catch (Exception e) {
            return "{}";
        }
    }

    /** Darf Jarvis Apps installieren? (Android-Einstellung „Unbekannte Apps installieren“) */
    static boolean allowed(Context c) {
        try { return c.getPackageManager().canRequestPackageInstalls(); } catch (Exception e) { return false; }
    }

    static boolean busy() {
        Thread t = worker;
        return t != null && t.isAlive();
    }

    /** Im Hintergrund laden und installieren (läuft nur einmal gleichzeitig). */
    static synchronized void start(Context ctx, String url, String version, boolean background) {
        if (busy()) return;
        // Wartet schon auf das Ja: Abfrage wieder zeigen statt alles neu zu laden
        Intent ci = confirm;
        MainActivity a = MainActivity.current.get();
        if ("bestaetigen".equals(state) && ci != null && !background) {
            try {
                Intent again = new Intent(ci).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                if (a != null) a.runOnUiThread(() -> { try { a.startActivity(again); } catch (Exception ignored) {} });
                else ctx.startActivity(again);
                confirmAt = System.currentTimeMillis();
                return;
            } catch (Exception ignored) {
                confirm = null;  // Abfrage abgelaufen: neu laden + installieren
            }
        }
        Context c = ctx.getApplicationContext();
        worker = new Thread(() -> run(c, url, version, background), "jarvis-update");
        worker.start();
    }

    /** Laden + Installieren, blockierend (z. B. im PushJob). Gibt true zurück, wenn die Installation angestoßen wurde. */
    private static final Object RUN_LOCK = new Object();
    private static volatile boolean running;
    private static volatile int sessionRetries;

    /**
     * Update von selbst (Push, Hintergrund-Job). Android beendet die App beim Installieren ohne Hinweis (Sven 26.12.: „startet kurz und
     * geht dann wieder aus“). Ist Jarvis offen, bleibt es deshalb liegen, und der Hintergrund-Job holt es nach.
     */
    static void vonSelbst(Context ctx, String url, String version, boolean blocking) {
        Context c = ctx.getApplicationContext();
        if (stoert(c)) { aufheben(c, version); return; }
        Pin.prefs(c).edit().remove("updWartet").apply();
        if (blocking) { run(c, url, version, true, true); return; }
        synchronized (Updater.class) {
            if (busy()) return;
            worker = new Thread(() -> run(c, url, version, true, true), "jarvis-update");
            worker.start();
        }
    }

    /** Echo Spot/R1 zeigen Jarvis immer und öffnen es nach dem Update von selbst wieder: dort nie warten. */
    private static boolean stoert(Context c) { return MainActivity.inBenutzung() && !Diagnose.jarvisGeraet(c); }

    /** Wartet diese Version noch, weil Jarvis offen war? */
    static boolean wartet(Context c, String version) { return version.equals(Pin.prefs(c).getString("updWartet", "")); }

    private static void aufheben(Context c, String version) { Pin.prefs(c).edit().putString("updWartet", version).apply(); }

    static boolean run(Context c, String url, String version, boolean background) { return run(c, url, version, background, false); }

    private static boolean run(Context c, String url, String version, boolean background, boolean vonSelbst) {
        // Nur ein Lauf gleichzeitig (Push-Auftrag und Knopf in der App liefen sonst parallel: "Session files in use")
        synchronized (RUN_LOCK) {
            if (running) return false;
            running = true;
        }
        try {
            return runOnce(c, url, version, background, vonSelbst);
        } finally {
            running = false;
        }
    }

    /** Alte, nicht beendete Installations-Sitzungen dieser App abbrechen. */
    static void abandonOld(Context c) {
        try {
            PackageInstaller pi = c.getPackageManager().getPackageInstaller();
            for (PackageInstaller.SessionInfo si : pi.getMySessions()) {
                try { pi.abandonSession(si.getSessionId()); } catch (Exception ignored) { }
            }
        } catch (Exception ignored) { }
    }

    private static boolean runOnce(Context c, String url, String version, boolean background, boolean vonSelbst) {
        ver = version == null ? "" : version;
        String u = url == null || !url.startsWith("https://") ? apkUrl(c) : url;
        File dir = new File(c.getCacheDir(), "update");
        File[] old = dir.listFiles();
        if (old != null) for (File f : old) f.delete();
        File apk = new File(dir, "jarvis-" + System.currentTimeMillis() + ".apk");
        try {
            set("laden", 0, "Lade App-Update …");
            notifyProgress(c, background);
            download(c, u, apk, background);

            // Nur installieren, wenn es wirklich Jarvis und neuer ist
            PackageManager pm = c.getPackageManager();
            PackageInfo neu = pm.getPackageArchiveInfo(apk.getPath(), 0);
            PackageInfo alt = pm.getPackageInfo(c.getPackageName(), 0);
            if (neu == null || !c.getPackageName().equals(neu.packageName)) throw new Exception("Die geladene Datei ist keine Jarvis-App.");
            if (neu.versionName != null) ver = neu.versionName;
            if (code(neu) <= code(alt)) {
                set("aktuell", 100, "Jarvis ist schon aktuell (" + alt.versionName + ").");
                cancel(c);
                apk.delete();
                return false;
            }

            if (vonSelbst && stoert(c)) {  // während des Ladens geöffnet
                aufheben(c, version);
                set("idle", 0, "");
                cancel(c);
                apk.delete();
                return false;
            }

            set("installieren", 100, "Installiere " + ver + " …");
            notifyProgress(c, background);
            install(c, apk);
            Pin.prefs(c).edit().putString("updTried", ver).apply();
            return true;
        } catch (Exception e) {
            String m = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
            set("fehler", 0, "Update ging nicht: " + m);
            notifyFailed(c, m);
            return false;
        }
    }

    @SuppressWarnings("deprecation")
    private static long code(PackageInfo p) {
        return Build.VERSION.SDK_INT >= 28 ? p.getLongVersionCode() : p.versionCode;
    }

    private static void set(String s, int p, String m) {
        if (!"bestaetigen".equals(s)) confirm = null;
        state = s; pct = p; msg = m;
    }

    private static void download(Context c, String url, File out, boolean background) throws Exception {
        File dir = out.getParentFile();
        if (dir != null && !dir.exists()) dir.mkdirs();
        HttpURLConnection h = null;
        // GitHub leitet auf einen anderen Rechner um: Umleitungen selbst folgen (nur https)
        for (int hop = 0; hop < 6; hop++) {
            h = (HttpURLConnection) new URL(url).openConnection();
            h.setInstanceFollowRedirects(false);
            h.setConnectTimeout(20000);
            h.setReadTimeout(30000);
            h.setRequestProperty("User-Agent", "Jarvis-App");
            int code = h.getResponseCode();
            if (code >= 300 && code < 400) {
                String loc = h.getHeaderField("Location");
                h.disconnect();
                if (loc == null || !loc.startsWith("https://")) throw new Exception("Umleitung ohne https");
                url = loc;
                continue;
            }
            if (code != 200) throw new Exception("Download-Fehler " + code);
            break;
        }
        if (h == null) throw new Exception("zu viele Umleitungen");
        long total = h.getContentLengthLong(), done = 0, lastNote = 0;
        try (InputStream in = h.getInputStream(); OutputStream os = new FileOutputStream(out)) {
            byte[] buf = new byte[64 * 1024];
            int n;
            while ((n = in.read(buf)) > 0) {
                if (Thread.currentThread().isInterrupted()) throw new Exception("abgebrochen");
                os.write(buf, 0, n);
                done += n;
                if (total > 0) pct = (int) (done * 100 / total);
                long now = System.currentTimeMillis();
                if (now - lastNote > 700) { lastNote = now; notifyProgress(c, background); }
            }
        } finally {
            h.disconnect();
        }
        if (total > 0 && done != total) throw new Exception("Download unvollständig");
    }

    private static void install(Context c, File apk) throws Exception {
        PackageInstaller pi = c.getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams p = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        p.setAppPackageName(c.getPackageName());
        p.setSize(apk.length());
        if (Build.VERSION.SDK_INT >= 31) p.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
        if (Build.VERSION.SDK_INT >= 33) p.setPackageSource(PackageInstaller.PACKAGE_SOURCE_DOWNLOADED_FILE);
        abandonOld(c);  // hängende Sitzung vom letzten Versuch blockiert sonst die Dateien
        int id = pi.createSession(p);
        try (PackageInstaller.Session s = pi.openSession(id)) {
            try (InputStream in = new FileInputStream(apk); OutputStream os = s.openWrite("jarvis.apk", 0, apk.length())) {
                byte[] buf = new byte[64 * 1024];
                int n;
                while ((n = in.read(buf)) > 0) os.write(buf, 0, n);
                s.fsync(os);
            }
            Intent i = new Intent(c, Status.class).setAction(ACT_STATUS).putExtra("ver", ver);
            int fl = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
            s.commit(PendingIntent.getBroadcast(c, id, i, fl).getIntentSender());
        } catch (Exception e) {
            try { pi.abandonSession(id); } catch (Exception ignored) {}
            throw e;
        }
    }

    /** Antippen = in der App laden und installieren. */
    static PendingIntent installIntent(Context c, String v) {
        return PendingIntent.getBroadcast(c, NID + 5, new Intent(c, Status.class).setAction(ACT_INSTALL).putExtra("ver", v),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    // ---------- Benachrichtigungen ----------

    private static Notification.Builder base(Context c) {
        Push.channels(c);
        return new Notification.Builder(c, "p_update")
                .setSmallIcon(R.drawable.ic_stat_jarvis)
                .setColor(Push.ACCENT)
                .setSubText("Jarvis")
                .setCategory(Notification.CATEGORY_PROGRESS);
    }

    private static void notifyProgress(Context c, boolean background) {
        try {
            boolean inst = "installieren".equals(state);
            c.getSystemService(NotificationManager.class).notify(NID, base(c)
                    .setContentTitle(inst ? "App-Update wird installiert" : "App-Update wird geladen")
                    .setContentText(ver.isEmpty() ? msg : "Version " + ver)
                    .setProgress(100, pct, inst || pct <= 0)
                    .setOngoing(true)
                    .setOnlyAlertOnce(true)
                    .setLocalOnly(true)
                    .build());
        } catch (Exception ignored) {}
    }

    static void cancel(Context c) {
        try { c.getSystemService(NotificationManager.class).cancel(NID); } catch (Exception ignored) {}
    }

    /** Download/Installation ging nicht: Hinweis mit „Nochmal“ und „Im Browser laden“. */
    private static void notifyFailed(Context c, String why) {
        try {
            PendingIntent again = PendingIntent.getBroadcast(c, NID + 1, new Intent(c, Status.class).setAction(ACT_INSTALL),
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            PendingIntent web = PendingIntent.getActivity(c, NID + 2, new Intent(Intent.ACTION_VIEW, Uri.parse(apkUrl(c))).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            c.getSystemService(NotificationManager.class).notify(NID, base(c)
                    .setCategory(Notification.CATEGORY_STATUS)
                    .setContentTitle("App-Update ging nicht")
                    .setContentText(why)
                    .setStyle(new Notification.BigTextStyle().bigText(why))
                    .setAutoCancel(true)
                    .setContentIntent(again)
                    .addAction(new Notification.Action.Builder(Icon.createWithResource(c, R.drawable.w_refresh), "Nochmal", again).build())
                    .addAction(new Notification.Action.Builder(Icon.createWithResource(c, R.drawable.w_open), "Im Browser", web).build())
                    .build());
        } catch (Exception ignored) {}
    }

    /** Android braucht ein Ja vom Nutzer: Bestätigung gleich zeigen (App offen) oder als Benachrichtigung zum Antippen. */
    private static void askUser(Context c, Intent confirm, String v) {
        set("bestaetigen", 100, "Bitte Installation bestätigen.");
        confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        Updater.confirm = confirm;
        confirmAt = System.currentTimeMillis();
        // App offen: Abfrage aus der Activity heraus öffnen. Aus dem Empfänger (Application-Context) verhindert
        // Android das ab Android 14 oft still (kein Fehler, kein Dialog). Die Benachrichtigung bleibt als Rückfall.
        MainActivity a = MainActivity.current.get();
        if (MainActivity.visible && a != null && !a.isFinishing()) {
            a.runOnUiThread(() -> { try { a.startActivity(confirm); } catch (Exception ignored) {} });
        }
        try {
            PendingIntent pi = PendingIntent.getActivity(c, NID + 3, confirm, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            c.getSystemService(NotificationManager.class).notify(NID, base(c)
                    .setCategory(Notification.CATEGORY_STATUS)
                    .setContentTitle("App-Update " + v + " bereit")
                    .setContentText("Tippen zum Installieren.")
                    .setAutoCancel(true)
                    .setContentIntent(pi)
                    .addAction(new Notification.Action.Builder(Icon.createWithResource(c, R.drawable.w_open), "Installieren", pi).build())
                    .build());
        } catch (Exception ignored) {}
    }

    /** Nach dem Update (App wurde ersetzt): kurze Meldung „Jarvis ist jetzt auf X“. */
    static void updated(Context c) {
        set("fertig", 100, "Aktualisiert.");
        try {
            new File(new File(c.getCacheDir(), "update"), "jarvis.apk").delete();
            Intent open = new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            PendingIntent pi = PendingIntent.getActivity(c, NID + 4, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            c.getSystemService(NotificationManager.class).notify(NID, base(c)
                    .setCategory(Notification.CATEGORY_STATUS)
                    .setContentTitle("Jarvis aktualisiert")
                    .setContentText("Jetzt Version " + BuildConfigLite.version(c) + ". Tippen öffnet Jarvis.")
                    .setAutoCancel(true)
                    .setTimeoutAfter(6 * 3600_000L)
                    .setContentIntent(pi)
                    .build());
        } catch (Exception ignored) {}
    }

    /** Antwort des Paket-Installers und „Nochmal“/„Installieren“ aus Benachrichtigungen. */
    public static class Status extends BroadcastReceiver {
        @Override
        public void onReceive(Context c, Intent i) {
            if (i == null) return;
            if (ACT_INSTALL.equals(i.getAction())) {
                start(c, apkUrl(c), i.getStringExtra("ver"), true);
                return;
            }
            int st = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
            String v = i.getStringExtra("ver");
            if (v == null) v = "";
            switch (st) {
                case PackageInstaller.STATUS_PENDING_USER_ACTION: {
                    Intent confirm = i.getParcelableExtra(Intent.EXTRA_INTENT);
                    if (confirm != null) askUser(c, confirm, v);
                    break;
                }
                case PackageInstaller.STATUS_SUCCESS:
                    updated(c);  // meist kommt das nicht mehr an, weil die App ersetzt wird; dann macht es BootReceiver
                    break;
                case PackageInstaller.STATUS_FAILURE_ABORTED:
                    set("idle", 0, "Abgebrochen.");
                    cancel(c);
                    Pin.prefs(c).edit().remove("updTried").apply();
                    break;
                default: {
                    String m = i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE);
                    if (st == PackageInstaller.STATUS_FAILURE_CONFLICT || st == PackageInstaller.STATUS_FAILURE_INCOMPATIBLE)
                        m = "Die neue App passt nicht zur installierten (anderer Schlüssel?). " + (m == null ? "" : m);
                    else if (st == PackageInstaller.STATUS_FAILURE_STORAGE)
                        m = "Zu wenig Speicher.";
                    if (m != null && m.contains("Session files in use") && sessionRetries < 2) {
                        // Selbst beheben: alte Sitzungen abbrechen und kurz danach nochmal installieren
                        sessionRetries++;
                        abandonOld(c);
                        set("laden", 0, "Installation hing, versuche es nochmal …");
                        final Context ac = c.getApplicationContext();
                        new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(() -> start(ac, apkUrl(ac), ver, true), 3000);
                        break;
                    }
                    sessionRetries = 0;
                    set("fehler", 0, "Update ging nicht: " + (m == null ? "Fehler " + st : m));
                    notifyFailed(c, m == null ? "Fehler " + st : m);
                }
            }
        }
    }
}
