package main

// Jarvis-Add-on für TECHO5 (Echo Spot ohne Android).
// Das Programm ist nur eine Brücke: Es holt beim Jarvis-Server, was der Bildschirm zeigen soll
// (Seiten, Bilder, Zifferblatt, Kreis-Bilder für Sprach-Runden, Lautstärke …) und gibt es an den
// TECHO5-Daemon weiter. Tippen, Wischen, Tasten und Sprach-Zustände gehen zurück an den Server.
// Alles Aussehen und alle Logik bleiben auf dem Server (server/hud/assets/jarvis_techo5.py).

import (
	"bytes"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"strings"
	"sync"
	"time"
)

var version = "dev"

type einstellungen struct {
	Server        string `json:"server"`
	Passwort      string `json:"passwort"`
	Name          string `json:"name"`
	Fingerabdruck string `json:"fingerabdruck"`
}

// webClient: Jarvis hat oft ein eigenes (selbst signiertes) Zertifikat. Mit Fingerabdruck (SHA-256 des Zertifikats,
// wie ihn Jarvis im Fenster Echo Spot zeigt) wird genau dieses angenommen, sonst gilt die normale Prüfung.
func webClient(fp string, warte time.Duration) *http.Client {
	fp = strings.ToLower(strings.NewReplacer(":", "", " ", "").Replace(strings.TrimSpace(fp)))
	if fp == "" {
		return &http.Client{Timeout: warte}
	}
	t := http.DefaultTransport.(*http.Transport).Clone()
	t.TLSClientConfig = &tls.Config{InsecureSkipVerify: true, //nolint:gosec // stattdessen fester Fingerabdruck
		VerifyPeerCertificate: func(roh [][]byte, _ [][]*x509.Certificate) error {
			if len(roh) == 0 {
				return errors.New("kein Zertifikat")
			}
			h := sha256.Sum256(roh[0])
			if hex.EncodeToString(h[:]) != fp {
				return errors.New("Zertifikat von Jarvis passt nicht zum Fingerabdruck")
			}
			return nil
		}}
	return &http.Client{Timeout: warte, Transport: t}
}

func (b *bruecke) setze(e einstellungen) {
	b.mu.Lock()
	defer b.mu.Unlock()
	b.e = e
	if e.Name != "" {
		b.geraet = "techo5-" + e.Name
	}
	b.web, b.lang = webClient(e.Fingerabdruck, 20*time.Second), webClient(e.Fingerabdruck, 60*time.Second)
}

func (b *bruecke) clients() (*http.Client, *http.Client) {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.web, b.lang
}

type takt struct {
	N   int64 `json:"n"`
	Ops []struct {
		Op   string          `json:"op"`
		Args json.RawMessage `json:"args"`
	} `json:"ops"`
}

type bruecke struct {
	d      *daemon
	mu     sync.Mutex
	e      einstellungen
	web    *http.Client
	lang   *http.Client
	geraet string
}

func (e einstellungen) ok() bool { return strings.HasPrefix(e.Server, "http") }

func (b *bruecke) cfg() einstellungen {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.e
}

func (b *bruecke) anfrage(c *http.Client, methode, pfad string, body any) ([]byte, error) {
	e := b.cfg()
	if !e.ok() {
		return nil, errors.New("Jarvis-Adresse fehlt (Einstellungen des Add-ons)")
	}
	var rd io.Reader
	if body != nil {
		j, err := json.Marshal(body)
		if err != nil {
			return nil, err
		}
		rd = bytes.NewReader(j)
	}
	req, err := http.NewRequest(methode, strings.TrimRight(e.Server, "/")+pfad, rd)
	if err != nil {
		return nil, err
	}
	if e.Passwort != "" {
		req.SetBasicAuth("jarvis", e.Passwort)
	}
	req.Header.Set("X-Jarvis-Device", b.geraet)
	req.Header.Set("X-Jarvis-Techo5", version)
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	r, err := c.Do(req)
	if err != nil {
		return nil, err
	}
	defer r.Body.Close()
	daten, err := io.ReadAll(io.LimitReader(r.Body, 32<<20))
	if err != nil {
		return nil, err
	}
	if r.StatusCode == 401 {
		return nil, errors.New("Jarvis lehnt das Passwort ab")
	}
	if r.StatusCode/100 != 2 {
		return nil, fmt.Errorf("Jarvis antwortet %d", r.StatusCode)
	}
	return daten, nil
}

func (b *bruecke) melde(ev ereignis) {
	web, _ := b.clients()
	_, err := b.anfrage(web, "POST", "/j/techo5/ereignis", ev)
	if err != nil {
		log.Printf("Ereignis %s nicht gemeldet: %v", ev.Event, err)
	}
}

func (b *bruecke) ladeEinstellungen() {
	a, err := b.d.frage("settings.get", nil, 5*time.Second)
	if err != nil || !a.OK {
		return
	}
	var v struct {
		Values einstellungen `json:"values"`
	}
	if json.Unmarshal(a.Result, &v) == nil {
		b.setze(v.Values)
	}
}

// ereignisse leitet alles vom Daemon an den Server weiter; Einstellungen bearbeitet es selbst.
func (b *bruecke) ereignisse() {
	for ev := range b.d.events {
		switch ev.Event {
		case "settings":
			var v struct {
				Values einstellungen `json:"values"`
			}
			if json.Unmarshal(ev.Data, &v) == nil {
				b.setze(v.Values)
			}
			go b.melde(ereignis{Event: "addon.start"})
			continue
		case "settings.test":
			go b.pruefe(ev.Data)
			continue
		}
		go b.melde(ev)
	}
}

func (b *bruecke) pruefe(raw json.RawMessage) {
	var t struct {
		Call   int64         `json:"call"`
		Values einstellungen `json:"values"`
	}
	_ = json.Unmarshal(raw, &t)
	alt := b.cfg()
	if t.Values.Passwort == "" {
		t.Values.Passwort = alt.Passwort
	}
	pb := &bruecke{geraet: b.geraet}
	pb.setze(t.Values)
	text, ok := "Jarvis erreicht.", true
	if _, err := pb.anfrage(pb.web, "GET", "/j/techo5/ping", nil); err != nil {
		text, ok = err.Error(), false
	}
	if len(text) > 200 {
		text = text[:200]
	}
	_, _ = b.d.frage("settings.reply", map[string]any{"call": t.Call, "ok": ok, "text": text}, 5*time.Second)
}

// fuehreAus schickt die Aufträge des Servers in Reihenfolge an den Daemon.
func (b *bruecke) fuehreAus(t takt) {
	var fehler []map[string]any
	for _, o := range t.Ops {
		if !erlaubt[o.Op] {
			fehler = append(fehler, map[string]any{"op": o.Op, "fehler": "nicht erlaubt"})
			continue
		}
		var args any = o.Args
		if len(o.Args) == 0 {
			args = nil
		}
		a, err := b.d.frage(o.Op, args, 15*time.Second)
		switch {
		case err != nil:
			fehler = append(fehler, map[string]any{"op": o.Op, "fehler": err.Error()})
		case !a.OK && a.Error != nil:
			fehler = append(fehler, map[string]any{"op": o.Op, "fehler": a.Error.Code + ": " + a.Error.Message})
		}
	}
	if len(fehler) > 0 {
		d, _ := json.Marshal(map[string]any{"n": t.N, "fehler": fehler})
		go b.melde(ereignis{Event: "op.fehler", Data: d})
	}
}

// Nur diese Aufträge reicht die Brücke weiter (alles, was addon.json als Fähigkeit hat).
var erlaubt = map[string]bool{
	"scene.set": true, "scene.patch": true, "screen.open": true, "screen.close": true, "card.clear": true,
	"image.put": true, "image.drop": true, "turn.frame": true, "turn.pack": true, "turn.clear": true, "skin.pack": true, "skin.file": true, "skin.clear": true,
	"volume.set": true, "awake.hold": true, "awake.renew": true, "awake.release": true,
	"face.status": true, "device.status": true, "speak": true,
}

func (b *bruecke) holen(stop <-chan struct{}) {
	var n int64
	warte := time.Second
	for {
		select {
		case <-stop:
			return
		default:
		}
		_, lang := b.clients()
		daten, err := b.anfrage(lang, "GET", fmt.Sprintf("/j/techo5/takt?n=%d", n), nil)
		if err != nil {
			log.Printf("Jarvis nicht erreichbar: %v (neu in %s)", err, warte)
			time.Sleep(warte)
			if warte < 30*time.Second {
				warte *= 2
			}
			continue
		}
		warte = time.Second
		var t takt
		if json.Unmarshal(daten, &t) != nil {
			time.Sleep(time.Second)
			continue
		}
		if t.N < n { // Server neu gestartet: von vorn
			n = 0
		}
		if len(t.Ops) > 0 {
			b.fuehreAus(t)
		}
		n = t.N
	}
}

func lauf(pfad string) error {
	d, err := verbinde(pfad)
	if err != nil {
		return err
	}
	defer d.zu()
	a, err := d.frage("hello", map[string]any{"api": 1}, 10*time.Second)
	if err != nil {
		return err
	}
	if !a.OK {
		return errors.New("hello abgelehnt")
	}
	name, _ := os.Hostname()
	b := &bruecke{d: d, geraet: "techo5-" + name}
	b.setze(einstellungen{})
	b.ladeEinstellungen()
	go b.ereignisse()
	b.melde(ereignis{Event: "addon.start", Data: json.RawMessage(fmt.Sprintf(`{"version":%q}`, version))})
	stop := make(chan struct{})
	go b.holen(stop)
	err = <-d.fehler
	close(stop)
	return err
}

func main() {
	log.SetFlags(0)
	pfad := os.Getenv("TECHO5_ADDON_API")
	if pfad == "" {
		log.Fatal("TECHO5_ADDON_API fehlt: das Programm läuft nur als TECHO5-Add-on")
	}
	for {
		err := lauf(pfad)
		log.Printf("Verbindung zum Daemon weg: %v, neu in 3 s", err)
		time.Sleep(3 * time.Second)
	}
}
