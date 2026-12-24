package de.devsven.jarvis;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.Intent;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.PowerManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * Zuhör-Modus im Hintergrund (setListen(true)): jeder gesprochene Satz wird erkannt (POST /stt) und nur mitgeschrieben
 * (POST /j/listen/add), auch bei ausgeschaltetem Display. Sagt man „Zuhören beenden“, wertet der Server aus und
 * der Dienst zeigt das Ergebnis als Benachrichtigung (Ended.ended).
 *
 * Wachwort im Hintergrund: hört mit, schneidet Sprache heraus (wie das HUD) und lässt sie vom eigenen Server
 * erkennen (POST /stt). Steckt das Wachwort drin, öffnet sich Jarvis und das HUD übernimmt (window.jarvisHeard).
 * Solange die App offen ist, pausiert es, dann hört das HUD selbst zu.
 */
final class WakeListener {
    private static final int RATE = 16000, CHUNK = 2048, BLOCK = 4;  // solange niemand spricht, 4 Stücke auf einmal lesen (Prozessor schläft dazwischen)
    private static final float CHUNK_MS = CHUNK * 1000f / RATE;
    private static final Pattern WAKE_RE = Pattern.compile(
            "(^|[\\s,.!?])(hey\\s+|hallo\\s+|okay\\s+|ok\\s+|he\\s+)?(jarvis|jarwis|jarvi|javis|jawis|jervis|dschar?[vw]is|tschar?[vw]is|schar?[vw]is|char?[vw]is|j\\.a\\.r\\.v\\.i\\.s\\.?)(?=$|[\\s,.!?:;])",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    interface Ended {
        /** Zuhör-Modus ist auf dem Server zu Ende (say = Ergebnis oder null, wenn er schon vorher beendet war). */
        void ended(String say);
    }

    private final Context ctx;
    /** Mikrofon weg oder Ruhezeit beginnt: der Dienst entscheidet neu. */
    private final Runnable neu;
    private final java.util.concurrent.ExecutorService sttQ = java.util.concurrent.Executors.newSingleThreadExecutor();
    private volatile boolean run, listen;
    private Ended onEnded;
    private Thread th;
    private PowerManager.WakeLock lock;

    WakeListener(Context c, Runnable neu) {
        ctx = c.getApplicationContext();
        this.neu = neu;
    }

    boolean running() {
        return run;
    }

    /** Zuhör-Modus statt Wachwort: alles mitschreiben, nichts beantworten. */
    void setListen(boolean on, Ended cb) {
        listen = on;
        onEnded = cb;
    }

    boolean listening() {
        return run && listen;
    }

    synchronized void start() {
        if (run) return;
        run = true;
        PowerManager.WakeLock l = ctx.getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "jarvis:wake");
        l.setReferenceCounted(false);
        l.acquire();
        lock = l;
        th = new Thread(() -> {
            try { loop(); } finally {
                // Endet das Zuhören von selbst (Mikrofon belegt, Fehler), darf das Handy nicht für immer wach gehalten werden
                l.release();
                synchronized (WakeListener.this) { if (th == Thread.currentThread()) { run = false; th = null; } }
            }
        }, "jarvis-wake");
        th.start();
    }

    synchronized void stop() {
        run = false;
        if (th != null) th.interrupt();
        th = null;
        if (lock != null) lock.release();
        lock = null;
    }

    private boolean aktiv() { return run && th == Thread.currentThread(); }

    @SuppressLint("MissingPermission")
    private AudioRecord mikro() {
        int min = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
        AudioRecord rec = null;
        try {
            // 2 Sekunden Puffer: nichts geht verloren, während ein Satz zur Erkennung geschickt wird
            rec = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, Math.max(min, RATE * 2 * 2));
            rec.startRecording();
            if (rec.getRecordingState() == AudioRecord.RECORDSTATE_RECORDING) return rec;
        } catch (Exception ignored) {}
        if (rec != null) rec.release();
        return null;
    }

    private void loop() {
        long pause = 1000;
        while (aktiv()) {
            AudioRecord rec = mikro();
            long t0 = System.currentTimeMillis();
            if (rec != null) {
                try {
                    if (!hoeren(rec)) return;
                } finally {
                    try { rec.stop(); } catch (Exception ignored) {}
                    rec.release();
                }
            }
            // Mikrofon belegt oder von Android getrennt: neu öffnen, mit immer längerer Pause (bis 1 Minute)
            if (System.currentTimeMillis() - t0 > 60_000) pause = 1000;
            try { Thread.sleep(pause); } catch (InterruptedException e) { return; }
            pause = Math.min(pause * 2, 60_000);
        }
    }

    /** Zuhören, bis gestoppt (false) oder das Mikrofon ausfällt (true). */
    private boolean hoeren(AudioRecord rec) {
        short[] buf = new short[CHUNK * BLOCK];
        List<short[]> pre = new ArrayList<>();
        List<short[]> seg = null;
        float noise = 0.004f, voiced = 0, silence = 0, sens = 1;
        long cfgT = 0;
        while (aktiv()) {
            int n = rec.read(buf, 0, seg == null && voiced == 0 ? buf.length : CHUNK);
            if (n <= 0) return true;  // Fehler (z. B. Mikrofon getrennt); früher drehte die Schleife hier mit voller Last leer
            long now = System.currentTimeMillis();
            if (now - cfgT > 5000 || now < cfgT) {  // Einstellungen nicht 8-mal pro Sekunde neu lesen
                cfgT = now;
                sens = listen ? listenSens() : sens();
                if (!listen && ruhe() > 0) { neu.run(); return false; }
            }
            if (MainActivity.visible) { pre.clear(); seg = null; voiced = 0; continue; }
            for (int o = 0; o < n; o += CHUNK) {
                short[] c = java.util.Arrays.copyOfRange(buf, o, Math.min(n, o + CHUNK));
                double sum = 0;
                for (short s : c) { double v = s / 32768.0; sum += v * v; }
                float rms = (float) Math.sqrt(sum / c.length);
                // Höhere Empfindlichkeit = leiser reicht (Vortrag, leise Sprache), aber nie unter dem Grundrauschen
                float thr = Math.max(0.012f / sens, noise * Math.max(1.4f, 3.2f / sens));
                if (seg == null) {
                    if (rms < thr) noise = noise * 0.97f + rms * 0.03f;
                    pre.add(c);
                    if (pre.size() > 12) pre.remove(0);
                    if (rms > thr) {
                        voiced += CHUNK_MS;
                        if (voiced >= 130) { seg = new ArrayList<>(pre); pre.clear(); silence = 0; }
                    } else voiced = 0;
                    continue;
                }
                seg.add(c);
                if (rms > thr * 0.7f) { silence = 0; voiced += CHUNK_MS; } else silence += CHUNK_MS;
                float segMs = seg.size() * CHUNK_MS;
                if (silence >= 850 || segMs >= (listen ? 20000 : 12000)) {
                    List<short[]> s = seg;
                    float v = voiced;
                    seg = null; voiced = 0; silence = 0;
                    if (v >= 350 / sens) {
                        // Zuhören: in Reihenfolge im Hintergrund erkennen, damit beim Warten auf den Server nichts verloren geht
                        if (listen) { byte[] w = wav(s); sttQ.execute(() -> note(w)); }
                        else check(s);
                    }
                }
            }
        }
        return false;
    }

    private JSONObject cfg() {
        try {
            return new JSONObject(Pin.prefs(ctx).getString("wake", "{}"));
        } catch (Exception e) {
            return new JSONObject();
        }
    }

    private float sens() {
        float s = (float) cfg().optDouble("sens", 1);
        return Math.min(4f, Math.max(0.5f, s));
    }

    /** Mikrofon-Profil fürs Zuhören/Meeting aus dem HUD (Empfindlichkeit 0,5 bis 4). */
    private float listenSens() {
        float s = (float) cfg().optDouble("ls", 1);
        return Math.min(4f, Math.max(0.5f, s));
    }

    /** Verstärkung, die der Server auf leise Sprache anwendet (1 bis 8). */
    private String gain(boolean forListen) {
        double g = cfg().optDouble(forListen ? "lg" : "gain", 1);
        return String.valueOf(Math.min(8, Math.max(1, Math.round(g))));
    }

    /** Minuten bis zum Ende der Ruhezeit aus dem HUD (z. B. 22:00 bis 07:00), 0 = gerade keine. */
    int ruhe() {
        JSONObject c = cfg();
        Calendar now = Calendar.getInstance();
        return new Ruhezeit(c.optString("quietFrom", ""), c.optString("quietTo", "")).rest(now.get(Calendar.HOUR_OF_DAY) * 60 + now.get(Calendar.MINUTE));
    }

    private void check(List<short[]> seg) {
        try {
            JSONObject c = cfg();
            String word = c.optString("word", "Jarvis");
            Net.Result r = Net.multipart(ctx, "/stt", new String[]{"language", "de", "hotword", word,
                            "sens", String.valueOf(sens()), "gain", gain(false)},
                    "file", "wake.wav", "audio/wav", wav(seg));
            if (r.code != 200) return;
            JSONObject j = new JSONObject(r.body);
            String text = j.optString("text", "").trim();
            if (text.isEmpty() || !matches(text, word, c.optJSONArray("variants"))) return;
            if (MainActivity.visible) return;
            JSONObject meta = new JSONObject();
            meta.put("peak", j.optDouble("peak", 0));
            meta.put("conf", j.optDouble("conf", -1));
            Intent i = new Intent(ctx, MainActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP)
                    .putExtra("heard", text).putExtra("meta", meta.toString()).putExtra("key", Pin.secret(ctx));
            ctx.startActivity(i);
        } catch (Exception ignored) {
            // Server kurz nicht erreichbar: nächster Versuch beim nächsten Satz
        }
    }

    /** Zuhör-Modus: Satz erkennen lassen und mitschreiben. */
    private void note(byte[] wav) {
        if (!listen) return;
        try {
            Net.Result r = Net.multipart(ctx, "/stt", new String[]{"language", "de", "sens", String.valueOf(listenSens()), "gain", gain(true)},
                    "file", "zuhoeren.wav", "audio/wav", wav);
            if (r.code != 200) return;
            String text = new JSONObject(r.body).optString("text", "").trim();
            if (noise(text) || !listen) return;
            JSONObject b = new JSONObject().put("text", text).put("src", "voice-bg")
                    .put("tz", java.util.TimeZone.getDefault().getID());
            Net.Result a = Net.json(ctx, "/j/listen/add", b.toString(), 180000);
            JSONObject j = a.body.isEmpty() ? new JSONObject() : new JSONObject(a.body);
            Ended cb = onEnded;
            if ("stop".equals(j.optString("listen"))) {
                listen = false;
                if (cb != null) cb.ended(j.optString("say", "Zuhör-Modus beendet."));
            } else if (a.code == 409) {
                listen = false;
                if (cb != null) cb.ended(null);
            }
        } catch (Exception ignored) {
            // Server kurz weg: dieser Satz fehlt, die nächsten kommen wieder an
        }
    }

    /** Satzfetzen, die die Spracherkennung aus Stille macht (wie im HUD). */
    static boolean noise(String t) {
        if (t.replaceAll("[^\\p{L}\\p{N}]", "").length() < 3) return true;
        return Pattern.compile("^(untertitel|vielen dank fürs zuschauen|danke fürs zuschauen|copyright)", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE)
                .matcher(t).find();
    }

    private static String norm(String s) {
        String n = Normalizer.normalize(s.toLowerCase(Locale.ROOT), Normalizer.Form.NFC);
        return n.replaceAll("[.'-]", "");
    }

    /** Grobe Vorprüfung, die genaue Prüfung macht danach das HUD. */
    static boolean matches(String text, String word, JSONArray variants) {
        if (word.trim().isEmpty() || word.trim().equalsIgnoreCase("jarvis")) {
            if (WAKE_RE.matcher(text).find()) return true;
        }
        String w = norm(word.trim());
        int tol = w.length() >= 7 ? 2 : w.length() >= 4 ? 1 : 0;
        String[] toks = text.split("[^\\p{L}\\p{N}.'-]+");
        int nw = Math.max(1, word.trim().split("\\s+").length);
        for (int k = 0; k + nw <= toks.length; k++) {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < nw; i++) { if (i > 0) sb.append(' '); sb.append(toks[k + i]); }
            if (lev(norm(sb.toString()), w) <= tol) return true;
        }
        if (variants != null) {
            for (int i = 0; i < variants.length(); i++) {
                String v = variants.optString(i, "");
                if (v.isEmpty()) continue;
                try {
                    if (Pattern.compile("(^|[^\\p{L}])(" + v + ")(?=$|[^\\p{L}])", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE)
                            .matcher(text).find()) return true;
                } catch (Exception ignored) {}
            }
        }
        return false;
    }

    private static int lev(String a, String b) {
        int[][] d = new int[a.length() + 1][b.length() + 1];
        for (int i = 0; i <= a.length(); i++) d[i][0] = i;
        for (int j = 0; j <= b.length(); j++) d[0][j] = j;
        for (int i = 1; i <= a.length(); i++)
            for (int j = 1; j <= b.length(); j++)
                d[i][j] = Math.min(Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1), d[i - 1][j - 1] + (a.charAt(i - 1) == b.charAt(j - 1) ? 0 : 1));
        return d[a.length()][b.length()];
    }

    private static byte[] wav(List<short[]> chunks) {
        int total = 0;
        for (short[] c : chunks) total += c.length;
        ByteArrayOutputStream o = new ByteArrayOutputStream(44 + total * 2);
        int dataLen = total * 2;
        writeStr(o, "RIFF"); writeInt(o, 36 + dataLen); writeStr(o, "WAVE"); writeStr(o, "fmt ");
        writeInt(o, 16); writeShort(o, 1); writeShort(o, 1); writeInt(o, RATE); writeInt(o, RATE * 2);
        writeShort(o, 2); writeShort(o, 16); writeStr(o, "data"); writeInt(o, dataLen);
        for (short[] c : chunks) for (short s : c) writeShort(o, s);
        return o.toByteArray();
    }

    private static void writeStr(ByteArrayOutputStream o, String s) {
        for (int i = 0; i < s.length(); i++) o.write(s.charAt(i));
    }

    private static void writeInt(ByteArrayOutputStream o, int v) {
        o.write(v); o.write(v >> 8); o.write(v >> 16); o.write(v >> 24);
    }

    private static void writeShort(ByteArrayOutputStream o, int v) {
        o.write(v); o.write(v >> 8);
    }
}
