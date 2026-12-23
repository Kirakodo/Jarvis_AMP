package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestRahmen(t *testing.T) {
	var b bytes.Buffer
	if err := schreibeRahmen(&b, []byte(`{"a":1}`)); err != nil {
		t.Fatal(err)
	}
	if got := b.Bytes()[:4]; !bytes.Equal(got, []byte{0, 0, 0, 7}) {
		t.Fatalf("Länge big-endian erwartet, bekam %v", got)
	}
	d, err := leseRahmen(&b)
	if err != nil || string(d) != `{"a":1}` {
		t.Fatalf("zurück gelesen: %q %v", d, err)
	}
	b.Reset()
	b.Write([]byte{0x7f, 0, 0, 0})
	if _, err := leseRahmen(&b); err == nil {
		t.Fatal("zu große Nachricht muss abgelehnt werden")
	}
}

// falscherDaemon spielt den TECHO5-Daemon: beantwortet jede Anfrage mit ok und merkt sich die Aufträge.
type falscherDaemon struct {
	mu   sync.Mutex
	ops  []string
	conn net.Conn
}

func (f *falscherDaemon) lauf(t *testing.T, l net.Listener) {
	c, err := l.Accept()
	if err != nil {
		return
	}
	f.mu.Lock()
	f.conn = c
	f.mu.Unlock()
	for {
		b, err := leseRahmen(c)
		if err != nil {
			return
		}
		var r struct {
			ID int64  `json:"id"`
			Op string `json:"op"`
		}
		_ = json.Unmarshal(b, &r)
		f.mu.Lock()
		f.ops = append(f.ops, r.Op)
		f.mu.Unlock()
		res := `{}`
		if r.Op == "settings.get" {
			res = `{"values":{}}`
		}
		_ = schreibeRahmen(c, []byte(`{"id":`+itoa(r.ID)+`,"ok":true,"result":`+res+`}`))
	}
}

func (f *falscherDaemon) ereignis(s string) {
	f.mu.Lock()
	defer f.mu.Unlock()
	_ = schreibeRahmen(f.conn, []byte(s))
}

func (f *falscherDaemon) hat(op string) bool {
	f.mu.Lock()
	defer f.mu.Unlock()
	for _, o := range f.ops {
		if o == op {
			return true
		}
	}
	return false
}

func itoa(n int64) string { b, _ := json.Marshal(n); return string(b) }

func TestBrueckeGanz(t *testing.T) {
	dir := t.TempDir()
	sock := filepath.Join(dir, "api.sock")
	l, err := net.Listen("unix", sock)
	if err != nil {
		t.Skip("kein Unix-Socket:", err)
	}
	defer l.Close()
	fd := &falscherDaemon{}
	go fd.lauf(t, l)

	var mu sync.Mutex
	var ereignisse []string
	gesendet := false
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if u, p, _ := r.BasicAuth(); u != "jarvis" || p != "geheim" {
			w.WriteHeader(401)
			return
		}
		switch r.URL.Path {
		case "/j/techo5/ereignis":
			var e ereignis
			_ = json.NewDecoder(r.Body).Decode(&e)
			mu.Lock()
			ereignisse = append(ereignisse, e.Event)
			mu.Unlock()
			w.Write([]byte(`{"ok":true}`))
		case "/j/techo5/takt":
			mu.Lock()
			erst := !gesendet
			gesendet = true
			mu.Unlock()
			if erst {
				w.Write([]byte(`{"n":2,"ops":[{"op":"scene.set","args":{"on":"page","scene":{"type":"column"}}},{"op":"rm.rf","args":{}}]}`))
				return
			}
			time.Sleep(200 * time.Millisecond)
			w.Write([]byte(`{"n":2,"ops":[]}`))
		default:
			w.WriteHeader(404)
		}
	}))
	defer srv.Close()

	d, err := verbinde(sock)
	if err != nil {
		t.Fatal(err)
	}
	defer d.zu()
	b := &bruecke{d: d, geraet: "techo5-test", e: einstellungen{Server: srv.URL, Passwort: "geheim"},
		web: srv.Client(), lang: srv.Client()}
	go b.ereignisse()
	stop := make(chan struct{})
	defer close(stop)
	go b.holen(stop)
	for i := 0; i < 100 && !fd.hat(""); i++ { // erst wenn der Daemon die Verbindung hat
		fd.mu.Lock()
		da := fd.conn != nil
		fd.mu.Unlock()
		if da {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	fd.ereignis(`{"event":"touch","data":{"id":"sicht_menue","on":"page"}}`)

	frist := time.Now().Add(5 * time.Second)
	for time.Now().Before(frist) {
		mu.Lock()
		n := strings.Join(ereignisse, ",")
		mu.Unlock()
		if fd.hat("scene.set") && strings.Contains(n, "touch") && strings.Contains(n, "op.fehler") {
			break
		}
		time.Sleep(50 * time.Millisecond)
	}
	if !fd.hat("scene.set") {
		t.Error("scene.set kam nicht beim Daemon an")
	}
	if fd.hat("rm.rf") {
		t.Error("ein nicht erlaubter Auftrag wurde weitergereicht")
	}
	mu.Lock()
	defer mu.Unlock()
	if !strings.Contains(strings.Join(ereignisse, ","), "touch") {
		t.Errorf("Tippen wurde nicht an Jarvis gemeldet: %v", ereignisse)
	}
	if !strings.Contains(strings.Join(ereignisse, ","), "op.fehler") {
		t.Errorf("abgelehnter Auftrag wurde nicht gemeldet: %v", ereignisse)
	}
}

func TestOhneAdresse(t *testing.T) {
	b := &bruecke{web: http.DefaultClient}
	if _, err := b.anfrage(b.web, "GET", "/j/techo5/ping", nil); err == nil || !strings.Contains(err.Error(), "Adresse") {
		t.Fatalf("ohne Jarvis-Adresse muss es klar scheitern: %v", err)
	}
}

func TestFingerabdruck(t *testing.T) {
	srv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.Write([]byte(`{"ok":true}`)) }))
	defer srv.Close()
	h := sha256.Sum256(srv.Certificate().Raw)
	fp := hex.EncodeToString(h[:])
	b := &bruecke{geraet: "t"}
	b.setze(einstellungen{Server: srv.URL, Fingerabdruck: strings.ToUpper(fp)})
	if _, err := b.anfrage(b.web, "GET", "/j/techo5/ping", nil); err != nil {
		t.Fatalf("richtiger Fingerabdruck muss gehen: %v", err)
	}
	b.setze(einstellungen{Server: srv.URL, Fingerabdruck: strings.Repeat("ab", 32)})
	if _, err := b.anfrage(b.web, "GET", "/j/techo5/ping", nil); err == nil {
		t.Fatal("falscher Fingerabdruck muss abgelehnt werden")
	}
	b.setze(einstellungen{Server: srv.URL})
	if _, err := b.anfrage(b.web, "GET", "/j/techo5/ping", nil); err == nil {
		t.Fatal("selbst signiert ohne Fingerabdruck muss abgelehnt werden")
	}
}
