package de.devsven.jarvis.helfer;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Cluster-Helfer fürs Handy: meldet dem Jarvis-Server freie Rechenleistung, holt Aufträge ab (Texterkennung, Aufnahmen abschreiben, KI-Antworten)
 * und schickt das Ergebnis zurück. Das Handy wird nie von außen angesprochen, es fragt selbst nach.
 * Gegenstück am Server: hud_server.py „Leitung zu den Helfern“, gleiche Regeln wie assets/jarvis_cluster.py.
 * Ohne Android-Klassen, damit tests/handy_test.py genau diesen Code gegen den echten Server laufen lassen kann.
 */
final class Kern {
    /** Alles, was vom Gerät kommt. */
    interface Geraet {
        /** Messwerte für die Anzeige (cpu, ram_gb …), Namen wie in jarvis_cluster.py. */
        JSONObject werte() throws Exception;

        /** Warum gerade nicht gerechnet werden darf (zu warm, nicht am Strom …), "" = alles gut. */
        String grund();

        int kerne();

        /** Nur die starken Kerne. Ein Sprachmodell wird langsamer, wenn die schwachen Stromspar-Kerne mitrechnen. */
        int schnelleKerne();

        long freiMb();

        /** Es gibt eine neuere App-Version. jetzt: Der Server will sie sofort („Aktualisiere alles“). */
        void update(String version, String url, boolean jetzt);
    }

    /** Merkt sich Werte über Neustarts. */
    interface Speicher {
        String lies(String k, String sonst);

        void merke(String k, String v);
    }

    /** Die eigentliche Arbeit. stopp wird gesetzt, wenn niemand das Ergebnis mehr braucht. */
    interface Rechner {
        boolean kannOcr();

        boolean kannWhisper();

        String ocr(byte[] bild, AtomicBoolean stopp) throws Exception;

        /** pcm: 16 kHz, 16 Bit, mono. probe = nur kurz messen. */
        String abschrift(File modell, byte[] pcm, String sprache, int threads, boolean probe, AtomicBoolean stopp) throws Exception;

        /** Modell aus dem Speicher nehmen. */
        void frei();
    }

    static final class Abbruch extends Exception {
        Abbruch(String grund) {
            super(grund);
        }
    }

    /** Stille ist schneller als Sprache, darum 20 statt 30 s. Langsamer hilft nicht: Bis das Handy fertig ist, hat der Server das Stück längst selbst abgeschrieben. */
    static final double PROBE_MAX_S = 20;
    static final int STANDARD_ANTEIL = 75;
    /** KI: Unter 1 Token pro Sekunde wäre selbst eine kurze Zusammenfassung erst nach Minuten fertig. */
    static final double KI_MIN = 1.0;
    static final int KI_CTX = 8192;
    static long kiRuheMs = 300_000, kiPauseMs = 600_000;
    private static final String KI_PROBE = "Jarvis ist ein Assistent für zu Hause. Er läuft auf einem eigenen Server, merkt sich, was im Haushalt wichtig ist, und beantwortet Fragen "
            + "per Sprache oder Text. Mehrere Geräte rechnen gemeinsam: der Server, ein PC mit Grafikkarte und alte Handys, die sonst in der Schublade lägen. Jedes Gerät übernimmt, "
            + "was es gut kann. Der PC schreibt lange Antworten, die Handys lesen Text aus Bildern und schreiben Aufnahmen ab. Damit kein Gerät Schaden nimmt, macht es eine Pause, "
            + "sobald es zu warm wird, und rechnet nur am Strom. Fällt ein Gerät aus, übernimmt ein anderes die angefangene Arbeit. Die Geräte melden sich selbst beim Server und "
            + "fragen nach Arbeit, von außen ist keines erreichbar. Neue Modelle lädt jedes Gerät selbst und prüft sie mit einer Prüfsumme, bevor es sie benutzt. Wie schnell ein "
            + "Gerät rechnet, misst es einmal selbst. Der Server gibt ihm danach nur Arbeit, für die es schnell genug ist.";

    final Protokoll log;
    private final Geraet geraet;
    private final Speicher speicher;
    private final Rechner rechner;
    private final Modelle modelle;
    private final Ki ki;
    private final String name;
    private final Object weck = new Object();
    private volatile boolean halt;
    private volatile AtomicBoolean arbeit;          // läuft gerade ein Auftrag? darin: stopp
    private volatile String art = "", abbruch = "", grund = "", wunsch = "", wunschKi = "", wunschKlein = "", wunschMini = "", kiGrund = "", verbindung = "noch nicht verbunden";
    private volatile long verbunden, zuletztGerechnet;
    private volatile Thread lader, kiLader;
    private volatile long ladePause, kiPause, kiZuletzt;
    private int erledigt;
    private String gemeldet = "";

    Kern(Protokoll log, Geraet geraet, Speicher speicher, Rechner rechner, Ki ki, File modellOrdner, String name) {
        this.ki = ki;
        this.log = log;
        this.geraet = geraet;
        this.speicher = speicher;
        this.rechner = rechner;
        this.modelle = new Modelle(modellOrdner);
        this.name = name;
    }

    // ---- Einstellungen ----
    boolean eingerichtet() {
        return !speicher.lies("url", "").isEmpty() && !speicher.lies("token", "").isEmpty();
    }

    void einrichten(String url, String fp, String id, String token) {
        speicher.merke("url", url);
        speicher.merke("fp", fp == null ? "" : fp);
        speicher.merke("id", id);
        speicher.merke("token", token);
        verbunden = 0;   // die alte Verbindung zählt nicht für den neuen Schlüssel
        verbindung = "verbindet sich";
        log.zeile("Eingerichtet für " + url);
        wecken();
    }

    private String zugang() {
        return speicher.lies("url", "") + speicher.lies("fp", "") + speicher.lies("token", "");
    }

    /** Kurzer Fingerabdruck des Schlüssels: Daran sieht Jarvis am USB-Kabel, dass der neue angekommen ist, ohne ihn zu verraten. */
    String kennung() {
        String t = speicher.lies("token", "");
        if (t.isEmpty()) return "";
        try {
            byte[] h = java.security.MessageDigest.getInstance("SHA-256").digest(t.getBytes("UTF-8"));
            StringBuilder b = new StringBuilder();
            for (int i = 0; i < 6; i++) b.append(String.format("%02x", h[i]));
            return b.toString();
        } catch (Exception e) {
            return "";
        }
    }

    boolean an() {
        return !"0".equals(speicher.lies("an", "1"));
    }

    int anteil() {
        try {
            return Math.max(10, Math.min(100, Integer.parseInt(speicher.lies("anteil", "" + STANDARD_ANTEIL))));
        } catch (NumberFormatException e) {
            return STANDARD_ANTEIL;
        }
    }

    private long ts() {
        try {
            return Long.parseLong(speicher.lies("ts", "0"));
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    /** Am Handy umgestellt: ts = jetzt, dann gilt es auch am Server. */
    void setzen(boolean an, int anteil, long ts) {
        speicher.merke("an", an ? "1" : "0");
        speicher.merke("anteil", "" + Math.max(10, Math.min(100, anteil)));
        speicher.merke("ts", "" + ts);
        log.zeile(an ? "Mitrechnen ist an, höchstens " + anteil() + " % der Kerne" : "Mitrechnen ist aus");
        if (!an) abbrechen("ausgeschaltet");
        wecken();
    }

    int threads() {
        return Math.max(1, Math.min(8, Math.round(geraet.kerne() * anteil() / 100f)));
    }

    // ---- KI ----
    private int threadsKi() {
        return Math.max(1, Math.min(threads(), geraet.schnelleKerne()));
    }

    private double zahl(String k) {
        try {
            return Double.parseDouble(speicher.lies(k, "0"));
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    /** Das Sprachmodell, mit dem dieses Handy rechnet: geladen, geprüft und schnell genug. "" = keins. */
    String kiName() {
        String n = speicher.lies("ki.modell", "");
        return ki != null && ki.da() && Modelle.KI.containsKey(n) && modelle.da(n) && zahl("ki.tempo." + n) >= KI_MIN ? n : "";
    }

    // ---- Anzeige ----
    String zustand() {
        return !an() ? "aus" : !grund.isEmpty() ? "platz" : arbeit != null ? "rechnet" : "bereit";
    }

    String zustandText() {
        if (!eingerichtet()) return "Noch nicht mit Jarvis verbunden";
        switch (zustand()) {
            case "aus": return "Mitrechnen ist aus";
            case "platz": return grund;
            case "rechnet": return "ocr".equals(art) ? "Liest Text aus einem Bild" : "ki".equals(art) ? "Schreibt eine KI-Antwort" : "Schreibt eine Aufnahme ab";
            default: return "Bereit, wartet auf Arbeit";
        }
    }

    boolean steht() {
        return verbunden > 0;
    }

    String verbindung() {
        return verbindung;
    }

    int erledigt() {
        return erledigt;
    }

    // ---- Ablauf ----
    void start() {
        faden(this::holen, "helfer");
        faden(this::wache, "helfer-wache");
    }

    void ende() {
        halt = true;
        abbrechen("App wird beendet");
        if (ki != null) ki.ende();
        wecken();
    }

    void wecken() {
        synchronized (weck) {
            weck.notifyAll();
        }
    }

    private void warte(long ms) {
        synchronized (weck) {
            if (halt) return;
            try {
                weck.wait(ms);
            } catch (InterruptedException e) {
                halt = true;
            }
        }
    }

    private static Thread faden(Runnable r, String n) {
        Thread t = new Thread(r, n);
        t.setDaemon(true);
        t.start();
        return t;
    }

    private void abbrechen(String warum) {
        AtomicBoolean a = arbeit;
        if (a != null) {
            abbruch = warum;
            a.set(true);
        }
    }

    /** Alle 2 s: zu warm, Stecker weg, Speicher knapp? Dann sofort aufhören. */
    private void wache() {
        while (!halt) {
            String g;
            try {
                g = geraet.grund();
            } catch (Exception e) {
                g = "Gerätewerte nicht lesbar";
            }
            if (!g.equals(grund)) {
                // Zahlen im Text (Temperatur) ändern sich dauernd, die Konsole soll nur neue Gründe zeigen
                if (!ohneZahlen(g).equals(ohneZahlen(grund))) log.zeile(g.isEmpty() ? "Wieder frei zum Rechnen" : "Pause: " + g);
                boolean vorher = grund.isEmpty();
                grund = g;
                if (vorher && !g.isEmpty()) {
                    abbrechen(g);
                    if (ki != null && ki.laeuft()) {   // zu warm oder Stecker weg: sofort ganz aufhören, nicht erst die Antwort fertig schreiben
                        ki.ende();
                        log.zeile("KI-Modell aus dem Speicher genommen");
                    }
                }
                wecken();
            }
            if (arbeit == null && zuletztGerechnet > 0 && System.currentTimeMillis() - zuletztGerechnet > 120_000) {
                zuletztGerechnet = 0;
                rechner.frei();   // nach 2 Minuten ohne Arbeit gehört der Speicher wieder dem Handy
            }
            if (ki != null && arbeit == null && ki.laeuft() && System.currentTimeMillis() - kiZuletzt > kiRuheMs) {
                ki.ende();
                log.zeile("KI-Modell aus dem Speicher genommen");
            }
            try {
                Thread.sleep(2000);
            } catch (InterruptedException e) {
                return;
            }
        }
    }

    private static String ohneZahlen(String s) {
        return s.replaceAll("[0-9]+", "");
    }

    JSONObject status() throws Exception {
        JSONObject s = geraet.werte();
        String kn = kiName(), km = speicher.lies("ki.modell", "");
        JSONObject probe = new JSONObject();
        for (String n : modelle.fertig()) if (probe(n) > 0) probe.put(n, probe(n));
        s.put("whisper_probe", probe);
        s.put("id", speicher.lies("id", "")).put("name", name).put("art", "handy").put("zustand", zustand()).put("grund", grund)
                .put("an", an()).put("anteil", anteil()).put("ts", ts()).put("kerne", geraet.kerne()).put("threads", threads())
                .put("gpus", new JSONArray()).put("gpu", JSONObject.NULL).put("gpu_jarvis", 0).put("vram_gb", 0).put("vram_belegt_gb", 0)
                .put("ki", !kn.isEmpty()).put("ki_eigen", false).put("modelle", kn.isEmpty() ? new JSONObject() : new JSONObject().put(kn, "gguf"))
                .put("ki_tempo", zahl("ki.tempo." + km)).put("ki_lesen", zahl("ki.lesen." + km)).put("ki_grund", kiGrund).put("ki_ctx", KI_CTX).put("ocr", rechner.kannOcr())
                .put("whisper", new JSONArray(schnellGenug())).put("jobs", new JSONArray(arbeit == null ? new ArrayList<String>() : java.util.Arrays.asList(art)))
                .put("erledigt", erledigt).put("konsole", new JSONArray(log.letzte(40)));
        return s;
    }

    /** Nur Modelle, die hier schneller als Echtzeit laufen. */
    private List<String> schnellGenug() {
        List<String> l = new ArrayList<>();
        if (rechner.kannWhisper()) for (String n : modelle.fertig()) if (probe(n) > 0 && probe(n) <= PROBE_MAX_S) l.add(n);
        return l;
    }

    private double probe(String modell) {
        try {
            return Double.parseDouble(speicher.lies("probe." + modell, "0"));
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    private boolean frei() {
        return an() && grund.isEmpty() && arbeit == null;
    }

    private void holen() {
        long pause = 5000;
        Netz netz = null;
        String fuer = "";
        while (!halt) {
            if (!eingerichtet()) {
                verbindung = "noch nicht eingerichtet";
                warte(3000);
                continue;
            }
            try {
                String neu = zugang();
                if (netz == null || !neu.equals(fuer)) {
                    netz = new Netz(speicher.lies("url", ""), speicher.lies("fp", ""), speicher.lies("id", ""), speicher.lies("token", ""));
                    fuer = neu;
                }
                boolean f = frei();
                JSONObject r = netz.post("/j/cluster/holen", new JSONObject().put("status", status())
                        .put("annehmen", new JSONObject().put("ki", f && !kiName().isEmpty() ? 1 : 0).put("cpu", f ? 1 : 0)).put("warten", f ? 8 : 4), 60_000);
                if (!fuer.equals(zugang())) continue;   // inzwischen neu eingerichtet
                if (verbunden == 0) melde("Mit Jarvis verbunden");
                verbunden = System.currentTimeMillis();
                verbindung = "verbunden";
                gemeldet = "";
                pause = 5000;
                JSONObject e = r.optJSONObject("einst");
                if (e != null && e.optLong("ts") > ts()) setzen(e.optBoolean("an", true), e.optInt("anteil", anteil()), e.optLong("ts"));
                JSONObject w = r.optJSONObject("wunsch");
                wunsch = w == null ? "" : w.optString("whisper", "");
                wunschKi = w == null ? "" : w.optString("ki", "");
                wunschKlein = w == null ? "" : w.optString("ki_klein", "");
                wunschMini = w == null ? "" : w.optString("ki_mini", "");
                modellPflege();
                kiPflege();
                JSONObject app = r.optJSONObject("app");
                if (app != null && !app.optString("version").isEmpty()) geraet.update(app.optString("version"), app.optString("url"), app.optBoolean("jetzt"));
                JSONArray jobs = r.optJSONArray("jobs");
                for (int i = 0; jobs != null && i < jobs.length(); i++) starten(jobs.getJSONObject(i), netz);
                if (!f && (jobs == null || jobs.length() == 0)) warte(1000);
            } catch (Exception e) {
                if (!fuer.equals(zugang())) continue;
                int code = e instanceof Netz.Fehler ? ((Netz.Fehler) e).code : 0;
                verbunden = 0;
                verbindung = code == 401 || code == 403 ? "Jarvis kennt dieses Handy nicht mehr. Bitte neu einrichten (USB-Kabel)."
                        : code == 404 ? "Der Cluster ist am Server ausgeschaltet"
                        : "Server nicht erreichbar";
                melde(verbindung + (code == 0 ? " (" + kurz(e) + ")" : ""));
                warte(code == 401 || code == 403 || code == 404 ? 300_000 : pause);
                pause = Math.min(60_000, pause * 17 / 10);
            }
        }
    }

    private void melde(String s) {
        if (!s.equals(gemeldet)) log.zeile(s);
        gemeldet = s;
    }

    static String kurz(Throwable e) {
        String m = e.getMessage() == null ? "" : e.getMessage();
        return e.getClass().getSimpleName() + (m.isEmpty() ? "" : ": " + (m.length() > 160 ? m.substring(0, 160) : m));
    }

    /** Fehlt das gewünschte Whisper-Modell, einmal laden und messen. Der Server wünscht es sich nur, wenn es lange Aufnahmen gibt. */
    private synchronized void modellPflege() {
        final String m = wunsch;
        if (m.isEmpty() || !rechner.kannWhisper() || !Modelle.ALLE.containsKey(m) || probe(m) > 0 && modelle.da(m) || lader != null || kiLader != null || !an() || !grund.isEmpty()
                || System.currentTimeMillis() < ladePause) return;
        if (geraet.freiMb() < Modelle.ALLE.get(m).ramMb) {
            log.zeile("Für die Spracherkennung „" + m + "“ hat dieses Handy zu wenig freien Speicher, es hilft bei Texterkennung");
            ladePause = System.currentTimeMillis() + 6 * 3600_000L;
            return;
        }
        lader = faden(() -> {
            try {
                modelle.laden(m, log, () -> !halt && an() && grund.isEmpty());
                AtomicBoolean stopp = new AtomicBoolean();
                if (!belegen(stopp, "abschrift")) throw new Abbruch("Messen später, gerade läuft ein Auftrag");
                try {
                    long t0 = System.nanoTime();
                    rechner.abschrift(modelle.datei(m), new byte[30 * 32000], "de", threads(), true, stopp);
                    double s = (System.nanoTime() - t0) / 1e9;
                    if (stopp.get()) throw new Abbruch(abbruch);
                    speicher.merke("probe." + m, String.format(Locale.ROOT, "%.2f", Math.max(0.01, s)));
                    log.zeile(String.format(Locale.GERMANY, "Spracherkennung „%s“: 30 s Ton in %.1f s, ", m, s)
                            + (s <= PROBE_MAX_S ? "dieses Handy schreibt jetzt Aufnahmen mit ab" : "zu langsam, dieses Handy hilft nur bei Texterkennung"));
                } finally {
                    arbeit = null;
                    zuletztGerechnet = System.currentTimeMillis();
                }
            } catch (Throwable e) {
                ladePause = System.currentTimeMillis() + 10 * 60_000L;
                log.zeile("Spracherkennung „" + m + "“: " + (e instanceof Abbruch ? e.getMessage() : kurz(e)));
            } finally {
                lader = null;
                wecken();
            }
        }, "helfer-modell");
    }

    /** Wünscht sich der Server ein Sprachmodell und hat dieses Handy genug Arbeitsspeicher: einmal laden, prüfen und messen. */
    /** Welches Modell dieses Handy nimmt: das gewünschte, wenn es in den Arbeitsspeicher passt, sonst das kleinere.
     *  Einmal gemessen bleibt es dabei. Vom kleinen wechselt es nur zum großen, wenn dafür reichlich frei ist. */
    private String kiWahl() {
        List<String> w = new ArrayList<>();   // vom größten zum kleinsten
        for (String n : new String[]{wunschKi, wunschKlein, wunschMini}) if (Modelle.KI.containsKey(n) && !w.contains(n)) w.add(n);
        if (w.isEmpty()) return "";
        long frei = geraet.freiMb();
        String fest = speicher.lies("ki.modell", "");
        int f = w.indexOf(fest);
        if (f >= 0 && zahl("ki.tempo." + fest) > 0) {   // gemessen: bleibt, außer ein größeres passt jetzt bequem
            for (int i = 0; i < f; i++) if (frei >= Modelle.KI.get(w.get(i)).ramMb) return w.get(i);
            return fest;
        }
        for (String n : w) if (frei >= Modelle.KI.get(n).sparMb) return n;
        return w.get(w.size() - 1);
    }

    /** Sparsam laden, wenn für die schnelle Art nicht genug frei ist. Läuft das Programm schon, zählt sein eigener Speicher nicht als frei. */
    private boolean sparsam(String m) {
        Modelle.Modell x = Modelle.KI.get(m);
        return x != null && !ki.laeuft() && geraet.freiMb() < x.ramMb;
    }

    private synchronized void kiPflege() {
        final String m = kiWahl();
        if (m.isEmpty() || ki == null || !ki.da() || !Modelle.KI.containsKey(m) || kiLader != null || lader != null || !an() || !grund.isEmpty()
                || System.currentTimeMillis() < kiPause || modelle.da(m) && zahl("ki.tempo." + m) > 0) return;
        long frei = geraet.freiMb();
        int braucht = Modelle.KI.get(m).sparMb;
        if (!m.equals(speicher.lies("ki.modell", ""))) speicher.merke("ki.modell", m);
        if (frei < braucht) {
            String g = String.format(Locale.GERMANY, "zu wenig freien Arbeitsspeicher (%.1f von %.1f GB)", frei / 1024.0, braucht / 1024.0);
            if (!ohneZahlen(g).equals(ohneZahlen(kiGrund))) log.zeile("Für das KI-Modell „" + m + "“ hat dieses Handy " + g + ", es hilft bei Texterkennung und Aufnahmen");
            kiGrund = g;
            kiPause = System.currentTimeMillis() + kiPauseMs;
            return;
        }
        kiLader = faden(() -> {
            try {
                modelle.laden(m, log, () -> !halt && an() && grund.isEmpty());
                AtomicBoolean stopp = new AtomicBoolean();
                if (!belegen(stopp, "ki")) throw new Abbruch("Messen später, gerade läuft ein Auftrag");
                try {
                    log.zeile("KI-Modell „" + m + "“ wird gemessen (" + threadsKi() + " Kerne)");
                    ki.start(modelle.datei(m), m, threadsKi(), KI_CTX, sparsam(m), stopp);
                    JSONObject e = ki.frage(new JSONObject().put("model", m).put("think", false).put("options", new JSONObject().put("temperature", 0).put("num_predict", 48))
                            .put("messages", new JSONArray().put(new JSONObject().put("role", "system").put("content", KI_PROBE))
                                    .put(new JSONObject().put("role", "user").put("content", "Fasse das in drei Sätzen zusammen."))), z -> { }, stopp);
                    if (stopp.get()) throw new Abbruch(abbruch);
                    double schreibt = e.optLong("eval_duration") > 0 ? e.optInt("eval_count") / (e.optLong("eval_duration") / 1e9) : 0;
                    double liest = e.optLong("prompt_eval_duration") > 0 ? e.optInt("prompt_eval_count") / (e.optLong("prompt_eval_duration") / 1e9) : 0;
                    if (e.optInt("eval_count") < 8 || schreibt <= 0) throw new java.io.IOException("Messung ohne Ergebnis");
                    speicher.merke("ki.lesen." + m, String.format(Locale.ROOT, "%.1f", liest));
                    speicher.merke("ki.tempo." + m, String.format(Locale.ROOT, "%.2f", Math.max(0.01, schreibt)));
                    kiGrund = schreibt >= KI_MIN ? "" : String.format(Locale.GERMANY, "zu langsam (%.1f Token pro Sekunde)", schreibt);
                    log.zeile(String.format(Locale.GERMANY, "KI-Modell „%s“: liest %.0f und schreibt %.1f Token pro Sekunde, ", m, liest, schreibt)
                            + (schreibt >= KI_MIN ? "dieses Handy übernimmt jetzt Hintergrund-Arbeit" : "zu langsam, dieses Handy hilft bei Texterkennung und Aufnahmen"));
                } finally {
                    arbeit = null;
                    zuletztGerechnet = kiZuletzt = System.currentTimeMillis();
                }
            } catch (Throwable e) {
                kiPause = System.currentTimeMillis() + kiPauseMs;
                if (!(e instanceof Abbruch)) {
                    kiGrund = kurz(e);
                    ki.ende();
                }
                log.zeile("KI-Modell „" + m + "“: " + (e instanceof Abbruch ? e.getMessage() : kurz(e)));
            } finally {
                kiLader = null;
                wecken();
            }
        }, "helfer-ki-modell");
    }

    private void kiAuftrag(JSONObject j, String id, Netz netz, final AtomicBoolean stopp) {
        long t0 = System.nanoTime();
        try {
            if (!grund.isEmpty()) throw new Abbruch(grund);
            final JSONObject body = j.optJSONObject("body");
            final String m = body == null ? "" : body.optString("model");
            if (!"/api/chat".equals(j.optString("pfad")) || m.isEmpty() || !m.equals(kiName())) throw new Abbruch("Modell fehlt hier");
            JSONObject o = body.optJSONObject("options");
            if (o != null && o.optInt("num_ctx") > KI_CTX) throw new Abbruch("zu lang für dieses Gerät");
            log.zeile("KI-Antwort gestartet (" + m + ")");
            final List<String> teile = new ArrayList<>();
            final Throwable[] f = new Throwable[1];
            final JSONObject[] ende = new JSONObject[1];
            Thread t = faden(() -> {
                try {
                    ki.start(modelle.datei(m), m, threadsKi(), KI_CTX, sparsam(m), stopp);
                    ende[0] = ki.frage(body, z -> {
                        synchronized (teile) {
                            teile.add(z);
                        }
                    }, stopp);
                } catch (Throwable e) {
                    f[0] = e;
                }
            }, "helfer-ki");
            long puls = System.currentTimeMillis();
            while (!stopp.get()) {
                t.join(500);
                boolean lebt = t.isAlive();
                JSONArray raus;
                synchronized (teile) {
                    raus = new JSONArray(teile);
                    teile.clear();
                }
                if (raus.length() > 0 || lebt && System.currentTimeMillis() - puls > 2000) {   // Text weitergeben oder Lebenszeichen, der Server sagt dabei, ob er es noch braucht
                    puls = System.currentTimeMillis();
                    JSONObject p = antwort(id);
                    if (raus.length() > 0) p.put("teile", raus);
                    if (netz.post("/j/cluster/ergebnis", p, 20_000).optBoolean("stop")) {
                        abbruch = "nicht mehr gebraucht";
                        stopp.set(true);
                    }
                }
                if (!lebt) break;
            }
            if (stopp.get()) {
                t.join(5000);
                throw new Abbruch(abbruch.isEmpty() ? "abgebrochen" : abbruch);
            }
            if (f[0] != null) throw f[0];
            double s = (System.nanoTime() - t0) / 1e9;
            netz.post("/j/cluster/ergebnis", antwort(id).put("fertig", true).put("sek", Math.round(s * 100) / 100.0), 60_000);
            erledigt++;
            JSONObject e = ende[0] == null ? new JSONObject() : ende[0];
            log.zeile(String.format(Locale.GERMANY, "KI-Antwort fertig in %.0f s, %d Token gelesen, %d geschrieben", s, e.optInt("prompt_eval_count"), e.optInt("eval_count")));
        } catch (Throwable e) {
            boolean weg = e instanceof Abbruch;
            if (!weg) ki.ende();
            log.zeile("KI-Antwort" + (weg ? " zurückgegeben: " + e.getMessage() : ": " + kurz(e)));
            try {
                netz.post("/j/cluster/ergebnis", antwort(id).put(weg ? "zurueck" : "fehler", weg ? e.getMessage() : kurz(e)), 20_000);
            } catch (Exception ignored) {
                // der Server merkt nach 15 s selbst, dass nichts mehr kommt
            }
        } finally {
            zuletztGerechnet = kiZuletzt = System.currentTimeMillis();
            arbeit = null;
            wecken();
        }
    }

    private void starten(final JSONObject j, final Netz netz) {
        final String id = j.optString("id"), a = j.optString("art");
        if (!id.matches("[0-9a-f]{8,32}") || !a.equals("ocr") && !a.equals("abschrift") && !a.equals("ki")) return;
        final AtomicBoolean stopp = new AtomicBoolean();
        if (!belegen(stopp, a)) {   // kam gleichzeitig mit dem Messen eines Modells
            faden(() -> {
                try {
                    netz.post("/j/cluster/ergebnis", antwort(id).put("zurueck", "gerade beschäftigt"), 20_000);
                } catch (Exception ignored) {
                    // der Server merkt es nach 15 s selbst
                }
            }, "helfer-zurueck");
            return;
        }
        if (a.equals("ki")) faden(() -> kiAuftrag(j, id, netz, stopp), "helfer-auftrag");
        else faden(() -> auftrag(j, id, a, netz, stopp), "helfer-auftrag");
    }

    /** Immer nur eine Arbeit gleichzeitig. */
    private synchronized boolean belegen(AtomicBoolean stopp, String was) {
        if (arbeit != null) return false;
        abbruch = "";
        art = was;
        arbeit = stopp;
        return true;
    }

    private void auftrag(JSONObject j, String id, String a, Netz netz, final AtomicBoolean stopp) {
        long t0 = System.nanoTime();
        String was = a.equals("ocr") ? "Texterkennung" : "Abschrift";
        try {
            if (!grund.isEmpty()) throw new Abbruch(grund);
            byte[] daten = netz.get("/j/cluster/daten?job=" + id + "&helfer=" + speicher.lies("id", ""), 200 << 20);
            log.zeile(was + " gestartet (" + (a.equals("ocr") ? daten.length / 1024 + " KB Bild" : daten.length / 32000 + " s Ton") + ")");
            final String m = j.optString("modell"), sprache = j.isNull("sprache") ? "" : j.optString("sprache");
            if (a.equals("abschrift") && !modelle.da(m)) throw new Abbruch("Modell fehlt hier");
            final String[] text = new String[1];
            final Throwable[] f = new Throwable[1];
            Thread t = faden(() -> {
                try {
                    text[0] = a.equals("ocr") ? rechner.ocr(daten, stopp) : rechner.abschrift(modelle.datei(m), daten, sprache, threads(), false, stopp);
                } catch (Throwable e) {
                    f[0] = e;
                }
            }, "helfer-rechnen");
            long puls = System.currentTimeMillis();
            while (t.isAlive()) {
                t.join(200);
                if (stopp.get()) break;
                if (t.isAlive() && System.currentTimeMillis() - puls > 2000) {   // Lebenszeichen, der Server sagt dabei, ob er es noch braucht
                    puls = System.currentTimeMillis();
                    if (netz.post("/j/cluster/ergebnis", antwort(id), 20_000).optBoolean("stop")) {
                        abbruch = "nicht mehr gebraucht";
                        stopp.set(true);
                    }
                }
            }
            if (stopp.get()) {
                t.join(20_000);   // whisper.cpp hört nach dem aktuellen Rechenschritt auf
                throw new Abbruch(abbruch.isEmpty() ? "abgebrochen" : abbruch);
            }
            if (f[0] != null) throw f[0];
            double s = (System.nanoTime() - t0) / 1e9;
            netz.post("/j/cluster/ergebnis", antwort(id).put("fertig", true).put("sek", Math.round(s * 100) / 100.0).put("text", text[0] == null ? "" : text[0]), 60_000);
            erledigt++;
            log.zeile(String.format(Locale.GERMANY, "%s fertig in %.1f s, %d Zeichen", was, s, text[0] == null ? 0 : text[0].length()));
        } catch (Throwable e) {
            boolean weg = e instanceof Abbruch;
            log.zeile(was + (weg ? " zurückgegeben: " + e.getMessage() : ": " + kurz(e)));
            try {
                netz.post("/j/cluster/ergebnis", antwort(id).put(weg ? "zurueck" : "fehler", weg ? e.getMessage() : kurz(e)), 20_000);
            } catch (Exception ignored) {
                // der Server merkt nach 15 s selbst, dass nichts mehr kommt
            }
        } finally {
            zuletztGerechnet = System.currentTimeMillis();
            arbeit = null;
            wecken();
        }
    }

    private JSONObject antwort(String id) throws Exception {
        return new JSONObject().put("job", id).put("helfer", speicher.lies("id", ""));
    }
}
