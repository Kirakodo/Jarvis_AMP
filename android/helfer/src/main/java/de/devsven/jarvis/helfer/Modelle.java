package de.devsven.jarvis.helfer;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.BooleanSupplier;

/** Modelle fürs Handy: Whisper (verkleinerte Fassungen von whisper.cpp) und ein kleines Sprachmodell für llama.cpp. Einmal geladen und mit Prüfsumme geprüft. */
final class Modelle {
    static final class Modell {
        final String datei, sha;
        final long bytes;
        final int ramMb, sparMb;
        final String quelle;

        Modell(String datei, long bytes, int ramMb, String sha) {
            this(datei, bytes, ramMb, ramMb, sha, null);
        }

        /** sparMb = so viel freier Arbeitsspeicher reicht, wenn das Modell sparsam geladen wird (etwas langsamer). quelle = eigene Adresse, sonst basis/basisKi. */
        Modell(String datei, long bytes, int ramMb, int sparMb, String sha, String quelle) {
            this.datei = datei;
            this.bytes = bytes;
            this.ramMb = ramMb;
            this.sparMb = sparMb;
            this.sha = sha;
            this.quelle = quelle;
        }
    }

    static String basis = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/";
    static final Map<String, Modell> ALLE = new LinkedHashMap<>();

    static {
        ALLE.put("base", new Modell("ggml-base-q5_1.bin", 59_707_625L, 350, "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898"));
        ALLE.put("small", new Modell("ggml-small-q5_1.bin", 190_085_487L, 700, "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"));
        ALLE.put("medium", new Modell("ggml-medium-q5_0.bin", 539_212_467L, 1500, "19fea4b380c3a618ec4723c3eef2eb785ffba0d0538cf43f8f235e7b3b34220f"));
        ALLE.put("large-v3-turbo", new Modell("ggml-large-v3-turbo-q5_0.bin", 574_041_195L, 1600, "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"));
    }

    /** Sprachmodelle (GGUF), das größere zuerst. 4B: gleiche Datei und Prüfsumme wie am PC (assets/jarvis_cluster.py, SCHNELL).
     *  Arbeitsspeicher gemessen mit llama.cpp b13699 (31.12.2026): 4B 4,3 GB, sparsam 3,1 GB; 2B 1,9 GB, sparsam 1,4 GB. */
    static String basisKi = "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/e87f176479d0855a907a41277aca2f8ee7a09523/";
    static final Map<String, Modell> KI = new LinkedHashMap<>();

    static {
        KI.put("qwen3.5:4b", new Modell("Qwen3.5-4B-Q4_K_M.gguf", 2_740_937_888L, 4600, 3300, "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4", null));
        KI.put("qwen3.5:2b", new Modell("Qwen3.5-2B-Q4_K_M.gguf", 1_280_835_840L, 2100, 1500, "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223",
                "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/f6d5376be1edb4d416d56da11e5397a961aca8ae/"));
        // Dasselbe Modell dichter gepackt (Q3_K_S), für Handys mit 1,3 GB freiem Arbeitsspeicher (Galaxy S6). Gemessen: 1,2 GB, gleiche Prüfung bestanden.
        KI.put("qwen3.5:2b-q3", new Modell("Qwen3.5-2B-Q3_K_S.gguf", 1_030_947_072L, 1700, 1250, "21026bce70a757887bce861047c26966109206ebe2adeb7b662de9a179952d28",
                "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/f6d5376be1edb4d416d56da11e5397a961aca8ae/"));
    }

    private final File ordner;

    static Modell finde(String name) {
        Modell m = ALLE.get(name);
        return m != null ? m : KI.get(name);
    }

    Modelle(File ordner) {
        this.ordner = ordner;
    }

    File datei(String name) {
        return new File(ordner, finde(name).datei);
    }

    boolean da(String name) {
        return finde(name) != null && datei(name).length() == finde(name).bytes;
    }

    List<String> fertig() {
        List<String> l = new ArrayList<>();
        for (String n : ALLE.keySet()) if (da(n)) l.add(n);
        return l;
    }

    /** Lädt ein Modell. Fortsetzen nach Abbruch, falsche Prüfsumme = löschen. */
    void laden(String name, Protokoll log, BooleanSupplier weiter) throws Exception {
        Modell m = finde(name);
        if (m == null || da(name)) return;
        String was = KI.containsKey(name) ? "KI-Modell" : "Spracherkennung";
        if (!ordner.isDirectory() && !ordner.mkdirs()) throw new IOException("Ordner für Modelle fehlt");
        if (ordner.getUsableSpace() < m.bytes + 500_000_000L) throw new IOException("Zu wenig Speicherplatz (braucht " + (m.bytes / 1_000_000 + 500) + " MB frei)");
        File teil = new File(ordner, m.datei + ".teil");
        long da = teil.length();
        if (da > m.bytes) {
            teil.delete();
            da = 0;
        }
        log.zeile("Lade " + was + " „" + name + "“ (" + m.bytes / 1_000_000 + " MB)" + (da > 0 ? ", " + 100 * da / m.bytes + " % sind schon da" : ""));
        if (da < m.bytes) {
            HttpURLConnection c = (HttpURLConnection) new URL((m.quelle != null ? m.quelle : KI.containsKey(name) ? basisKi : basis) + m.datei).openConnection();
            c.setConnectTimeout(20_000);
            c.setReadTimeout(60_000);
            c.setRequestProperty("User-Agent", "Mozilla/5.0");
            if (da > 0) c.setRequestProperty("Range", "bytes=" + da + "-");
            try {
                int code = c.getResponseCode();
                if (code != 200 && code != 206) throw new IOException("Download: HTTP " + code);
                boolean anhaengen = code == 206 && da > 0;
                if (!anhaengen) da = 0;
                try (InputStream i = c.getInputStream(); FileOutputStream o = new FileOutputStream(teil, anhaengen)) {
                    byte[] p = new byte[1 << 16];
                    long gemeldet = 100 * da / m.bytes / 25;
                    int n;
                    while ((n = i.read(p)) > 0) {
                        if (!weiter.getAsBoolean()) throw new IOException("Laden angehalten, geht später weiter");
                        o.write(p, 0, n);
                        da += n;
                        if (da > m.bytes) throw new IOException("Datei ist größer als erwartet");
                        if (100 * da / m.bytes / 25 > gemeldet) {
                            gemeldet = 100 * da / m.bytes / 25;
                            log.zeile("Lade „" + name + "“: " + 100 * da / m.bytes + " %");
                        }
                    }
                }
            } finally {
                c.disconnect();
            }
        }
        if (teil.length() != m.bytes) throw new IOException("Download unvollständig, geht später weiter");
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        try (InputStream i = new FileInputStream(teil)) {
            byte[] p = new byte[1 << 16];
            int n;
            while ((n = i.read(p)) > 0) md.update(p, 0, n);
        }
        if (!Netz.hex(md.digest()).equals(m.sha)) {
            teil.delete();
            throw new IOException("Prüfsumme stimmt nicht, wird neu geladen");
        }
        if (!teil.renameTo(datei(name))) throw new IOException("Modell ließ sich nicht speichern");
        log.zeile(was + " „" + name + "“ ist da und geprüft");
    }
}
