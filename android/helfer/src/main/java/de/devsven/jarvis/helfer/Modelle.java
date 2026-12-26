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

/** Whisper-Modelle fürs Handy (verkleinerte Fassungen von whisper.cpp), einmal geladen und mit Prüfsumme geprüft. */
final class Modelle {
    static final class Modell {
        final String datei, sha;
        final long bytes;
        final int ramMb;

        Modell(String datei, long bytes, int ramMb, String sha) {
            this.datei = datei;
            this.bytes = bytes;
            this.ramMb = ramMb;
            this.sha = sha;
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

    private final File ordner;

    Modelle(File ordner) {
        this.ordner = ordner;
    }

    File datei(String name) {
        return new File(ordner, ALLE.get(name).datei);
    }

    boolean da(String name) {
        return ALLE.containsKey(name) && datei(name).length() == ALLE.get(name).bytes;
    }

    List<String> fertig() {
        List<String> l = new ArrayList<>();
        for (String n : ALLE.keySet()) if (da(n)) l.add(n);
        return l;
    }

    /** Lädt ein Modell. Fortsetzen nach Abbruch, falsche Prüfsumme = löschen. */
    void laden(String name, Protokoll log, BooleanSupplier weiter) throws Exception {
        Modell m = ALLE.get(name);
        if (m == null || da(name)) return;
        if (!ordner.isDirectory() && !ordner.mkdirs()) throw new IOException("Ordner für Modelle fehlt");
        if (ordner.getUsableSpace() < m.bytes + 500_000_000L) throw new IOException("Zu wenig Speicherplatz (braucht " + (m.bytes / 1_000_000 + 500) + " MB frei)");
        File teil = new File(ordner, m.datei + ".teil");
        long da = teil.length();
        if (da > m.bytes) {
            teil.delete();
            da = 0;
        }
        log.zeile("Lade Spracherkennung „" + name + "“ (" + m.bytes / 1_000_000 + " MB)" + (da > 0 ? ", " + 100 * da / m.bytes + " % sind schon da" : ""));
        if (da < m.bytes) {
            HttpURLConnection c = (HttpURLConnection) new URL(basis + m.datei).openConnection();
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
        log.zeile("Spracherkennung „" + name + "“ ist da und geprüft");
    }
}
