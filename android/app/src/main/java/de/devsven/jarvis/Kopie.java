package de.devsven.jarvis;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;

import javax.net.ssl.HttpsURLConnection;

/**
 * Kopie der Oberfläche auf dem Handy: Jarvis geht damit auch auf, wenn der Server beim Öffnen nicht erreichbar ist (die KI auf dem Handy
 * antwortet dann trotzdem). Nur die leere Seite, keine Daten. Wird nach jedem Laden aufgefrischt, wenn sich etwas geändert hat.
 */
final class Kopie {
    static final String FRAGE = "/?app=1&leise=1&offline=1";
    private static volatile boolean laeuft;

    private static File datei(Context c) { return new File(c.getNoBackupFilesDir(), "oberflaeche.html"); }

    /** Welche Adresse und welcher Stand liegt in der Kopie? */
    private static String stand(Context c) { return Pin.prefs(c).getString("kopie", ""); }

    static boolean da(Context c) { return datei(c).length() > 0 && stand(c).startsWith(Pin.base(c) + " "); }

    static InputStream lesen(Context c) {
        try { return da(c) ? new FileInputStream(datei(c)) : null; } catch (Exception e) { return null; }
    }

    /** Abgemeldet: die Kopie darf die Anmeldung nicht umgehen. */
    static void weg(Context c) {
        Pin.prefs(c).edit().remove("kopie").apply();
        datei(c).delete();
    }

    static void auffrischen(Context ctx) {
        if (laeuft) return;
        laeuft = true;
        Context c = ctx.getApplicationContext();
        new Thread(() -> {
            HttpsURLConnection v = null;
            try {
                SharedPreferences p = Pin.prefs(c);
                String base = Pin.base(c), alt = da(c) ? stand(c).substring(base.length() + 1) : "", cookie = p.getString("cookie", "");
                v = Pin.open(c, base + "/");
                v.setInstanceFollowRedirects(false);
                v.setConnectTimeout(15000);
                v.setReadTimeout(60000);
                if (!cookie.isEmpty()) v.setRequestProperty("Cookie", cookie);
                if (!alt.isEmpty()) v.setRequestProperty("If-None-Match", alt);
                if (v.getResponseCode() != 200) return;   // 304 = unverändert, sonst Anmeldeseite oder Fehler
                ByteArrayOutputStream o = new ByteArrayOutputStream(1 << 20);
                byte[] b = new byte[65536];
                try (InputStream i = v.getInputStream()) {
                    for (int n; (n = i.read(b)) > 0; ) o.write(b, 0, n);
                }
                byte[] seite = o.toByteArray();
                String ende = new String(seite, Math.max(0, seite.length - 200), Math.min(200, seite.length), StandardCharsets.UTF_8);
                if (!ende.contains("</html>")) return;   // nie eine halbe Seite behalten
                File neu = new File(datei(c).getPath() + ".neu");
                try (FileOutputStream f = new FileOutputStream(neu)) { f.write(seite); }
                String etag = v.getHeaderField("ETag");
                if (neu.renameTo(datei(c))) p.edit().putString("kopie", base + " " + (etag == null ? "" : etag)).apply();
            } catch (Exception ignored) {
            } finally {
                if (v != null) v.disconnect();
                laeuft = false;
            }
        }, "jarvis-kopie").start();
    }
}
