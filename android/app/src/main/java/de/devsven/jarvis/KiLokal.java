package de.devsven.jarvis;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.List;
import java.util.function.BooleanSupplier;
import java.util.function.LongConsumer;

/**
 * Sprachmodell direkt auf dem Handy: startet llama-server (llama.cpp) als eigenes Programm, nur auf diesem Handy und nur mit Schlüssel erreichbar.
 * Gleiches Programm wie in der Helfer-App (android/helfer, Ki.java). Ohne Android-Klassen, damit tests/app_ki_test.py es am PC prüfen kann.
 * ende() gibt den Arbeitsspeicher sofort zurück, auch mitten im Laden oder Antworten.
 */
final class KiLokal {
    interface Teil { void teil(String text); }

    static int startMs = 120_000;

    private final List<String> programm;
    private final StringBuilder ausgabe = new StringBuilder();
    private volatile Process p;
    private volatile HttpURLConnection offen;
    private volatile String geladen = "";
    private volatile boolean bereit;
    private volatile int fragen;   // zählt ende()/stopp(), damit ein Abbruch vor dem Verbinden nicht verloren geht
    private String key = "";
    private int port;

    /** programm: Befehl für llama-server */
    KiLokal(List<String> programm) { this.programm = programm; }

    boolean laeuft() {
        Process x = p;
        return bereit && x != null && x.isAlive();
    }

    /** Startet das Programm mit diesem Modell und wartet, bis es geladen ist. Läuft es schon so, passiert nichts. */
    synchronized void start(File modell, int threads, int ctx, boolean sparsam) throws Exception {
        String soll = modell.getPath() + "|" + threads + "|" + ctx;
        if (laeuft() && soll.equals(geladen)) return;
        ende();
        byte[] z = new byte[16];
        new SecureRandom().nextBytes(z);
        key = hex(z);
        try (ServerSocket s = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))) { port = s.getLocalPort(); }
        List<String> cmd = new ArrayList<>(programm);
        // ctx-checkpoints: Gemma liest den gleichen Anfang (Regeln für Jarvis) sonst bei jeder Frage neu (gemessen 200 statt 18 Token)
        for (String s : new String[]{"-m", modell.getPath(), "--host", "127.0.0.1", "--port", "" + port, "-c", "" + ctx, "-np", "1", "-t", "" + threads,
                "--no-ui", "--cache-ram", "0", "--ctx-checkpoints", "4"}) cmd.add(s);
        if (sparsam) cmd.add("--no-repack");   // ohne umgepackte Kopie der Gewichte: 1,4 GB weniger fester Arbeitsspeicher, aber nur halb so schnell
        ProcessBuilder b = new ProcessBuilder(cmd).redirectErrorStream(true);
        b.environment().put("LLAMA_API_KEY", key);
        synchronized (ausgabe) { ausgabe.setLength(0); }
        final Process neu = b.start();
        p = neu;
        Thread t = new Thread(() -> {   // Ausgabe abholen, sonst bleibt das Programm stehen
            try (BufferedReader r = new BufferedReader(new InputStreamReader(neu.getInputStream(), StandardCharsets.UTF_8))) {
                String s;
                while ((s = r.readLine()) != null) synchronized (ausgabe) {
                    ausgabe.append(s).append('\n');
                    if (ausgabe.length() > 4000) ausgabe.delete(0, ausgabe.length() - 2000);
                }
            } catch (IOException ignored) { }
        }, "ki-ausgabe");
        t.setDaemon(true);
        t.start();
        long t0 = System.currentTimeMillis();
        while (true) {
            if (p != neu) { neu.destroyForcibly(); throw new IOException("abgebrochen"); }
            if (!neu.isAlive()) {
                Thread.sleep(100);
                String a = letzteZeile();
                ende();
                throw new IOException("KI-Programm startet nicht" + (a.isEmpty() ? "" : ": " + a));
            }
            if (System.currentTimeMillis() - t0 > startMs) { ende(); throw new IOException("KI-Modell lädt zu lange"); }
            try {
                HttpURLConnection c = (HttpURLConnection) new URL("http://127.0.0.1:" + port + "/health").openConnection();
                c.setConnectTimeout(1000);
                c.setReadTimeout(3000);
                int code = c.getResponseCode();
                c.disconnect();
                if (code == 200) break;
            } catch (IOException ignored) { }   // noch nicht so weit
            Thread.sleep(100);
        }
        geladen = soll;
        bereit = true;
    }

    /** Prozessnummer (0 = unbekannt), damit nach einem Absturz der App kein altes Programm Speicher belegt. */
    int pid() {
        Process x = p;
        if (x == null) return 0;
        try {
            return ((Number) Process.class.getMethod("pid").invoke(x)).intValue();   // Java am PC
        } catch (Exception e) { }   // Android kennt es nur als Feld
        try {
            java.lang.reflect.Field f = x.getClass().getDeclaredField("pid");
            f.setAccessible(true);
            return f.getInt(x);
        } catch (Exception e) { return 0; }
    }

    private String letzteZeile() {
        synchronized (ausgabe) {
            String[] z = ausgabe.toString().trim().split("\n");
            String s = z[z.length - 1].trim();
            return s.length() > 160 ? s.substring(s.length() - 160) : s;
        }
    }

    /** Laufende Antwort abbrechen, das Modell bleibt geladen. */
    void stopp() {
        fragen++;
        HttpURLConnection c = offen;
        if (c != null) c.disconnect();
    }

    /** Programm beenden, der Arbeitsspeicher ist sofort wieder frei. Wartet auf nichts. */
    void ende() {
        bereit = false;
        geladen = "";
        Process x = p;
        p = null;
        stopp();
        if (x != null) x.destroyForcibly();   // das Programm hält nur Arbeitsspeicher, es gibt nichts zu sichern
    }

    /**
     * Stellt eine Frage. in: {messages, max_tokens, temperature} vom HUD. Jedes Stück der Antwort geht sofort an raus.
     * Ergebnis: {text, grund, tempo, lesen, n, neu} (Token je Sekunde beim Schreiben und Einlesen, geschriebene und neu gelesene Token).
     */
    JSONObject frage(JSONObject in, Teil raus) throws Exception {
        final int nr = fragen;
        if (!laeuft()) throw new IOException("KI läuft nicht");
        JSONObject q = new JSONObject().put("messages", in.optJSONArray("messages") == null ? new JSONArray() : in.getJSONArray("messages"))
                .put("stream", true).put("max_tokens", Math.max(1, Math.min(1000, in.optInt("max_tokens", 400)))).put("temperature", in.optDouble("temperature", 0))
                .put("chat_template_kwargs", new JSONObject().put("enable_thinking", false));
        byte[] daten = q.toString().getBytes(StandardCharsets.UTF_8);
        HttpURLConnection c = (HttpURLConnection) new URL("http://127.0.0.1:" + port + "/v1/chat/completions").openConnection();
        c.setConnectTimeout(3000);
        c.setReadTimeout(60_000);
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", "application/json");
        c.setRequestProperty("Authorization", "Bearer " + key);
        c.setFixedLengthStreamingMode(daten.length);
        offen = c;
        StringBuilder text = new StringBuilder();
        String grund = "";
        JSONObject zeiten = new JSONObject();
        try {
            if (nr != fragen) throw new IOException("abgebrochen");
            try (OutputStream o = c.getOutputStream()) { o.write(daten); }
            int code = c.getResponseCode();
            if (code != 200) throw new IOException("KI-Programm: HTTP " + code);
            try (BufferedReader r = new BufferedReader(new InputStreamReader(c.getInputStream(), StandardCharsets.UTF_8))) {
                String s;
                while ((s = r.readLine()) != null) {
                    if (!s.startsWith("data:")) continue;
                    s = s.substring(5).trim();
                    if (s.equals("[DONE]")) break;
                    JSONObject d = new JSONObject(s);
                    if (d.has("error") && !d.isNull("error")) throw new IOException("KI-Programm meldet einen Fehler");
                    if (d.optJSONObject("timings") != null) zeiten = d.getJSONObject("timings");
                    JSONArray ch = d.optJSONArray("choices");
                    if (ch == null || ch.length() == 0) continue;
                    JSONObject w = ch.getJSONObject(0), x = w.optJSONObject("delta");
                    if (!w.isNull("finish_reason")) grund = w.optString("finish_reason");
                    if (x == null || x.isNull("content") || x.optString("content").isEmpty()) continue;
                    text.append(x.getString("content"));
                    if (raus != null) raus.teil(x.getString("content"));
                }
            }
        } catch (Exception e) {
            if (nr != fragen) throw new IOException("abgebrochen");
            throw e;
        } finally {
            offen = null;
            c.disconnect();
        }
        if (nr != fragen) throw new IOException("abgebrochen");
        if (grund.isEmpty()) throw new IOException("KI-Programm hat mitten in der Antwort aufgehört");
        return new JSONObject().put("text", text.toString()).put("grund", grund).put("n", zeiten.optInt("predicted_n")).put("neu", zeiten.optInt("prompt_n"))
                .put("tempo", jeSekunde(zeiten, "predicted")).put("lesen", jeSekunde(zeiten, "prompt"));
    }

    private static double jeSekunde(JSONObject z, String art) {
        double ms = z.optDouble(art + "_ms", 0);
        return ms <= 0 ? 0 : Math.round(z.optInt(art + "_n") * 10000.0 / ms) / 10.0;
    }

    /** So viele Kerne lohnen sich: die schnellen (ab 72 % des schnellsten Takts), höchstens 6. takte leer oder unbekannt: halbe Kernzahl. */
    static int kerne(long[] takte) {
        long max = 0;
        for (long t : takte) {
            if (t <= 0) { max = 0; break; }
            max = Math.max(max, t);
        }
        if (max == 0) return Math.max(2, Math.min(4, takte.length / 2));
        int n = 0;
        for (long t : takte) if (t >= max * 0.72) n++;
        if (n == 1) for (long t : takte) if (t < max && t >= max * 0.55) n++;   // ein einzelner Spitzenkern: die mittleren dazu
        return Math.max(2, Math.min(6, n));
    }

    /** Lädt eine Datei: setzt nach Abbruch fort, prüft Größe und Prüfsumme, erst dann bekommt sie ihren Namen. */
    static void laden(String url, File ziel, long bytes, String sha, LongConsumer stand, BooleanSupplier weiter) throws Exception {
        if (ziel.length() == bytes) return;
        File teil = new File(ziel.getPath() + ".teil");
        long da = teil.length();
        if (da > bytes) { teil.delete(); da = 0; }
        if (da < bytes) {
            HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();   // Umleitungen folgt Java selbst, aber nie von https auf http
            c.setConnectTimeout(20_000);
            c.setReadTimeout(60_000);
            c.setRequestProperty("User-Agent", "Mozilla/5.0");
            if (da > 0) c.setRequestProperty("Range", "bytes=" + da + "-");
            try {
                int code = c.getResponseCode();
                if (code != 200 && code != 206) throw new IOException("Download: HTTP " + code);
                boolean dran = code == 206 && da > 0;
                if (!dran) da = 0;
                try (InputStream i = c.getInputStream(); FileOutputStream o = new FileOutputStream(teil, dran)) {
                    byte[] b = new byte[1 << 17];
                    int n;
                    while ((n = i.read(b)) > 0) {
                        if (!weiter.getAsBoolean()) throw new IOException("angehalten");
                        o.write(b, 0, n);
                        da += n;
                        if (da > bytes) throw new IOException("Datei ist größer als erwartet");
                        stand.accept(da);
                    }
                }
            } finally { c.disconnect(); }
        }
        if (teil.length() != bytes) throw new IOException("Download unvollständig");
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        try (InputStream i = new FileInputStream(teil)) {
            byte[] b = new byte[1 << 17];
            int n;
            while ((n = i.read(b)) > 0) {
                if (!weiter.getAsBoolean()) throw new IOException("angehalten");
                md.update(b, 0, n);
            }
        }
        if (!hex(md.digest()).equals(sha)) { teil.delete(); throw new IOException("Prüfsumme stimmt nicht, wird neu geladen"); }
        if (!teil.renameTo(ziel)) throw new IOException("Modell ließ sich nicht speichern");
    }

    static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format("%02x", x));
        return s.toString();
    }
}
