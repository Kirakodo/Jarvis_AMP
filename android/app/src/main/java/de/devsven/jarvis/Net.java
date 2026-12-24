package de.devsven.jarvis;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

import javax.net.ssl.HttpsURLConnection;

/** Kleine Anfragen der App selbst an den Jarvis-Server (mit Pinning, Anmeldung und Geräte-Kennung aus dem HUD). */
final class Net {
    private Net() {}

    static final class Result {
        int code;
        String location;
        String body = "";
    }

    /** multipart/form-data mit Textfeldern (name, wert, …) und einer Datei. */
    static Result multipart(Context ctx, String path, String[] fields, String fileField, String fileName, String mime, byte[] file) throws Exception {
        String b = "jarvis" + System.nanoTime();
        ByteArrayOutputStream out = new ByteArrayOutputStream(file.length + 1024);
        for (int i = 0; i + 1 < fields.length; i += 2) {
            out.write(("--" + b + "\r\nContent-Disposition: form-data; name=\"" + fields[i] + "\"\r\n\r\n" + fields[i + 1] + "\r\n")
                    .getBytes(StandardCharsets.UTF_8));
        }
        out.write(("--" + b + "\r\nContent-Disposition: form-data; name=\"" + fileField + "\"; filename=\"" + fileName
                + "\"\r\nContent-Type: " + mime + "\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        out.write(file);
        out.write(("\r\n--" + b + "--\r\n").getBytes(StandardCharsets.UTF_8));
        return send(ctx, path, "multipart/form-data; boundary=" + b, out.toByteArray(), 60000);
    }

    static Result json(Context ctx, String path, String body) throws Exception {
        return send(ctx, path, "application/json", body.getBytes(StandardCharsets.UTF_8), 15000);
    }

    /** Mit längerer Wartezeit, z. B. wenn der Server erst auswertet (Zuhör-Modus beenden). */
    static Result json(Context ctx, String path, String body, int timeout) throws Exception {
        return send(ctx, path, "application/json", body.getBytes(StandardCharsets.UTF_8), timeout);
    }

    /** GET, z. B. /j/listen (Stand des Zuhör-Modus). */
    static Result get(Context ctx, String path) throws Exception {
        return send(ctx, path, null, null, 15000);
    }

    /** GET mit eigener Wartezeit (Long-Poll für Benachrichtigungen). */
    static Result get(Context ctx, String path, int timeout) throws Exception {
        return send(ctx, path, null, null, timeout);
    }

    /** Beliebiger Inhalt (z. B. JPEG für die Fernsteuerung), eigene Wartezeit. */
    static Result bytes(Context ctx, String path, String type, byte[] body, int timeout) throws Exception {
        return send(ctx, path, type, body, timeout);
    }

    /** Merkt sich die laufende Anfrage, damit sie sich von außen abbrechen lässt (Netzwechsel). */
    static final class Leitung {
        private HttpsURLConnection c;
        private boolean ab;
        synchronized void setze(HttpsURLConnection n) { c = n; if (ab && n != null) n.disconnect(); }
        synchronized void abbrechen() { ab = true; if (c != null) c.disconnect(); }
    }

    /** Long-Poll: die Verbindung bleibt nach der Antwort offen, die nächste Abfrage braucht keinen neuen TLS-Aufbau. */
    static Result warten(Context ctx, String path, int timeout, Leitung l) throws Exception {
        return send(ctx, path, null, null, timeout, l);
    }

    private static Result send(Context ctx, String path, String type, byte[] body, int timeout) throws Exception {
        return send(ctx, path, type, body, timeout, null);
    }

    private static Result send(Context ctx, String path, String type, byte[] body, int timeout, Leitung l) throws Exception {
        SharedPreferences p = Pin.prefs(ctx);
        String base = Pin.base(ctx);
        if (base.isEmpty()) throw new Exception("Nicht eingerichtet");
        HttpsURLConnection c = Pin.open(ctx, base + path);
        boolean behalten = false;
        if (l != null) l.setze(c);
        try {
            c.setRequestMethod(body == null ? "GET" : "POST");
            c.setUseCaches(false);
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(15000);
            c.setReadTimeout(timeout);
            if (body != null) {
                c.setDoOutput(true);
                c.setFixedLengthStreamingMode(body.length);
                c.setRequestProperty("Content-Type", type);
            }
            String dev = p.getString("device", ""), cookie = p.getString("cookie", "");
            if (!dev.isEmpty()) c.setRequestProperty("X-Jarvis-Device", dev);
            if (!cookie.isEmpty()) c.setRequestProperty("Cookie", cookie);
            if (body != null) {
                try (OutputStream os = c.getOutputStream()) {
                    os.write(body);
                }
            }
            Result r = new Result();
            r.code = c.getResponseCode();
            r.location = c.getHeaderField("Location");
            InputStream is = r.code < 400 ? c.getInputStream() : c.getErrorStream();
            if (is != null) {
                ByteArrayOutputStream o = new ByteArrayOutputStream();
                byte[] buf = new byte[8192];
                int n;
                while ((n = is.read(buf)) > 0 && o.size() < 256 * 1024) o.write(buf, 0, n);
                is.close();
                r.body = o.toString("UTF-8");
            }
            behalten = l != null && r.code == 200;
            return r;
        } finally {
            if (l != null) l.setze(null);
            if (!behalten) c.disconnect();
        }
    }
}
