package de.devsven.jarvis;

/**
 * Wie lange eine Push-Abfrage am Stück offen bleibt (Sven 24.12.: Strom im Standby). Jede neue Abfrage weckt Funk und Prozessor,
 * also so lang wie möglich. Manche Netze werfen stille Verbindungen früher weg: Dann wird die Zeit kürzer und bleibt es eine Weile.
 * Ohne Android-Klassen, damit tests/app_strom_test.py sie direkt prüfen kann.
 */
final class PushTakt {
    static final int ALT = 50, START = 110, MAX = 280;
    private int warten = START, deckel = MAX, gut;

    /** Sekunden für die nächste Abfrage; alte Server (ohne buendel) kennen nur 50. */
    int sekunden(boolean buendel) { return buendel ? warten : ALT; }

    /** Die Abfrage hat die ganze Zeit gehalten und kam sauber zurück. */
    void gehalten(long ms) {
        if (ms < warten * 900L) return;  // früher beendet (Meldung da): sagt nichts über das Netz
        if (++gut >= 20) { deckel = MAX; gut = 0; }
        warten = Math.min(deckel, warten + 60);
    }

    /** Die Verbindung ist beim Warten abgerissen. */
    void abgerissen(long ms) {
        if (ms < 40_000) return;  // Server kurz weg, Netz aus: kein Zeichen für zu langes Warten
        gut = 0;
        warten = (int) Math.max(ALT, Math.min(warten, ms / 1000) * 2 / 3);
        deckel = warten;
    }
}
