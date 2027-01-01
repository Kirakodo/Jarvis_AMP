package de.devsven.jarvis.helfer;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.nio.file.Files;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;

/** Startet den echten Rechen-Kern der Helfer-App ohne Android, für tests/handy_test.py. Gesteuert über Dateien im Ordner. */
public final class HelferProbe {
    public static void main(String[] a) throws Exception {
        final File o = new File(a[0]);
        Modelle.basis = a[4];
        for (String n : new String[]{"base", "small", "medium", "large-v3-turbo"}) Modelle.ALLE.put(n, new Modelle.Modell("probe.bin", Long.parseLong(a[5]), 1, a[6]));
        Modelle.basisKi = a[4];
        Modelle.KI.put("qwen3.5:4b", new Modelle.Modell("ki.bin", Long.parseLong(a[5]), 4600, 3600, a[6], null));
        Modelle.KI.put("qwen3.5:2b", new Modelle.Modell("ki2.bin", Long.parseLong(a[5]), 2400, 1800, a[6], null));
        Modelle.KI.put("qwen3.5:2b-q3", new Modelle.Modell("ki3.bin", Long.parseLong(a[5]), 1700, 1300, a[6], null));
        Kern.kiRuheMs = 4000;
        Kern.kiPauseMs = 2000;
        final Map<String, String> m = new ConcurrentHashMap<>();
        final Protokoll prot = new Protokoll();
        Kern k = new Kern(prot, new Kern.Geraet() {
            public JSONObject werte() {
                return new JSONObject().put("os", "Android 12").put("geraet", "samsung SM-G973F").put("cpu", 5).put("cpu_jarvis", 5).put("ram_gb", 8).put("ram_belegt_gb", 3)
                        .put("disk_gb", 100).put("disk_belegt_gb", 20).put("akku", 81).put("strom", true).put("app", "2.0.1")
                        .put("schutz", new JSONObject().put("akku", new JSONObject().put("grad", 31).put("grenze", 40))).put("geheilt", new JSONArray());
            }

            public String grund() {
                try {
                    File f = new File(o, "grund");
                    return f.exists() ? new String(Files.readAllBytes(f.toPath()), "UTF-8") : "";
                } catch (Exception e) {
                    return "";
                }
            }

            public int kerne() {
                return 8;
            }

            public int schnelleKerne() {
                return 4;
            }

            public long freiMb() {
                try {
                    return Long.parseLong(new String(Files.readAllBytes(new File(o, "frei").toPath()), "UTF-8").trim());
                } catch (Exception e) {
                    return 4000;
                }
            }

            public void update(String version, String url, boolean jetzt) {
                m.put("update", version + " " + url);
                System.out.println("UPDATE " + version + " " + url);
            }
        }, new Kern.Speicher() {
            public String lies(String n, String sonst) {
                return m.getOrDefault(n, sonst);
            }

            public void merke(String n, String v) {
                m.put(n, v);
                System.out.println("MERKE " + n + "=" + ("token".equals(n) ? "…" : v));
            }
        }, new Kern.Rechner() {
            public boolean kannOcr() {
                return true;
            }

            public boolean kannWhisper() {
                return true;
            }

            public String ocr(byte[] bild, AtomicBoolean stopp) throws Exception {
                if (bild.length == 13) for (int i = 0; i < 300 && !stopp.get(); i++) Thread.sleep(100);   // langes Bild: zum Abbrechen
                if (bild.length == 7) throw new IllegalStateException("kaputtes Bild");
                Thread.sleep(200);
                return "Handytext " + bild.length;
            }

            public String abschrift(File modell, byte[] pcm, String sprache, int threads, boolean probe, AtomicBoolean stopp) throws Exception {
                if (!modell.exists()) throw new IllegalStateException("Modell fehlt");
                Thread.sleep(probe ? 50 : 300);
                return "[handy " + pcm.length / 32000 + "]";
            }

            public void frei() {
                System.out.println("FREI");
            }
        }, new Ki(a.length > 8 ? java.util.Arrays.asList(a[7], a[8]) : new java.util.ArrayList<String>(), prot), new File(o, "whisper"), "Altes S10");
        k.einrichten(a[1], "", a[2], a[3]);
        k.start();
        while (!new File(o, "ende").exists()) {
            Thread.sleep(200);
            Files.write(new File(o, "stand").toPath(), (k.zustand() + "|" + k.verbindung() + "|" + k.erledigt() + "|" + k.anteil()).getBytes("UTF-8"));
        }
        k.ende();
        System.exit(0);
    }
}
