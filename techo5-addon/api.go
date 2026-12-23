package main

// Verbindung zum TECHO5-Daemon (add-on API, docs/addon-api.md bei HuskerMinion/techo5):
// Unix-Socket aus TECHO5_ADDON_API, jede Nachricht = 4 Byte Länge (big-endian) + UTF-8-JSON.

import (
	"bufio"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"sync"
	"time"
)

type antwort struct {
	ID     int64           `json:"id"`
	OK     bool            `json:"ok"`
	Result json.RawMessage `json:"result,omitempty"`
	Error  *struct {
		Code    string `json:"code"`
		Message string `json:"message"`
	} `json:"error,omitempty"`
}

type ereignis struct {
	Event string          `json:"event"`
	Data  json.RawMessage `json:"data,omitempty"`
}

type daemon struct {
	c       net.Conn
	r       *bufio.Reader
	wmu     sync.Mutex
	mu      sync.Mutex
	next    int64
	offen   map[int64]chan antwort
	events  chan ereignis
	fehler  chan error
	letzter time.Time // höchstens 20 Anfragen je Sekunde (Grenze des Daemons)
}

const maxNachricht = 1 << 20

func schreibeRahmen(w io.Writer, b []byte) error {
	var h [4]byte
	binary.BigEndian.PutUint32(h[:], uint32(len(b)))
	if _, err := w.Write(h[:]); err != nil {
		return err
	}
	_, err := w.Write(b)
	return err
}

func leseRahmen(r io.Reader) ([]byte, error) {
	var h [4]byte
	if _, err := io.ReadFull(r, h[:]); err != nil {
		return nil, err
	}
	n := binary.BigEndian.Uint32(h[:])
	if n > maxNachricht {
		return nil, fmt.Errorf("Nachricht zu groß (%d)", n)
	}
	b := make([]byte, n)
	_, err := io.ReadFull(r, b)
	return b, err
}

func verbinde(pfad string) (*daemon, error) {
	c, err := net.Dial("unix", pfad)
	if err != nil {
		return nil, err
	}
	d := &daemon{c: c, r: bufio.NewReaderSize(c, 64<<10), offen: map[int64]chan antwort{},
		events: make(chan ereignis, 256), fehler: make(chan error, 1)}
	go d.lesen()
	return d, nil
}

func (d *daemon) lesen() {
	for {
		b, err := leseRahmen(d.r)
		if err != nil {
			d.fehler <- err
			close(d.events)
			return
		}
		var probe struct {
			Event string `json:"event"`
		}
		_ = json.Unmarshal(b, &probe)
		if probe.Event != "" {
			var e ereignis
			if json.Unmarshal(b, &e) == nil {
				select {
				case d.events <- e:
				default: // Server holt nicht ab: ältestes verwerfen statt den Daemon aufzuhalten
					<-d.events
					d.events <- e
				}
			}
			continue
		}
		var a antwort
		if json.Unmarshal(b, &a) != nil {
			continue
		}
		d.mu.Lock()
		ch := d.offen[a.ID]
		delete(d.offen, a.ID)
		d.mu.Unlock()
		if ch != nil {
			ch <- a
		}
	}
}

// frage schickt eine Anfrage und wartet auf die Antwort.
func (d *daemon) frage(op string, args any, warte time.Duration) (antwort, error) {
	d.mu.Lock()
	d.next++
	id := d.next
	ch := make(chan antwort, 1)
	d.offen[id] = ch
	d.mu.Unlock()
	if args == nil {
		args = map[string]any{}
	}
	b, err := json.Marshal(map[string]any{"id": id, "op": op, "args": args})
	if err != nil {
		return antwort{}, err
	}
	d.wmu.Lock()
	if s := 55*time.Millisecond - time.Since(d.letzter); s > 0 {
		time.Sleep(s)
	}
	d.letzter = time.Now()
	err = schreibeRahmen(d.c, b)
	d.wmu.Unlock()
	if err != nil {
		return antwort{}, err
	}
	select {
	case a := <-ch:
		return a, nil
	case <-time.After(warte):
		d.mu.Lock()
		delete(d.offen, id)
		d.mu.Unlock()
		return antwort{}, errors.New("keine Antwort vom Daemon: " + op)
	}
}

func (d *daemon) zu() { _ = d.c.Close() }
