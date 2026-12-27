package de.devsven.jarvis.helfer;

import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/** Die Konsole: letzte Zeilen im Speicher. Der Bildschirm zeigt sie an, der Server bekommt die neuesten mit. */
final class Protokoll {
    static final int MAX = 600;
    private final ArrayDeque<String> zeilen = new ArrayDeque<>();
    private long nr;
    private String letzte = "";
    private int mal;

    synchronized void zeile(String s) {
        s = s == null ? "" : s.replace('\n', ' ').replace('\r', ' ').trim();
        if (s.length() > 400) s = s.substring(0, 400) + " …";
        if (s.equals(letzte)) {   // dieselbe Meldung immer wieder: nur zählen
            mal++;
            if (mal > 1) zeilen.pollLast();
            zeilen.addLast(zeit() + "  … " + mal + "x wiederholt");
        } else {
            letzte = s;
            mal = 0;
            zeilen.addLast(zeit() + "  " + s);
        }
        while (zeilen.size() > MAX) zeilen.pollFirst();
        nr++;
    }

    /** Zählt bei jeder neuen Zeile hoch: Die Anzeige zeichnet nur neu, wenn sich etwas geändert hat. */
    synchronized long nummer() {
        return nr;
    }

    synchronized List<String> letzte(int n) {
        List<String> l = new ArrayList<>(zeilen);
        return n >= l.size() ? l : new ArrayList<>(l.subList(l.size() - n, l.size()));
    }

    private static String zeit() {
        return new SimpleDateFormat("HH:mm:ss", Locale.GERMANY).format(new Date());
    }
}
