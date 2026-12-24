package de.devsven.jarvis;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.http.SslCertificate;
import android.os.Build;
import android.os.Bundle;

import java.io.ByteArrayInputStream;
import java.net.InetSocketAddress;
import java.net.URI;
import java.security.MessageDigest;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.Locale;

import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

/**
 * Gespeicherte Verbindung (Adresse + Fingerabdruck) und Zertifikat-Pinning.
 * Wie der PC: Das eigene (selbstsignierte) Zertifikat vom Jarvis-Server wird nur akzeptiert,
 * wenn sein SHA-256-Fingerabdruck genau zum gespeicherten passt. Kein fremder Dienst nötig.
 */
final class Pin {
    private Pin() {}

    static final String PREFS = "jarvis";

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** Basis-Adresse, z. B. https://1.2.3.4:8765 (ohne / am Ende), leer = noch nicht eingerichtet. */
    static String base(Context c) {
        return prefs(c).getString("url", "");
    }

    /** Fingerabdruck in Kleinbuchstaben ohne Doppelpunkte, leer = Zertifikat ist offiziell gültig. */
    static String pin(Context c) {
        return prefs(c).getString("pin", "");
    }

    /** Zufälliger Schlüssel nur für diese App (interne Aufrufe vom Hintergrund-Dienst). */
    static String secret(Context c) {
        String k = prefs(c).getString("secret", "");
        if (k.isEmpty()) {
            byte[] r = new byte[16];
            new java.security.SecureRandom().nextBytes(r);
            StringBuilder b = new StringBuilder();
            for (byte x : r) b.append(String.format(Locale.ROOT, "%02x", x));
            k = b.toString();
            prefs(c).edit().putString("secret", k).apply();
        }
        return k;
    }

    static void save(Context c, String url, String pin) {
        prefs(c).edit().putString("url", url).putString("pin", pin == null ? "" : pin).apply();
    }

    /** "1.2.3.4:8765" oder "https://host:port/" → "https://host:port" */
    static String normalizeUrl(String in) {
        String s = in == null ? "" : in.trim();
        if (s.isEmpty()) return "";
        if (!s.contains("://")) s = "https://" + s;
        if (s.startsWith("http://")) s = "https://" + s.substring(7);
        try {
            URI u = new URI(s);
            if (u.getHost() == null) return "";
            String host = u.getHost();
            if (host.contains(":") && !host.startsWith("[")) host = "[" + host + "]";
            return "https://" + host + (u.getPort() > 0 ? ":" + u.getPort() : "");
        } catch (Exception e) {
            return "";
        }
    }

    static String cleanFp(String in) {
        return in == null ? "" : in.replaceAll("[^0-9A-Fa-f]", "").toLowerCase(Locale.ROOT);
    }

    static String pretty(String fp) {
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < fp.length(); i += 2) {
            if (i > 0) b.append(':');
            b.append(fp, i, Math.min(i + 2, fp.length()));
        }
        return b.toString().toUpperCase(Locale.ROOT);
    }

    static String sha256(X509Certificate cert) throws Exception {
        byte[] d = MessageDigest.getInstance("SHA-256").digest(cert.getEncoded());
        StringBuilder b = new StringBuilder();
        for (byte x : d) b.append(String.format(Locale.ROOT, "%02x", x));
        return b.toString();
    }

    /** Zertifikat aus der WebView-Fehlermeldung holen. */
    static X509Certificate fromWebView(SslCertificate sc) {
        if (sc == null) return null;
        try {
            if (Build.VERSION.SDK_INT >= 29) return sc.getX509Certificate();
            Bundle b = SslCertificate.saveState(sc);
            byte[] der = b == null ? null : b.getByteArray("x509-certificate");
            if (der == null) return null;
            return (X509Certificate) CertificateFactory.getInstance("X.509")
                    .generateCertificate(new ByteArrayInputStream(der));
        } catch (Exception e) {
            return null;
        }
    }

    static boolean sameHost(String url, String base) {
        try {
            URI a = new URI(url), b = new URI(base);
            return a.getHost() != null && a.getHost().equalsIgnoreCase(b.getHost())
                    && effPort(a) == effPort(b);
        } catch (Exception e) {
            return false;
        }
    }

    private static int effPort(URI u) {
        return u.getPort() > 0 ? u.getPort() : 443;
    }

    /** Ergebnis der Prüfung beim Einrichten. */
    static final class Probe {
        String fingerprint = "";   // Fingerabdruck des Server-Zertifikats
        boolean official;          // Zertifikat ist von einer offiziellen Stelle und passt zur Adresse
        String subject = "";
    }

    /** Verbindet sich einmal mit dem Server und liest sein Zertifikat (ohne ihm schon zu vertrauen). */
    static Probe probe(String base) throws Exception {
        URI u = new URI(base);
        String host = u.getHost().replace("[", "").replace("]", "");
        int port = u.getPort() > 0 ? u.getPort() : 443;
        final X509Certificate[] seen = new X509Certificate[1];
        TrustManager catcher = new X509TrustManager() {
            public void checkClientTrusted(X509Certificate[] c, String a) {}
            public void checkServerTrusted(X509Certificate[] c, String a) { if (c != null && c.length > 0) seen[0] = c[0]; }
            public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
        };
        SSLContext ctx = SSLContext.getInstance("TLS");
        ctx.init(null, new TrustManager[]{catcher}, null);
        try (SSLSocket s = (SSLSocket) ctx.getSocketFactory().createSocket()) {
            s.connect(new InetSocketAddress(host, port), 8000);
            s.setSoTimeout(8000);
            s.startHandshake();
        }
        if (seen[0] == null) throw new Exception("Kein Zertifikat erhalten");
        Probe p = new Probe();
        p.fingerprint = sha256(seen[0]);
        p.subject = seen[0].getSubjectX500Principal().getName();
        // Offiziell gültig? Dann klappt eine ganz normale Verbindung ohne Pinning.
        try {
            HttpsURLConnection c = (HttpsURLConnection) new java.net.URL(base + "/manifest.webmanifest").openConnection();
            c.setConnectTimeout(8000);
            c.setReadTimeout(8000);
            c.getResponseCode();
            c.disconnect();
            p.official = true;
        } catch (javax.net.ssl.SSLException e) {
            p.official = false;
        }
        return p;
    }

    private static SSLSocketFactory fabrik;
    private static String fabrikFp = "";

    /** Einmal je Fingerabdruck: spart bei jeder Anfrage das Laden aller System-Zertifikate, und Android kann die TLS-Sitzung fortsetzen. */
    private static synchronized SSLSocketFactory fabrik(final String fp) throws Exception {
        if (fabrik != null && fp.equals(fabrikFp)) return fabrik;
        TrustManagerFactory tmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        tmf.init((java.security.KeyStore) null);
        final X509TrustManager sys = (X509TrustManager) tmf.getTrustManagers()[0];
        TrustManager pinned = new X509TrustManager() {
            public void checkClientTrusted(X509Certificate[] ch, String a) {}
            public void checkServerTrusted(X509Certificate[] ch, String a) throws java.security.cert.CertificateException {
                try {
                    if (ch != null && ch.length > 0 && fp.equals(sha256(ch[0]))) return;
                } catch (Exception ignored) {}
                sys.checkServerTrusted(ch, a);
            }
            public X509Certificate[] getAcceptedIssuers() { return sys.getAcceptedIssuers(); }
        };
        SSLContext sc = SSLContext.getInstance("TLS");
        sc.init(null, new TrustManager[]{pinned}, null);
        fabrik = sc.getSocketFactory();
        fabrikFp = fp;
        return fabrik;
    }

    // Der Fingerabdruck ist strenger als der Name im Zertifikat (Adresse ist meist eine IP)
    private static final HostnameVerifier JEDER_NAME = (h, s) -> true;

    /** HTTPS-Verbindung für eigene Anfragen der App (z. B. Teilen von Dateien), mit demselben Pinning. */
    static HttpsURLConnection open(Context ctx, String url) throws Exception {
        HttpsURLConnection c = (HttpsURLConnection) new java.net.URL(url).openConnection();
        String fp = pin(ctx);
        if (!fp.isEmpty()) {
            c.setSSLSocketFactory(fabrik(fp));
            c.setHostnameVerifier(JEDER_NAME);
        }
        return c;
    }
}
