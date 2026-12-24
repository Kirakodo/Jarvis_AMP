package de.devsven.jarvis;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Ruhezeit aus dem HUD (z. B. 22:00 bis 07:00). Ohne Android-Klassen, geprüft in tests/app_strom_test.py. */
final class Ruhezeit {
    private static final Pattern ZEIT = Pattern.compile("^(\\d{1,2})(?::(\\d{2}))?$");
    private final int von, bis;

    Ruhezeit(String von, String bis) {
        this.von = minuten(von);
        this.bis = minuten(bis);
    }

    /** Minuten bis zum Ende der Ruhezeit, 0 = gerade keine. jetzt = Minuten seit Mitternacht. */
    int rest(int jetzt) {
        if (von < 0 || bis < 0 || von == bis) return 0;
        boolean drin = von < bis ? jetzt >= von && jetzt < bis : jetzt >= von || jetzt < bis;
        return drin ? (bis - jetzt + 1440) % 1440 : 0;
    }

    static int minuten(String v) {
        Matcher m = ZEIT.matcher(v == null ? "" : v.trim());
        if (!m.find()) return -1;
        return Integer.parseInt(m.group(1)) * 60 + (m.group(2) == null ? 0 : Integer.parseInt(m.group(2)));
    }
}
