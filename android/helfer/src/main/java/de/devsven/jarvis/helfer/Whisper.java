package de.devsven.jarvis.helfer;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicBoolean;

/** Aufnahmen abschreiben mit whisper.cpp. Das Modell bleibt geladen, bis frei() kommt. */
final class Whisper {
    private long ctx;
    private String geladen = "";
    private final boolean da;

    /** ordner: Dort liegen die Rechen-Bibliotheken der App (nativeLibraryDir). */
    Whisper(String ordner) {
        boolean ok = false;
        try {
            System.loadLibrary("jarvis_helfer");
            start(ordner);
            ok = true;
        } catch (UnsatisfiedLinkError ignored) {
            // Prozessor ohne passende Fassung: Texterkennung geht trotzdem
        }
        da = ok;
    }

    boolean da() {
        return da;
    }

    synchronized String text(File modell, byte[] pcm, String sprache, int threads, boolean probe, final AtomicBoolean stopp) throws Exception {
        if (!da) throw new IOException("Spracherkennung läuft auf diesem Prozessor nicht");
        if (!modell.getPath().equals(geladen)) {
            frei();
            ctx = laden(modell.getPath());
            if (ctx == 0) throw new IOException("Modell ließ sich nicht laden");
            geladen = modell.getPath();
        }
        stopp(false);
        final AtomicBoolean fertig = new AtomicBoolean();
        Thread w = new Thread(() -> {
            while (!fertig.get()) {
                if (stopp.get()) stopp(true);
                try {
                    Thread.sleep(100);
                } catch (InterruptedException e) {
                    return;
                }
            }
        }, "whisper-stopp");
        w.setDaemon(true);
        w.start();
        byte[] r;
        try {
            r = text(ctx, pcm, sprache, threads, probe);
        } finally {
            fertig.set(true);
            w.join();
        }
        if (r == null) throw new IOException(stopp.get() ? "abgebrochen" : "Abschrift fehlgeschlagen");
        return new String(r, StandardCharsets.UTF_8).trim().replaceAll("\\s+", " ");
    }

    synchronized void frei() {
        if (ctx != 0) frei0(ctx);
        ctx = 0;
        geladen = "";
    }

    private static native void start(String ordner);

    private static native long laden(String pfad);

    private static native void frei0(long ctx);

    private static native void stopp(boolean an);

    private static native byte[] text(long ctx, byte[] pcm, String sprache, int threads, boolean probe);
}
