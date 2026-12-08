package de.devsven.jarvis.uhr;

/** Wie die Uhr-App, hört aber sofort zu (für Kachel und Komplikation). */
public class Sprechen extends UhrActivity {
    @Override protected boolean speakOnStart() { return true; }
}
