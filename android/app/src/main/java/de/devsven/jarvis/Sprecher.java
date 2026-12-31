package de.devsven.jarvis;

import android.content.Context;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Stimme vom Handy (Android-Sprachausgabe), wenn der Sprachdienst auf dem Server nicht erreichbar ist: ohne Verbindung
 * oder bei einem Ausfall. Sonst spricht weiter die eingestellte Jarvis-Stimme. Das HUD benutzt es als window.speechSynthesis.
 */
final class Sprecher {
    /** was: "start", "ende" oder "fehler" */
    interface Raus { void meldung(String id, String was); }

    private final Raus raus;
    private final List<Runnable> warten = new ArrayList<>();
    private TextToSpeech tts;
    private boolean bereit, kaputt;

    Sprecher(Context c, Raus raus) {
        this.raus = raus;
        tts = new TextToSpeech(c.getApplicationContext(), status -> fertig(status == TextToSpeech.SUCCESS));
    }

    private synchronized void fertig(boolean ok) {
        try { ok = ok && tts != null && stimme(); } catch (Exception e) { ok = false; }
        if (ok) tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override public void onStart(String id) { raus.meldung(id, "start"); }
            @Override public void onDone(String id) { raus.meldung(id, "ende"); }
            @Override public void onError(String id) { raus.meldung(id, "fehler"); }
            @Override public void onStop(String id, boolean unterbrochen) { raus.meldung(id, "ende"); }
        });
        bereit = ok;
        kaputt = !ok;
        for (Runnable r : warten) r.run();
        warten.clear();
    }

    /** Deutsche Stimme, die auf dem Handy liegt (kein Netz nötig), möglichst eine Männerstimme wie Jarvis. */
    private boolean stimme() {
        if (tts.setLanguage(Locale.GERMANY) < TextToSpeech.LANG_AVAILABLE) return false;
        Voice best = null;
        int top = -1;
        List<Voice> alle = new ArrayList<>();
        try { if (tts.getVoices() != null) alle.addAll(tts.getVoices()); } catch (Exception ignored) { }
        for (Voice v : alle) {
            if (!"de".equals(v.getLocale().getLanguage()) || v.isNetworkConnectionRequired()
                    || v.getFeatures().contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED)) continue;
            String n = v.getName().toLowerCase(Locale.ROOT);
            int p = v.getQuality() + ("DE".equals(v.getLocale().getCountry()) ? 50 : 0) + (n.contains("-deb-") || n.contains("-deg-") || n.contains("male") && !n.contains("female") ? 150 : 0);
            if (p > top) { top = p; best = v; }
        }
        if (best != null) tts.setVoice(best);
        return true;
    }

    synchronized void sprich(String id, String text, float tempo, float hoehe) {
        if (!bereit && !kaputt) { warten.add(() -> sprich(id, text, tempo, hoehe)); return; }
        if (kaputt || tts == null) { raus.meldung(id, "fehler"); return; }
        tts.setSpeechRate(Math.max(0.5f, Math.min(2f, tempo)));
        tts.setPitch(Math.max(0.5f, Math.min(2f, hoehe)));
        if (tts.speak(text, TextToSpeech.QUEUE_ADD, new Bundle(), id) != TextToSpeech.SUCCESS) raus.meldung(id, "fehler");
    }

    synchronized void stopp() {
        warten.clear();
        if (bereit && tts != null) tts.stop();
    }

    synchronized void ende() {
        warten.clear();
        bereit = false;
        kaputt = true;
        if (tts != null) tts.shutdown();
        tts = null;
    }
}
