package de.devsven.jarvis.helfer;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInstaller;
import android.os.Build;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;

/** Neue Version selbst laden und installieren. Android nimmt nur eine APK mit demselben Schlüssel an. */
public final class Update extends BroadcastReceiver {
    private static final String NUR = "https://github.com/Kirakodo/Jarvis_AMP/releases/download/";
    private static final long PAUSE_MS = 12 * 3600_000L;
    private static volatile boolean laeuft;

    static boolean neuer(String neu, String alt) {
        List<Integer> a = zahlen(neu), b = zahlen(alt);
        for (int i = 0; i < Math.max(a.size(), b.size()); i++) {
            int x = i < a.size() ? a.get(i) : 0, y = i < b.size() ? b.get(i) : 0;
            if (x != y) return x > y;
        }
        return false;
    }

    private static List<Integer> zahlen(String v) {
        List<Integer> l = new ArrayList<>();
        for (String t : v.replaceAll("[^0-9.].*$", "").split("\\.")) if (t.matches("[0-9]{1,8}")) l.add(Integer.parseInt(t));
        return l;
    }

    static void pruefen(final Context c, final String version, final String url, boolean jetzt) {
        if (laeuft || !url.startsWith(NUR) || !neuer(version, Handy.version(c))) return;
        SharedPreferences p = Dienst.prefs(c);
        if (!jetzt && System.currentTimeMillis() - p.getLong("update_t", 0) < PAUSE_MS) return;
        p.edit().putLong("update_t", System.currentTimeMillis()).apply();
        laeuft = true;
        new Thread(() -> {
            try {
                Dienst.LOG.zeile("Neue Version " + version + " wird geladen");
                installieren(c, url);
            } catch (Exception e) {
                Dienst.LOG.zeile("Update ging nicht: " + Kern.kurz(e));
            } finally {
                laeuft = false;
            }
        }, "helfer-update").start();
    }

    private static void installieren(Context c, String url) throws Exception {
        PackageInstaller pi = c.getPackageManager().getPackageInstaller();
        for (PackageInstaller.SessionInfo s : pi.getMySessions()) pi.abandonSession(s.getSessionId());
        PackageInstaller.SessionParams sp = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        sp.setAppPackageName(c.getPackageName());
        if (Build.VERSION.SDK_INT >= 31) sp.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
        int id = pi.createSession(sp);
        try (PackageInstaller.Session s = pi.openSession(id)) {
            HttpURLConnection h = (HttpURLConnection) new URL(url).openConnection();
            h.setConnectTimeout(20_000);
            h.setReadTimeout(60_000);
            h.setRequestProperty("User-Agent", "Mozilla/5.0");
            try (InputStream i = h.getInputStream(); OutputStream o = s.openWrite("helfer.apk", 0, -1)) {
                byte[] b = new byte[1 << 16];
                int n;
                while ((n = i.read(b)) > 0) o.write(b, 0, n);
                s.fsync(o);
            } finally {
                h.disconnect();
            }
            Intent antwort = new Intent(c, Update.class).setAction("de.devsven.jarvis.helfer.UPDATE");
            int fl = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
            s.commit(PendingIntent.getBroadcast(c, id, antwort, fl).getIntentSender());
        } catch (Exception e) {
            pi.abandonSession(id);
            throw e;
        }
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onReceive(Context c, Intent i) {
        int st = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        if (st == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent frage = i.getParcelableExtra(Intent.EXTRA_INTENT);
            Dienst.LOG.zeile("Update ist geladen. Bitte hier am Handy „Aktualisieren“ tippen");
            if (frage != null) {
                try {
                    c.startActivity(frage.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                } catch (Exception e) {
                    Dienst.LOG.zeile("Abfrage ließ sich nicht öffnen: " + Kern.kurz(e));
                }
            }
        } else if (st != PackageInstaller.STATUS_SUCCESS) {
            Dienst.LOG.zeile("Update ging nicht: " + i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE));
        }
    }
}
