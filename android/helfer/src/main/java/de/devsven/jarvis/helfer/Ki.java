package de.devsven.jarvis.helfer;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Kleines Sprachmodell auf dem Handy: startet llama-server (llama.cpp) als eigenes Programm, nur auf diesem Handy erreichbar, und übersetzt
 * zwischen der Ollama-Anfrage des Servers und llama.cpp. Gleiche Übersetzung wie llama_anfrage/llama_zeilen in assets/jarvis_cluster.py.
 * Das Programm läuft nur, solange gerechnet wird: ende() gibt den Arbeitsspeicher sofort zurück.
 */
final class Ki {
    interface Zeilen {
        void zeile(String ollama) throws Exception;
    }

    static int port = 11446;
    static int startMs = 300_000;

    private final List<String> programm;
    private final Protokoll log;
    private final StringBuilder ausgabe = new StringBuilder();
    private Process p;
    private String geladen = "", key = "";
    private long cpuAlt;
    private volatile HttpURLConnection offen;

    /** programm: Befehl für llama-server, leer = auf diesem Handy gibt es keins. */
    Ki(List<String> programm, Protokoll log) {
        this.programm = programm;
        this.log = log;
    }

    boolean da() {
        return !programm.isEmpty();
    }

    synchronized boolean laeuft() {
        return p != null && p.isAlive();
    }

    /** Startet das Programm mit diesem Modell und wartet, bis es geladen ist. Läuft es schon damit, passiert nichts. */
    synchronized void start(File modell, String name, int threads, int ctx, boolean sparsam, AtomicBoolean stopp) throws Exception {
        String soll = modell.getPath() + "|" + threads + "|" + ctx;
        if (laeuft() && soll.equals(geladen)) return;
        ende();
        byte[] z = new byte[16];
        new SecureRandom().nextBytes(z);
        key = Netz.hex(z);
        List<String> cmd = new ArrayList<>(programm);
        for (String s : new String[]{"-m", modell.getPath(), "--alias", name, "--host", "127.0.0.1", "--port", "" + port, "-c", "" + ctx, "-np", "1", "-t", "" + threads,
                "--no-ui", "--cache-ram", "0", "--ctx-checkpoints", "0"}) cmd.add(s);
        if (sparsam) cmd.add("--no-repack");   // ohne umgepackte Kopie der Gewichte: rund ein Viertel weniger Arbeitsspeicher, etwa 5 % langsamer
        ProcessBuilder b = new ProcessBuilder(cmd).redirectErrorStream(true);
        b.environment().put("LLAMA_API_KEY", key);
        File ordner = new File(programm.get(programm.size() - 1)).getParentFile();
        if (ordner != null) b.environment().put("LD_LIBRARY_PATH", ordner.getPath());
        synchronized (ausgabe) {
            ausgabe.setLength(0);
        }
        final Process neu = p = b.start();
        Thread t = new Thread(() -> {   // Ausgabe abholen (sonst bleibt das Programm stehen), die letzten Zeilen für Fehlermeldungen merken
            try (BufferedReader r = new BufferedReader(new InputStreamReader(neu.getInputStream(), StandardCharsets.UTF_8))) {
                String s;
                while ((s = r.readLine()) != null) {
                    synchronized (ausgabe) {
                        ausgabe.append(s).append('\n');
                        if (ausgabe.length() > 4000) ausgabe.delete(0, ausgabe.length() - 2000);
                    }
                }
            } catch (IOException ignored) {
                // Programm beendet
            }
        }, "ki-ausgabe");
        t.setDaemon(true);
        t.start();
        long t0 = System.currentTimeMillis();
        while (true) {
            if (!neu.isAlive()) {
                Thread.sleep(100);
                String a = letzteZeile();
                ende();
                throw new IOException("KI-Programm startet nicht" + (a.isEmpty() ? "" : ": " + a));
            }
            if (stopp.get() || System.currentTimeMillis() - t0 > startMs) {
                ende();
                throw new IOException(stopp.get() ? "abgebrochen" : "KI-Modell lädt zu lange");
            }
            try {
                HttpURLConnection c = (HttpURLConnection) new URL("http://127.0.0.1:" + port + "/health").openConnection();
                c.setConnectTimeout(1000);
                c.setReadTimeout(3000);
                int code = c.getResponseCode();
                c.disconnect();
                if (code == 200) break;
            } catch (IOException e) {
                // noch nicht so weit
            }
            Thread.sleep(250);
        }
        geladen = soll;
    }

    private String letzteZeile() {
        synchronized (ausgabe) {
            String[] z = ausgabe.toString().trim().split("\n");
            String s = z[z.length - 1].trim();
            return s.length() > 160 ? s.substring(s.length() - 160) : s;
        }
    }

    /** Programm beenden, der Arbeitsspeicher ist sofort wieder frei. */
    synchronized void ende() {
        HttpURLConnection c = offen;
        if (c != null) c.disconnect();
        if (p != null) {
            cpuAlt += cpuJetzt();
            p.destroy();
            try {
                for (int i = 0; i < 20 && p.isAlive(); i++) Thread.sleep(50);
                if (p.isAlive()) p.destroyForcibly();
            } catch (InterruptedException e) {
                p.destroyForcibly();
            }
            p = null;
        }
        geladen = "";
    }

    /** Rechenzeit des KI-Programms bisher (ms), für die Anzeige: Android zählt sie nicht zur App. */
    synchronized long cpuMs() {
        return cpuAlt + cpuJetzt();
    }

    private long cpuJetzt() {
        if (p == null || !p.isAlive()) return 0;
        try {
            long pid;
            try {
                pid = ((Number) Process.class.getMethod("pid").invoke(p)).longValue();
            } catch (Exception e) {
                java.lang.reflect.Field f = p.getClass().getDeclaredField("pid");
                f.setAccessible(true);
                pid = f.getInt(p);
            }
            String s;
            try (InputStream i = new java.io.FileInputStream("/proc/" + pid + "/stat")) {
                s = text(i, 2000);
            }
            String[] t = s.substring(s.lastIndexOf(')') + 2).split(" ");
            return (Long.parseLong(t[11]) + Long.parseLong(t[12])) * 10;   // utime + stime, 100 Takte je Sekunde
        } catch (Exception e) {
            return 0;
        }
    }

    private static String text(InputStream i, int max) throws IOException {
        byte[] p = new byte[max];
        int n = 0, k;
        while (n < max && (k = i.read(p, n, max - n)) > 0) n += k;
        return new String(p, 0, n, StandardCharsets.UTF_8);
    }

    /** Aus einer Ollama-Anfrage (/api/chat) eine für llama.cpp machen (/v1/chat/completions). */
    static JSONObject anfrage(JSONObject body) throws Exception {
        JSONArray msgs = new JSONArray(), ein = body.optJSONArray("messages");
        List<String> offene = new ArrayList<>();
        int n = 0;
        for (int i = 0; ein != null && i < ein.length(); i++) {
            JSONObject m = ein.getJSONObject(i);
            JSONObject x = new JSONObject().put("role", m.optString("role", "user")).put("content", m.isNull("content") ? "" : m.optString("content"));
            if (m.optJSONArray("images") != null && m.getJSONArray("images").length() > 0) throw new Kern.Abbruch("Bilder kann dieses Handy nicht ansehen");
            JSONArray rufe = m.optJSONArray("tool_calls");
            if (rufe != null && rufe.length() > 0) {
                JSONArray tc = new JSONArray();
                offene.clear();
                for (int k = 0; k < rufe.length(); k++) {
                    JSONObject f = rufe.getJSONObject(k).optJSONObject("function");
                    if (f == null) f = new JSONObject();
                    Object a = f.opt("arguments");
                    offene.add("call_" + (++n));
                    tc.put(new JSONObject().put("id", "call_" + n).put("type", "function").put("function", new JSONObject().put("name", f.optString("name"))
                            .put("arguments", a instanceof String ? (String) a : a == null || a == JSONObject.NULL ? "{}" : a.toString())));
                }
                x.put("tool_calls", tc);
            } else if ("tool".equals(x.getString("role"))) {
                x.put("tool_call_id", m.has("tool_call_id") ? m.optString("tool_call_id") : offene.isEmpty() ? "call_0" : offene.remove(0));
            }
            msgs.put(x);
        }
        JSONObject o = body.optJSONObject("options");
        if (o == null) o = new JSONObject();
        Object denk = body.opt("think");
        JSONObject kw = new JSONObject().put("enable_thinking", denk instanceof String || Boolean.TRUE.equals(denk));
        if (denk instanceof String) kw.put("reasoning_effort", denk);
        JSONObject out = new JSONObject().put("model", body.optString("model")).put("messages", msgs).put("stream", true).put("temperature", o.optDouble("temperature", 0.7))
                .put("top_p", o.optDouble("top_p", 0.8)).put("top_k", o.optInt("top_k", 20)).put("min_p", o.optDouble("min_p", 0.0)).put("chat_template_kwargs", kw);
        if (o.optInt("num_predict") > 0) out.put("max_tokens", o.optInt("num_predict"));
        for (String k : new String[]{"stop", "seed", "presence_penalty", "repeat_penalty"}) if (o.has(k) && !o.isNull(k)) out.put(k, o.get(k));
        if (body.optJSONArray("tools") != null && body.getJSONArray("tools").length() > 0) out.put("tools", body.getJSONArray("tools"));
        Object f = body.opt("format");
        if ("json".equals(f)) out.put("response_format", new JSONObject().put("type", "json_object"));
        else if (f instanceof JSONObject) out.put("response_format", new JSONObject().put("type", "json_schema").put("json_schema", new JSONObject().put("name", "antwort").put("schema", f)));
        return out;
    }

    private static String zeile(String modell, JSONObject msg, JSONObject mehr) throws Exception {
        JSONObject m = new JSONObject().put("role", "assistant").put("content", "");
        for (Iterator<String> i = msg.keys(); i.hasNext(); ) {
            String k = i.next();
            m.put(k, msg.get(k));
        }
        JSONObject z = new JSONObject().put("model", modell).put("message", m).put("done", false);
        for (Iterator<String> i = mehr.keys(); i.hasNext(); ) {
            String k = i.next();
            z.put(k, mehr.get(k));
        }
        return z.toString();
    }

    /** Stellt die Frage und gibt die Antwort Stück für Stück so weiter, wie Ollama sie schreiben würde. Gibt die letzte Zeile (mit den Zeiten) zurück. */
    JSONObject frage(JSONObject body, Zeilen raus, final AtomicBoolean stopp) throws Exception {
        final String modell = body.optString("model");
        byte[] daten = anfrage(body).toString().getBytes(StandardCharsets.UTF_8);
        final HttpURLConnection c = (HttpURLConnection) new URL("http://127.0.0.1:" + port + "/v1/chat/completions").openConnection();
        c.setConnectTimeout(5000);
        c.setReadTimeout(600_000);   // das Einlesen einer langen Frage dauert auf einem Handy Minuten, so lange kommt nichts
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", "application/json");
        c.setRequestProperty("Authorization", "Bearer " + key);
        c.setFixedLengthStreamingMode(daten.length);
        offen = c;
        final AtomicBoolean fertig = new AtomicBoolean();
        Thread w = new Thread(() -> {   // Abbrechen = Leitung schließen, dann hört llama.cpp sofort auf zu rechnen
            while (!fertig.get()) {
                if (stopp.get()) {
                    c.disconnect();
                    return;
                }
                try {
                    Thread.sleep(100);
                } catch (InterruptedException e) {
                    return;
                }
            }
        }, "ki-stopp");
        w.setDaemon(true);
        w.start();
        try {
            try (OutputStream o = c.getOutputStream()) {
                o.write(daten);
            }
            int code = c.getResponseCode();
            if (code != 200) {
                String t = "";
                try (InputStream e = c.getErrorStream()) {
                    if (e != null) t = text(e, 2000);
                }
                throw new IOException("KI-Programm: HTTP " + code + (t.isEmpty() ? "" : " " + (t.length() > 160 ? t.substring(0, 160) : t)));
            }
            Map<Integer, String[]> rufe = new TreeMap<>();
            String grund = null;
            JSONObject zeiten = null;
            try (BufferedReader r = new BufferedReader(new InputStreamReader(c.getInputStream(), StandardCharsets.UTF_8))) {
                String s;
                while ((s = r.readLine()) != null) {
                    if (!s.startsWith("data:")) {
                        if (s.startsWith("error:")) throw new IOException(s.substring(6).trim());
                        continue;
                    }
                    s = s.substring(5).trim();
                    if (s.equals("[DONE]")) break;
                    JSONObject d = new JSONObject(s);
                    if (d.has("error") && !d.isNull("error")) {
                        JSONObject e = d.optJSONObject("error");
                        throw new IOException(e != null ? e.optString("message") : d.optString("error"));
                    }
                    JSONArray ch = d.optJSONArray("choices");
                    JSONObject wahl = ch != null && ch.length() > 0 ? ch.getJSONObject(0) : new JSONObject();
                    JSONObject x = wahl.optJSONObject("delta");
                    if (x == null) x = new JSONObject();
                    if (!x.isNull("reasoning_content") && !x.optString("reasoning_content").isEmpty())
                        raus.zeile(zeile(modell, new JSONObject().put("thinking", x.getString("reasoning_content")), new JSONObject()));
                    if (!x.isNull("content") && !x.optString("content").isEmpty()) raus.zeile(zeile(modell, new JSONObject().put("content", x.getString("content")), new JSONObject()));
                    JSONArray tc = x.optJSONArray("tool_calls");
                    for (int i = 0; tc != null && i < tc.length(); i++) {
                        JSONObject t = tc.getJSONObject(i), f = t.optJSONObject("function");
                        String[] ruf = rufe.get(t.optInt("index"));
                        if (ruf == null) rufe.put(t.optInt("index"), ruf = new String[]{"", ""});
                        if (f != null) {
                            ruf[0] += f.isNull("name") ? "" : f.optString("name");
                            ruf[1] += f.isNull("arguments") ? "" : f.optString("arguments");
                        }
                    }
                    if (!wahl.isNull("finish_reason") && !wahl.optString("finish_reason").isEmpty()) grund = wahl.getString("finish_reason");
                    if (d.optJSONObject("timings") != null) {
                        zeiten = d.getJSONObject("timings");
                        if (grund == null) grund = "stop";
                    }
                }
            }
            if (stopp.get()) throw new IOException("abgebrochen");
            if (grund == null) throw new IOException("KI-Programm hat mitten in der Antwort aufgehört");
            if (!rufe.isEmpty()) {
                JSONArray alle = new JSONArray();
                for (String[] ruf : rufe.values()) {
                    JSONObject a;
                    try {
                        a = new JSONObject(ruf[1].isEmpty() ? "{}" : ruf[1]);
                    } catch (Exception e) {
                        a = new JSONObject();
                    }
                    alle.put(new JSONObject().put("function", new JSONObject().put("name", ruf[0]).put("arguments", a)));
                }
                raus.zeile(zeile(modell, new JSONObject().put("tool_calls", alle), new JSONObject()));
            }
            if (zeiten == null) zeiten = new JSONObject();
            JSONObject ende = new JSONObject().put("done", true).put("done_reason", "length".equals(grund) ? "length" : "stop")
                    .put("eval_count", zeiten.optInt("predicted_n")).put("eval_duration", (long) (zeiten.optDouble("predicted_ms", 0) * 1e6))
                    .put("prompt_eval_count", zeiten.optInt("prompt_n")).put("prompt_eval_duration", (long) (zeiten.optDouble("prompt_ms", 0) * 1e6));
            String letzte = zeile(modell, new JSONObject(), ende);
            raus.zeile(letzte);
            return new JSONObject(letzte);
        } finally {
            fertig.set(true);
            offen = null;
            c.disconnect();
        }
    }
}
