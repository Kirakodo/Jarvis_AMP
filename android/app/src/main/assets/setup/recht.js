/* Impressum, Datenschutz, Nutzungsbedingungen direkt in Jarvis (Sven 28.12.2026: keine Weiterleitung, geht ohne Internet).
   Eine Quelle für HUD (Einstellungen → Rechtliches) und App-Einrichtung: android/app/src/main/assets/setup/recht.js ist
   eine Kopie dieser Datei, tests/recht_test.py prüft, dass beide gleich sind.
   Text kann: ## Überschrift, - Liste, **fett**, [Text](recht:impressum), Leerzeile = Absatz.
   Neuer Dienst oder neue Berechtigung = Datenschutz anpassen, Stand-Datum mitziehen. */
window.JARVIS_RECHT = (() => {
  const ANSCHRIFT = `Sven Wichmann
Nuthestraße 1
14558 Nuthetal
Deutschland`;
  const SEITEN = [
    { id: "impressum", titel: "Impressum", text: `
## Angaben gemäß § 5 DDG

${ANSCHRIFT}

## Kontakt

Telefon: +49 (0) 176 4199 3847
E-Mail: contact@devsven.de

## Verantwortlich für den Inhalt nach § 18 Abs. 2 MStV

Sven Wichmann, Anschrift wie oben.

## Verbraucherstreitbeilegung

Ich bin nicht bereit und nicht verpflichtet, an Streitbeilegungsverfahren vor einer Verbraucherschlichtungsstelle teilzunehmen.

## Inhalte und Links

Antworten von Jarvis erzeugt eine KI. Sie können falsch sein. Für Inhalte fremder Dienste und Webseiten, die Jarvis zeigt oder öffnet, ist der jeweilige Anbieter verantwortlich.

## Urheberrecht

Texte, Grafiken und das Logo von Jarvis unterliegen dem deutschen Urheberrecht. Eingebaute fremde Programme und Modelle stehen unter ihren eigenen Lizenzen. Alle Marken gehören ihren Inhabern.

Stand: 28.12.2026` },
    { id: "datenschutz", titel: "Datenschutz", text: `
Diese Erklärung gilt für Jarvis auf dem PC, die Jarvis-App für Android und den Jarvis-Server, den du selbst betreibst.

## Wer verantwortlich ist

Anbieter der Software:

${ANSCHRIFT}
E-Mail: contact@devsven.de
Telefon: +49 (0) 176 4199 3847

Jarvis läuft auf deinem eigenen Server. Wer den Server betreibt, entscheidet, was gespeichert wird, und ist für die Daten darauf verantwortlich.

## Kurz gesagt

- Deine Daten liegen auf deinem eigenen Jarvis-Server. Der Entwickler bekommt sie nicht.
- Keine Werbung, keine Analyse- oder Tracking-Dienste.
- Daten gehen nur an fremde Dienste, die du einrichtest oder benutzt.

## Was dein Jarvis-Server speichert

- Gespräche, Erinnerungen, Notizen, Termine, Dateien und Einstellungen.
- Angeschlossene Geräte und deren Zustand.
- Zugangsdaten zu Diensten, die du einträgst.
- Protokolle zur Fehlersuche, z. B. Anmeldungen mit IP-Adresse.

Auf dem PC und in der App liegen nur die Adresse deines Servers, der Fingerabdruck des Zertifikats, die Anmeldung und deine Geräte-Einstellungen. Die Verbindung zum Server ist verschlüsselt.

## Mikrofon, Sprache und Kamera

- Gesprochenes geht an deinen Jarvis-Server und wird dort in Text umgewandelt.
- Ist das Wachwort eingeschaltet, hört das Gerät dauerhaft darauf. Du kannst es jederzeit ausschalten.
- Die Kamera läuft nur, wenn du eine Funktion damit benutzt. Handgesten werden auf dem Gerät erkannt.
- Die Standard-Stimme läuft auf deinem Server. Wählst du eine Online-Stimme, geht der vorgelesene Text an deren Anbieter, z. B. Microsoft oder ElevenLabs.

## KI

Unter Einstellungen → KI legst du fest, wie viel ins Internet gehen darf. Benutzt du eine Online-KI, gehen deine Frage und die dazu nötigen Inhalte (z. B. Text, Bild, Termin) an deren Anbieter, z. B. Google (Gemini), Anthropic, OpenAI oder OpenRouter. Dort gelten deren Datenschutzregeln.

## Dienste, die du selbst verbindest

Zum Beispiel Home Assistant, E-Mail-Konten, Google, Microsoft, Spotify, WhatsApp, Telefon und SMS, Discord, WeatherNow oder Regalblick. Jarvis überträgt dabei nur, was für deinen Auftrag oder die eingeschaltete Automatik nötig ist. Trennst du einen Dienst, ruft Jarvis ihn nicht mehr ab.

## Weitere Abrufe aus dem Internet

- **Updates:** Server, PC und App fragen bei GitHub (GitHub, Inc., USA) nach neuen Versionen.
- **Wetter, Karten, Nachrichten und Websuche:** Dafür fragt Jarvis öffentliche Dienste ab, z. B. Bright Sky, Open-Meteo, OpenStreetMap, Nachrichtenseiten und Suchmaschinen. Übertragen werden Ort oder Suchbegriff und die IP-Adresse.
- **Eigene Adresse:** Der Server kann seine öffentliche IP-Adresse bei api.ipify.org abfragen.

## Berechtigungen der Android-App

- **Mikrofon und Kamera:** Sprechen, Wachwort, Gesten, Fotos und Videoanrufe.
- **Standort:** Wetter, Wege und Erinnerungen an deinem Ort. Er geht an deinen Jarvis-Server.
- **Benachrichtigungen, Start nach Neustart, Betrieb im Hintergrund:** Meldungen von deinem Server und Wachwort. Es wird kein Push-Dienst von Google genutzt.
- **Über anderen Apps anzeigen, Bedienungshilfe, Geräteverwaltung, Bildschirm aufnehmen, Systemeinstellungen:** nur wenn du die passende Funktion einschaltest, z. B. Bildschirm zeigen, Bildschirm sperren oder Helligkeit ändern.
- **Apps installieren:** Updates von Jarvis.

Jede Erlaubnis kannst du in den Android-Einstellungen zurücknehmen.

## Andere Personen

Kameras, Aufnahmen, Anrufe, Ortung und Nachrichten können auch andere Personen betreffen. Informiere sie vorher und hole ihre Zustimmung ein, wo das nötig ist.

## Rechtsgrundlage

Soweit die DSGVO gilt: Art. 6 Abs. 1 lit. b (du nutzt die Funktion selbst), Art. 6 Abs. 1 lit. a (Einwilligung, z. B. Mikrofon, Kamera, Standort) und Art. 6 Abs. 1 lit. f (sichere und aktuelle Software). Anbieter wie Google, Microsoft, OpenAI, Anthropic und GitHub können Daten auch in den USA verarbeiten.

## Speicherdauer und Löschen

Daten bleiben auf deinem Server, bis du sie löschst. Löschst du die Server-Instanz und deinstallierst App und PC-Programm, sind auch die Daten darin weg. Daten bei fremden Diensten löschst du dort.

## Deine Rechte

Du hast das Recht auf Auskunft (Art. 15 DSGVO), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung der Verarbeitung (Art. 18), Datenübertragbarkeit (Art. 20) und Widerspruch (Art. 21). Wende dich an den Betreiber deines Jarvis-Servers, bei Fragen zur Software an contact@devsven.de.

Du kannst dich auch bei einer Datenschutz-Aufsichtsbehörde beschweren, z. B. bei der Landesbeauftragten für den Datenschutz und für das Recht auf Akteneinsicht Brandenburg.

## Änderungen

Wenn sich Jarvis ändert, passen wir diese Erklärung an. Es gilt die Fassung in der aktuellen Version.

Stand: 28.12.2026` },
    { id: "nutzungsbedingungen", titel: "Nutzungsbedingungen", text: `
Diese Bedingungen gelten für Jarvis auf dem PC, die Jarvis-App für Android und den Jarvis-Server. Anbieter ist der im [Impressum](recht:impressum) genannte Betreiber.

## Was Jarvis ist

Jarvis ist ein persönlicher Assistent, der auf deinem eigenen Server läuft. Er antwortet, erinnert, steuert Geräte und arbeitet mit Diensten, die du verbindest.

## Antworten der KI

- Antworten können falsch, unvollständig oder veraltet sein. Prüfe Wichtiges selbst.
- Jarvis ersetzt keine ärztliche, rechtliche, steuerliche oder andere fachliche Beratung.
- Kontrolliere Nachrichten, Bestellungen und Änderungen, bevor du sie freigibst.

## Kein Ersatz für Notruf und Alarmanlage

Erinnerungen, Alarme, Warnungen und Anrufe können ausbleiben, z. B. bei Stromausfall oder ohne Internet. Verlass dich bei Gefahr nicht auf Jarvis. Wähle im Notfall 112.

## Deine Verantwortung

- Du betreibst den Server selbst und hältst Passwort, Zugänge und Geräte sicher.
- Verbinde und steuere nur Geräte, Konten und Netze, die dir gehören oder für die du eine Erlaubnis hast.
- Beachte die Regeln der Dienste, die du verbindest. Dort können Kosten entstehen, z. B. bei Online-KIs, Telefon oder SMS.
- Nimm andere Personen nicht ohne deren Zustimmung auf und ahme keine echte Stimme ohne Erlaubnis nach.
- Achte beim Steuern von Türen, Maschinen, 3D-Druckern und Heizungen darauf, dass niemand gefährdet wird.
- Bedien Jarvis nicht mit der Hand am Gerät, während du fährst.

## Fremde Programme und Dienste

Eingebaute oder nachgeladene Programme und KI-Modelle stehen unter ihren eigenen Lizenzen. Fremde Dienste können sich ändern oder ausfallen.

## Verfügbarkeit und Änderungen

Jarvis wird ohne Gewähr angeboten. Es kann Fehler und Ausfälle geben. Funktionen können sich ändern oder wegfallen. Sichere wichtige Daten regelmäßig.

## Haftung

Wir haften unbeschränkt bei Vorsatz und grober Fahrlässigkeit sowie bei Verletzung von Leben, Körper oder Gesundheit. Im Übrigen ist die Haftung ausgeschlossen, soweit gesetzlich zulässig.

## Datenschutz

Wie Jarvis mit deinen Daten umgeht, steht unter [Datenschutz](recht:datenschutz).

## Recht

Es gilt deutsches Recht. Zwingende Verbraucherschutzvorschriften deines Wohnsitzlandes bleiben unberührt.

Stand: 28.12.2026` },
  ];
  const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const zeile = s => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .replace(/\[([^\]]+)\]\(recht:([a-z]+)\)/g, '<button type="button" class="recht-link" data-recht="$2">$1</button>');
  const seite = id => SEITEN.find(s => s.id === id) || SEITEN[0];
  const html = id => seite(id).text.trim().split(/\n{2,}/).map(b => {
    const z = b.split("\n");
    if (b.startsWith("## ")) return `<h3>${esc(b.slice(3))}</h3>`;
    if (z.every(x => x.startsWith("- "))) return `<ul>${z.map(x => `<li>${zeile(x.slice(2))}</li>`).join("")}</ul>`;
    return `<p>${z.map(zeile).join("<br>")}</p>`;
  }).join("");
  const reiter = id => SEITEN.map(s => `<button type="button" class="recht-tab" data-recht="${s.id}" aria-pressed="${s.id === seite(id).id}">${s.titel}</button>`).join("");
  return { SEITEN, seite, html, reiter };
})();
