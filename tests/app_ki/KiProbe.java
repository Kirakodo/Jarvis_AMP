package de.devsven.jarvis;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Probiert KiLokal.java (KI direkt in der Handy-App) am PC aus. Ergebnis je Zeile „ok …“ oder „FEHL …“. Gestartet von tests/app_ki_test.py. */
public final class KiProbe {
    static void ok(boolean b, String was) { System.out.println((b ? "ok   " : "FEHL ") + was); }

    static JSONObject frage(String t) {
        return new JSONObject().put("max_tokens", 120).put("messages", new JSONArray().put(new JSONObject().put("role", "system").put("content", "Du bist Jarvis. Antworte kurz auf Deutsch."))
                .put(new JSONObject().put("role", "user").put("content", t)));
    }

    static String fehler(java.util.concurrent.Callable<?> c) {
        try { c.call(); return ""; } catch (Exception e) { return String.valueOf(e.getMessage()); }
    }

    public static void main(String[] a) throws Exception {
        File ordner = new File(a[0]), modell = new File(a[1]);
        String netz = a[2], sha = a[3];
        long bytes = Long.parseLong(a[4]);
        boolean echt = a[5].equals("echt");
        List<String> programm = Arrays.asList(a).subList(6, a.length);
        KiLokal ki = new KiLokal(programm);
        ok(!fehler(() -> ki.frage(frage("x"), null)).isEmpty(), "ohne Start keine Antwort");
        ki.start(modell, 2, 2048, false);
        ok(ki.laeuft() && ki.pid() > 0, "startet, Prozessnummer bekannt");
        int pid = ki.pid();
        ki.start(modell, 2, 2048, true);
        ok(ki.pid() == pid, "läuft schon: kein zweiter Start");
        List<String> teile = new ArrayList<>();
        JSONObject r = ki.frage(frage("Was ist die Hauptstadt von Österreich?"), teile::add);
        ok(r.getString("text").contains("Wien") && String.join("", teile).equals(r.getString("text")) && r.getString("grund").equals("stop"), "Antwort Stück für Stück: " + r);
        if (!echt) ok(teile.size() == 2 && r.getDouble("tempo") == 4.0 && r.getDouble("lesen") == 20.0, "Tempo aus den Zeiten");
        JSONObject zwei = ki.frage(frage("Wie viele Tage hat eine Woche?"), null);
        ok(zwei.getString("text").matches("(?s).*(7|sieben).*"), "zweite Frage: " + zwei);

        Thread t = new Thread(() -> { try { Thread.sleep(700); } catch (InterruptedException ignored) { } ki.stopp(); });
        t.start();
        long t0 = System.currentTimeMillis();
        String f = fehler(() -> ki.frage(frage("LANG: Zähle langsam und ausführlich von 1 bis 500 in Worten.").put("max_tokens", 1000), null));
        ok(f.equals("abgebrochen") && System.currentTimeMillis() - t0 < 4000 && ki.laeuft(), "Stopp bricht sofort ab, Modell bleibt da: " + f);
        ok(ki.frage(frage("Was ist die Hauptstadt von Österreich?"), null).getString("text").contains("Wien"), "danach geht die nächste Frage");

        t = new Thread(() -> { try { Thread.sleep(500); } catch (InterruptedException ignored) { } ki.ende(); });
        t.start();
        t0 = System.currentTimeMillis();
        f = fehler(() -> ki.frage(frage("LANG: Zähle langsam und ausführlich von 1 bis 500 in Worten.").put("max_tokens", 1000), null));
        ok(f.equals("abgebrochen") && System.currentTimeMillis() - t0 < 4000, "Speicher knapp mitten in der Antwort: " + f);
        Thread.sleep(300);
        ok(!ki.laeuft() && !ProcessHandle.of(pid).map(ProcessHandle::isAlive).orElse(false), "Programm ist weg, Speicher frei");

        File kaputt = new File(ordner, "kaputt.gguf");
        java.nio.file.Files.write(kaputt.toPath(), "KAPUTT".getBytes());
        ok(fehler(() -> { ki.start(kaputt, 2, 2048, false); return 0; }).startsWith("KI-Programm startet nicht") && !ki.laeuft(), "kaputtes Modell: klarer Fehler");

        long[] stand = {0};
        File ziel = new File(ordner, "modell.bin");
        ok(fehler(() -> { KiLokal.laden(netz + "gut", ziel, bytes, sha, n -> stand[0] = n, () -> stand[0] < bytes / 3); return 0; }).equals("angehalten") && !ziel.exists() && new File(ziel + ".teil").length() > 0, "Laden angehalten, Teil bleibt");
        KiLokal.laden(netz + "gut", ziel, bytes, sha, n -> stand[0] = n, () -> true);
        ok(ziel.length() == bytes && !new File(ziel + ".teil").exists() && stand[0] == bytes, "setzt fort und prüft");
        File z2 = new File(ordner, "falsch.bin");
        ok(fehler(() -> { KiLokal.laden(netz + "falsch", z2, bytes, sha, n -> { }, () -> true); return 0; }).startsWith("Prüfsumme") && !z2.exists() && !new File(z2 + ".teil").exists(), "falsche Prüfsumme: weg damit");
        ok(fehler(() -> { KiLokal.laden(netz + "gross", z2, bytes, sha, n -> { }, () -> true); return 0; }).contains("größer"), "zu große Datei: abgelehnt");

        ok(KiLokal.kerne(new long[]{2270, 2270, 2960, 2960, 3150, 3150, 3150, 3400}) == 6, "Kerne: 6 schnelle von 8");
        ok(KiLokal.kerne(new long[]{3530, 3530, 3530, 3530, 3530, 3530, 4470, 4470}) == 6, "Kerne: alle schnell, höchstens 6");
        ok(KiLokal.kerne(new long[]{1950, 1950, 1950, 1950, 2310, 2310, 2730, 2730}) == 4, "Kerne: 4 schnelle von 8");
        ok(KiLokal.kerne(new long[]{0, 0, 0, 0, 0, 0, 0, 0}) == 4 && KiLokal.kerne(new long[]{2000, 2000}) == 2, "Kerne: Takt unbekannt oder nur zwei");
        System.exit(0);
    }
}
