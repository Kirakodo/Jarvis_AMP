package de.devsven.jarvis.helfer;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.Locale;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

/** Verbindung zum Jarvis-Server. Selbst gemachtes Zertifikat nur mit genau passendem Fingerabdruck (wie in der Handy-App). */
final class Netz {
    static final class Fehler extends IOException {
        final int code;

        Fehler(int code, String text) {
            super("HTTP " + code + (text.isEmpty() ? "" : ": " + text));
            this.code = code;
        }
    }

    private final String basis, helfer, token;
    private final SSLSocketFactory fabrik;

    Netz(String basis, String fp, String helfer, String token) throws Exception {
        this.basis = basis.replaceAll("/+$", "");
        this.helfer = helfer;
        this.token = token;
        this.fabrik = fp == null || fp.isEmpty() ? null : fabrik(fp.replaceAll("[^0-9A-Fa-f]", "").toLowerCase(Locale.ROOT));
    }

    /**
     * Schickt daten ab. Eine offen gehaltene Leitung kann der Server inzwischen geschlossen haben, das merkt man erst beim Schreiben:
     * Dann sofort neu versuchen (höchstens so oft, wie Leitungen offen sein können), statt Jarvis für nicht erreichbar zu halten.
     */
    JSONObject post(String pfad, JSONObject daten, int lesenMs) throws Exception {
        for (int n = 0; ; n++) {
            long t0 = System.nanoTime();
            try {
                return einmal(pfad, daten, lesenMs);
            } catch (Fehler | java.net.ConnectException | java.net.SocketTimeoutException | javax.net.ssl.SSLHandshakeException e) {
                throw e;
            } catch (IOException e) {
                if (n >= 5 || System.nanoTime() - t0 > 1_000_000_000L) throw e;
            }
        }
    }

    private JSONObject einmal(String pfad, JSONObject daten, int lesenMs) throws Exception {
        HttpURLConnection c = auf(pfad, lesenMs);
        try {
            byte[] b = daten.toString().getBytes(StandardCharsets.UTF_8);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            c.setFixedLengthStreamingMode(b.length);
            try (OutputStream o = c.getOutputStream()) {
                o.write(b);
            }
            return new JSONObject(new String(antwort(c, 4 << 20), StandardCharsets.UTF_8));
        } finally {
            ende(c);
        }
    }

    byte[] get(String pfad, int maxBytes) throws Exception {
        HttpURLConnection c = auf(pfad, 60_000);
        try {
            return antwort(c, maxBytes);
        } finally {
            ende(c);
        }
    }

    private HttpURLConnection auf(String pfad, int lesenMs) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(basis + pfad).openConnection();
        if (fabrik != null && c instanceof HttpsURLConnection) {
            ((HttpsURLConnection) c).setSSLSocketFactory(fabrik);
            // Der Fingerabdruck ist strenger als der Name im Zertifikat (die Adresse ist meist eine IP)
            ((HttpsURLConnection) c).setHostnameVerifier((h, s) -> true);
        }
        c.setInstanceFollowRedirects(false);
        c.setConnectTimeout(15_000);
        c.setReadTimeout(lesenMs);
        c.setRequestProperty("User-Agent", "Jarvis-Helfer");
        c.setRequestProperty("X-Jarvis-Helfer", helfer + "." + token);
        return c;
    }

    private static byte[] antwort(HttpURLConnection c, int max) throws IOException {
        int code = c.getResponseCode();
        if (code != 200) {
            String t = "";
            try (InputStream e = c.getErrorStream()) {
                if (e != null) t = new String(lies(e, 4096), StandardCharsets.UTF_8);
            } catch (IOException ignored) {
                // der Code reicht
            }
            throw new Fehler(code, t.length() > 160 ? t.substring(0, 160) : t);
        }
        try (InputStream i = c.getInputStream()) {
            byte[] b = lies(i, max + 1);
            if (b.length > max) throw new IOException("Antwort zu groß");
            return b;
        }
    }

    private static byte[] lies(InputStream i, int max) throws IOException {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        byte[] p = new byte[16384];
        int n;
        while (o.size() < max && (n = i.read(p, 0, Math.min(p.length, max - o.size()))) > 0) o.write(p, 0, n);
        return o.toByteArray();
    }

    /** Verbindung für die nächste Anfrage offen lassen (Körper ist gelesen), nur bei Fehlern schließen. */
    private static void ende(HttpURLConnection c) {
        try {
            if (c.getResponseCode() != 200) c.disconnect();
        } catch (IOException e) {
            c.disconnect();
        }
    }

    static String sha256(byte[] b) throws Exception {
        return hex(MessageDigest.getInstance("SHA-256").digest(b));
    }

    static String hex(byte[] d) {
        StringBuilder s = new StringBuilder();
        for (byte x : d) s.append(String.format(Locale.ROOT, "%02x", x));
        return s.toString();
    }

    private static SSLSocketFactory fabrik(final String fp) throws Exception {
        TrustManagerFactory f = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        f.init((java.security.KeyStore) null);
        final X509TrustManager sys = (X509TrustManager) f.getTrustManagers()[0];
        SSLContext sc = SSLContext.getInstance("TLS");
        sc.init(null, new TrustManager[]{new X509TrustManager() {
            public void checkClientTrusted(X509Certificate[] k, String a) throws CertificateException {
                throw new CertificateException("nur Server");
            }

            public void checkServerTrusted(X509Certificate[] k, String a) throws CertificateException {
                try {
                    if (k != null && k.length > 0 && fp.equals(sha256(k[0].getEncoded()))) return;
                } catch (CertificateException e) {
                    throw e;
                } catch (Exception e) {
                    throw new CertificateException(e);
                }
                throw new CertificateException("Das Zertifikat vom Server ist ein anderes als beim Einrichten");
            }

            public X509Certificate[] getAcceptedIssuers() {
                return sys.getAcceptedIssuers();
            }
        }}, null);
        return sc.getSocketFactory();
    }
}
