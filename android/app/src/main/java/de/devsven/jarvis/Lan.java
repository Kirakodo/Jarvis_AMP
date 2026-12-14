package de.devsven.jarvis;

import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

/**
 * Handy als Brücke ins lokale Netz (Hotspot oder WLAN) für die ESP-Geräte.
 * Nur einfache Bausteine: Netze nennen, Ports abklopfen, HTTP an private Adressen,
 * Meshtastic-HTTP-API (toradio/fromradio) und Firmware hochladen. Die Logik bleibt am Server.
 */
final class Lan {
    private Lan() {}

    private static final int MAX_BODY = 2_000_000;

    static String run(String action, String argsJson) {
        try {
            JSONObject a = new JSONObject(argsJson == null || argsJson.isEmpty() ? "{}" : argsJson);
            switch (action) {
                case "lan_nets": return new JSONObject().put("netze", nets()).toString();
                case "lan_knock": return knock(a).toString();
                case "lan_http": return http(a).toString();
                case "lan_radio": return radio(a).toString();
                case "lan_upload": return upload(a).toString();
                default: return err("Unbekannte Handy-Aktion " + action);
            }
        } catch (Throwable t) {
            return err("Handy: " + t.getMessage());
        }
    }

    private static String err(String m) {
        try { return new JSONObject().put("fehler", m == null ? "Fehler" : m).toString(); } catch (Exception e) { return "{\"fehler\":\"Fehler\"}"; }
    }

    /* ---------- Netze ---------- */

    /** Private IPv4-Netze dieses Handys. hotspot = Schnittstelle, über die das Handy selbst Netz verteilt. */
    static JSONArray nets() {
        JSONArray out = new JSONArray();
        try {
            for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!ni.isUp() || ni.isLoopback()) continue;
                String n = ni.getName().toLowerCase(Locale.ROOT);
                if (n.startsWith("rmnet") || n.startsWith("ccmni") || n.startsWith("tun") || n.startsWith("dummy") || n.startsWith("p2p")
                        || n.startsWith("v4-") || n.startsWith("clat") || n.startsWith("ipsec") || n.startsWith("epdg") || n.startsWith("ccinet")) continue;
                for (InterfaceAddress ia : ni.getInterfaceAddresses()) {
                    InetAddress ad = ia.getAddress();
                    if (!(ad instanceof Inet4Address) || !isPrivate(ad.getAddress())) continue;
                    int pre = Math.max(24, Math.min(30, ia.getNetworkPrefixLength()));
                    boolean hs = n.startsWith("ap") || n.startsWith("swlan") || n.startsWith("softap") || n.startsWith("wlan1")
                            || n.startsWith("wlan2") || n.startsWith("bt-pan") || n.startsWith("rndis") || n.startsWith("ncm") || n.startsWith("wigig") || (ad.getHostAddress().endsWith(".1") && !n.equals("wlan0"));
                    out.put(new JSONObject().put("name", ni.getName()).put("ip", ad.getHostAddress())
                            .put("netz", base(ad.getAddress(), pre) + "/" + pre).put("hotspot", hs));
                }
            }
        } catch (Exception ignored) { }
        return out;
    }

    private static String base(byte[] b, int pre) {
        int ip = ((b[0] & 255) << 24) | ((b[1] & 255) << 16) | ((b[2] & 255) << 8) | (b[3] & 255);
        int m = pre == 0 ? 0 : -1 << (32 - pre);
        int n = ip & m;
        return ((n >>> 24) & 255) + "." + ((n >>> 16) & 255) + "." + ((n >>> 8) & 255) + "." + (n & 255);
    }

    static boolean isPrivate(byte[] b) {
        int a = b[0] & 255, c = b[1] & 255;
        return a == 10 || (a == 172 && c >= 16 && c <= 31) || (a == 192 && c == 168) || (a == 169 && c == 254);
    }

    /** Nur IPv4-Adressen im privaten Netz, ohne Namensauflösung. */
    static boolean hostOk(String host) {
        String[] p = host.split("\\.");
        if (p.length != 4) return false;
        byte[] b = new byte[4];
        try {
            for (int i = 0; i < 4; i++) {
                int v = Integer.parseInt(p[i]);
                if (v < 0 || v > 255) return false;
                b[i] = (byte) v;
            }
        } catch (NumberFormatException e) { return false; }
        return isPrivate(b);
    }

    private static List<String> hostsOf(String cidr) {
        List<String> out = new ArrayList<>();
        String[] p = cidr.split("/");
        if (p.length != 2 || !hostOk(p[0])) return out;
        int pre = Math.max(22, Math.min(30, Integer.parseInt(p[1])));
        String[] q = p[0].split("\\.");
        int ip = (Integer.parseInt(q[0]) << 24) | (Integer.parseInt(q[1]) << 16) | (Integer.parseInt(q[2]) << 8) | Integer.parseInt(q[3]);
        int m = -1 << (32 - pre);
        int start = ip & m, count = 1 << (32 - pre);
        for (int i = 1; i < count - 1; i++) {
            int h = start + i;
            out.add(((h >>> 24) & 255) + "." + ((h >>> 16) & 255) + "." + ((h >>> 8) & 255) + "." + (h & 255));
        }
        return out;
    }

    /* ---------- Ports abklopfen ---------- */

    /** 1 = Port offen, 0 = Gerät da, Port zu (RST), -1 = keine Antwort. */
    private static int tryPort(String h, int p, int to) {
        try (Socket s = new Socket()) {
            s.connect(new InetSocketAddress(h, p), to);
            return 1;
        } catch (java.net.ConnectException e) {
            String m = String.valueOf(e.getMessage());
            return m.contains("ECONNREFUSED") || m.toLowerCase(Locale.ROOT).contains("refused") ? 0 : -1;
        } catch (Exception e) {
            return -1;
        }
    }

    /**
     * {netze, hosts, ports, timeout_ms, zweiter_lauf, mdns}: Geräte im Hotspot/WLAN finden.
     * ESPs schlafen im WLAN (Modem-Sleep), die erste Anfrage weckt sie oft nur auf. Darum zwei Durchläufe,
     * dazu die Nachbarliste (ARP) und mDNS, soweit Android sie herausgibt.
     */
    private static JSONObject knock(JSONObject a) throws Exception {
        java.util.LinkedHashSet<String> set = new java.util.LinkedHashSet<>();
        JSONArray hs = a.optJSONArray("hosts");
        if (hs != null) for (int i = 0; i < hs.length(); i++) if (hostOk(hs.optString(i))) set.add(hs.optString(i));
        JSONArray ns = a.optJSONArray("netze");
        List<String> cidrs = new ArrayList<>();
        if (ns != null) for (int i = 0; i < ns.length(); i++) { cidrs.add(ns.optString(i)); set.addAll(hostsOf(ns.optString(i))); }
        JSONObject quellen = new JSONObject();
        // Nachbarn, die Android kennt (ältere Android-Versionen oder ip neigh), zuerst prüfen
        JSONObject arp = neighbours(cidrs);
        quellen.put("arp", arp.length());
        // mDNS parallel (Meshtastic/ThinkKira, ESPHome, WLED, Arduino-OTA melden sich darüber)
        ExecutorService side = Executors.newSingleThreadExecutor();
        Future<JSONObject> md = a.optBoolean("mdns", false) ? side.submit(() -> mdns(cidrs)) : null;
        List<String> hosts = new ArrayList<>(set);
        if (hosts.size() > 2048) hosts = hosts.subList(0, 2048);
        JSONArray ps = a.optJSONArray("ports");
        final int[] ports = new int[ps == null ? 1 : Math.min(8, ps.length())];
        if (ps == null) ports[0] = 80; else for (int i = 0; i < ports.length; i++) ports[i] = ps.optInt(i, 80);
        final int to = Math.max(100, Math.min(3000, a.optInt("timeout_ms", 350)));
        final boolean again = a.optBoolean("zweiter_lauf", false);
        JSONObject live = new JSONObject();
        JSONArray lebt = new JSONArray();
        java.util.Set<String> alive = new java.util.HashSet<>();
        List<String> todo = hosts;
        for (int pass = 0; pass < (again ? 2 : 1) && !todo.isEmpty(); pass++) {
            final int tmo = pass == 0 ? to : Math.min(3000, Math.max(to * 2, 1200));
            ExecutorService ex = Executors.newFixedThreadPool(64);
            List<Future<String>> fs = new ArrayList<>();
            for (String h : todo) {
                fs.add(ex.submit(() -> {
                    StringBuilder open = new StringBuilder();
                    boolean up = false;
                    for (int k = 0; k < ports.length; k++) {
                        int r = tryPort(h, ports[k], tmo);
                        if (r == 1) open.append(open.length() > 0 ? "," : "").append(ports[k]);
                        if (r >= 0) up = true;
                        // Antwortet auf den ersten Port gar nichts, ist dort (noch) kein Gerät: nicht alle Ports abwarten
                        if (k == 0 && r < 0 && !arp.has(h)) break;
                    }
                    return open.length() > 0 ? h + "|" + open : up ? h + "|" : null;
                }));
            }
            for (Future<String> f : fs) {
                String r = f.get();
                if (r == null) continue;
                String[] p = r.split("\\|", -1);
                alive.add(p[0]);
                if (p[1].isEmpty()) continue;
                JSONArray op = new JSONArray();
                for (String x : p[1].split(",")) op.put(Integer.parseInt(x));
                live.put(p[0], op);
            }
            ex.shutdownNow();
            List<String> next = new ArrayList<>();
            for (String h : todo) if (!live.has(h)) next.add(h);
            todo = next;
        }
        for (String h : alive) if (!live.has(h)) lebt.put(h);
        JSONObject mdnsHits = new JSONObject();
        if (md != null) {
            try { mdnsHits = md.get(8, java.util.concurrent.TimeUnit.SECONDS); } catch (Exception ignored) { }
        }
        side.shutdownNow();
        quellen.put("mdns", mdnsHits.length());
        return new JSONObject().put("offen", live).put("lebt", lebt).put("arp", arp).put("mdns", mdnsHits)
                .put("quellen", quellen).put("geprueft", hosts.size()).put("netze", nets());
    }

    private static int ipInt(String ip) {
        String[] q = ip.split("\\.");
        return (Integer.parseInt(q[0]) << 24) | (Integer.parseInt(q[1]) << 16) | (Integer.parseInt(q[2]) << 8) | Integer.parseInt(q[3]);
    }

    private static boolean inAny(String ip, List<String> cidrs) {
        if (cidrs.isEmpty()) return true;
        if (!hostOk(ip)) return false;
        for (String c : cidrs) {
            try {
                String[] p = c.split("/");
                int pre = Integer.parseInt(p[1]);
                int m = pre == 0 ? 0 : -1 << (32 - pre);
                if ((ipInt(ip) & m) == (ipInt(p[0]) & m)) return true;
            } catch (Exception ignored) { }
        }
        return false;
    }

    /** Nachbarliste: /proc/net/arp (bis Android 9) oder "ip neigh" (je nach Gerät). {ip: mac} */
    static JSONObject neighbours(List<String> cidrs) {
        JSONObject out = new JSONObject();
        try (java.io.BufferedReader r = new java.io.BufferedReader(new java.io.FileReader("/proc/net/arp"))) {
            String l;
            while ((l = r.readLine()) != null) {
                String[] f = l.trim().split("\\s+");
                if (f.length >= 4 && hostOk(f[0]) && !"00:00:00:00:00:00".equals(f[3]) && inAny(f[0], cidrs)) out.put(f[0], f[3]);
            }
        } catch (Exception ignored) { }
        for (String cmd : new String[] {"ip neigh show", "/system/bin/ip neigh show"}) {
            if (out.length() > 0) break;
            Process pr = null;
            try {
                pr = Runtime.getRuntime().exec(cmd);
                java.io.BufferedReader r = new java.io.BufferedReader(new java.io.InputStreamReader(pr.getInputStream()));
                String l;
                long until = System.currentTimeMillis() + 2000;
                while (System.currentTimeMillis() < until && (l = r.readLine()) != null) {
                    String[] f = l.trim().split("\\s+");
                    if (f.length < 1 || !hostOk(f[0]) || l.contains("FAILED") || l.contains("INCOMPLETE") || !inAny(f[0], cidrs)) continue;
                    int i = java.util.Arrays.asList(f).indexOf("lladdr");
                    out.put(f[0], i >= 0 && i + 1 < f.length ? f[i + 1] : "");
                }
            } catch (Exception ignored) {
            } finally {
                if (pr != null) pr.destroy();
            }
        }
        return out;
    }

    private static final String[] MDNS_SERVICES = {"_meshtastic._tcp.local", "_http._tcp.local", "_esphomelib._tcp.local",
            "_wled._tcp.local", "_arduino._tcp.local"};

    private static byte[] mdnsQuery() {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        b.write(0); b.write(0); b.write(0); b.write(0);            // ID, Flags
        b.write(0); b.write(MDNS_SERVICES.length);                  // Fragen
        for (int i = 0; i < 6; i++) b.write(0);
        for (String s : MDNS_SERVICES) {
            for (String part : s.split("\\.")) {
                byte[] x = part.getBytes(StandardCharsets.US_ASCII);
                b.write(x.length);
                b.write(x, 0, x.length);
            }
            b.write(0);
            b.write(0); b.write(12);                                // PTR
            b.write(0x80); b.write(1);                              // Antwort direkt an uns (QU), IN
        }
        return b.toByteArray();
    }

    /** mDNS-Anfrage auf jeder passenden Schnittstelle. {ip: [dienste]} */
    static JSONObject mdns(List<String> cidrs) {
        JSONObject out = new JSONObject();
        byte[] q = mdnsQuery();
        List<java.net.MulticastSocket> socks = new ArrayList<>();
        try {
            for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!ni.isUp() || ni.isLoopback()) continue;
                for (InterfaceAddress ia : ni.getInterfaceAddresses()) {
                    InetAddress ad = ia.getAddress();
                    if (!(ad instanceof Inet4Address) || !isPrivate(ad.getAddress()) || !inAny(ad.getHostAddress(), cidrs)) continue;
                    try {
                        java.net.MulticastSocket ms = new java.net.MulticastSocket(new InetSocketAddress(ad, 0));
                        ms.setNetworkInterface(ni);
                        ms.setTimeToLive(255);
                        ms.setSoTimeout(300);
                        socks.add(ms);
                    } catch (Exception ignored) { }
                }
            }
            InetAddress grp = InetAddress.getByName("224.0.0.251");
            long start = System.currentTimeMillis(), until = start + 3500, next = start;
            int sent = 0;
            byte[] buf = new byte[9000];
            while (System.currentTimeMillis() < until && !socks.isEmpty()) {
                if (sent < 3 && System.currentTimeMillis() >= next) {
                    next += 1000;
                    for (java.net.MulticastSocket ms : socks) {
                        try { ms.send(new java.net.DatagramPacket(q, q.length, grp, 5353)); } catch (Exception ignored) { }
                    }
                    sent++;
                }
                for (java.net.MulticastSocket ms : socks) {
                    try {
                        java.net.DatagramPacket p = new java.net.DatagramPacket(buf, buf.length);
                        ms.receive(p);
                        String ip = p.getAddress().getHostAddress();
                        if (!hostOk(ip)) continue;
                        String raw = new String(p.getData(), 0, p.getLength(), StandardCharsets.ISO_8859_1).toLowerCase(Locale.ROOT);
                        JSONArray sv = out.optJSONArray(ip);
                        if (sv == null) { sv = new JSONArray(); out.put(ip, sv); }
                        for (String s : MDNS_SERVICES) {
                            String label = s.split("\\.")[0];
                            if (raw.contains(label) && !sv.toString().contains(s)) sv.put(s + ".");
                        }
                    } catch (Exception ignored) { }
                }
            }
        } catch (Exception ignored) {
        } finally {
            for (java.net.MulticastSocket ms : socks) ms.close();
        }
        return out;
    }

    /* ---------- HTTP an Geräte im lokalen Netz ---------- */

    private static final class Resp {
        int status;
        byte[] body = new byte[0];
        JSONObject headers = new JSONObject();
    }

    /** Einfaches HTTP/1.1 über einen eigenen Socket (Klartext ins lokale Netz, ohne Netzwerk-Sicherheitsregeln der App). */
    private static Resp request(String url, String method, JSONObject headers, byte[] body, int timeoutMs) throws Exception {
        URL u = new URL(url);
        if (!"http".equals(u.getProtocol())) throw new IllegalArgumentException("Nur http:// im lokalen Netz");
        String host = u.getHost();
        if (!hostOk(host)) throw new IllegalArgumentException("Nur private Adressen im lokalen Netz");
        int port = u.getPort() > 0 ? u.getPort() : 80;
        String path = u.getFile().isEmpty() ? "/" : u.getFile();
        try (Socket s = new Socket()) {
            s.connect(new InetSocketAddress(host, port), Math.min(timeoutMs, 4000));
            s.setSoTimeout(timeoutMs);
            StringBuilder h = new StringBuilder();
            h.append(method).append(' ').append(path).append(" HTTP/1.1\r\nHost: ").append(host).append(port != 80 ? ":" + port : "")
                    .append("\r\nUser-Agent: Jarvis\r\nConnection: close\r\nAccept-Encoding: identity\r\n");
            if (headers != null) {
                for (Iterator<String> it = headers.keys(); it.hasNext(); ) {
                    String k = it.next();
                    if (k.matches("[A-Za-z0-9-]{1,40}")) h.append(k).append(": ").append(headers.optString(k).replaceAll("[\r\n]", "")).append("\r\n");
                }
            }
            if (body != null) h.append("Content-Length: ").append(body.length).append("\r\n");
            h.append("\r\n");
            OutputStream os = s.getOutputStream();
            os.write(h.toString().getBytes(StandardCharsets.UTF_8));
            if (body != null) os.write(body);
            os.flush();
            InputStream in = s.getInputStream();
            ByteArrayOutputStream all = new ByteArrayOutputStream();
            byte[] buf = new byte[16384];
            int n;
            while ((n = in.read(buf)) > 0) {
                all.write(buf, 0, n);
                if (all.size() > MAX_BODY + 65536) break;
                // Manche Geräte (Meshtastic/ThinkKira) halten die Verbindung trotz "Connection: close" offen:
                // fertig, sobald die Antwort vollständig ist, statt bis zur Zeitüberschreitung zu warten.
                if (complete(all.toByteArray(), method)) break;
            }
            return parse(all.toByteArray());
        }
    }

    /** Ist die Antwort vollständig (Content-Length erreicht, letzter Chunk da, oder ohne Inhalt)? */
    static boolean complete(byte[] raw, String method) {
        int i = indexOf(raw, "\r\n\r\n".getBytes(StandardCharsets.US_ASCII));
        if (i < 0) return false;
        String head = new String(raw, 0, i, StandardCharsets.ISO_8859_1);
        String low = head.toLowerCase(Locale.ROOT);
        int body = raw.length - (i + 4);
        String[] first = head.split("\r\n", 2)[0].split(" ");
        int st = 0;
        try { st = first.length > 1 ? Integer.parseInt(first[1]) : 0; } catch (NumberFormatException ignored) { }
        if ("HEAD".equals(method) || st == 204 || st == 304 || (st >= 100 && st < 200)) return true;
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("(?m)^content-length:\\s*(\\d+)").matcher(low);
        if (m.find()) return body >= Long.parseLong(m.group(1));
        if (low.matches("(?s).*transfer-encoding:[^\\r\\n]*chunked.*")) {
            return indexOf(raw, "\r\n0\r\n\r\n".getBytes(StandardCharsets.US_ASCII), i + 2) >= 0
                    || (body >= 5 && new String(raw, i + 4, 5, StandardCharsets.ISO_8859_1).equals("0\r\n\r\n"));
        }
        return false;  // ohne Längenangabe: bis das Gerät die Verbindung schließt
    }

    private static Resp parse(byte[] raw) throws Exception {
        Resp r = new Resp();
        int i = indexOf(raw, "\r\n\r\n".getBytes(StandardCharsets.US_ASCII));
        if (i < 0) throw new IllegalStateException("Keine gültige Antwort");
        String[] lines = new String(raw, 0, i, StandardCharsets.ISO_8859_1).split("\r\n");
        String[] st = lines[0].split(" ");
        r.status = st.length > 1 ? Integer.parseInt(st[1]) : 0;
        boolean chunked = false;
        for (int k = 1; k < lines.length; k++) {
            int c = lines[k].indexOf(':');
            if (c <= 0) continue;
            String name = lines[k].substring(0, c).trim(), val = lines[k].substring(c + 1).trim();
            r.headers.put(name, val);
            if (name.equalsIgnoreCase("Transfer-Encoding") && val.toLowerCase(Locale.ROOT).contains("chunked")) chunked = true;
        }
        int start = i + 4;
        if (!chunked) {
            int len = Math.min(raw.length - start, MAX_BODY);
            r.body = new byte[Math.max(0, len)];
            System.arraycopy(raw, start, r.body, 0, r.body.length);
            return r;
        }
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        int p = start;
        while (p < raw.length) {
            int e = indexOf(raw, "\r\n".getBytes(StandardCharsets.US_ASCII), p);
            if (e < 0) break;
            String sz = new String(raw, p, e - p, StandardCharsets.ISO_8859_1).split(";")[0].trim();
            int len = sz.isEmpty() ? 0 : Integer.parseInt(sz, 16);
            if (len == 0) break;
            p = e + 2;
            out.write(raw, p, Math.min(len, raw.length - p));
            p += len + 2;
        }
        r.body = out.toByteArray();
        return r;
    }

    private static int indexOf(byte[] a, byte[] b) { return indexOf(a, b, 0); }

    private static int indexOf(byte[] a, byte[] b, int from) {
        outer:
        for (int i = from; i <= a.length - b.length; i++) {
            for (int j = 0; j < b.length; j++) if (a[i + j] != b[j]) continue outer;
            return i;
        }
        return -1;
    }

    private static JSONObject respJson(Resp r) throws Exception {
        return new JSONObject().put("status", r.status).put("headers", r.headers)
                .put("body_b64", Base64.encodeToString(r.body, Base64.NO_WRAP));
    }

    /** Mehrere Anfragen gleichzeitig: {anfragen: [{url, methode, headers, body_b64, timeout}]} */
    private static JSONObject http(JSONObject a) throws Exception {
        JSONArray rq = a.optJSONArray("anfragen");
        if (rq == null) rq = new JSONArray().put(a);
        int n = Math.min(rq.length(), 400);
        ExecutorService ex = Executors.newFixedThreadPool(Math.max(1, Math.min(24, n)));
        List<Future<JSONObject>> fs = new ArrayList<>();
        for (int i = 0; i < n; i++) {
            JSONObject q = rq.getJSONObject(i);
            fs.add(ex.submit(() -> {
                try {
                    String b64 = q.optString("body_b64", "");
                    byte[] body = b64.isEmpty() ? null : Base64.decode(b64, Base64.DEFAULT);
                    String m = q.optString("methode", body != null ? "POST" : "GET").toUpperCase(Locale.ROOT);
                    int to = (int) Math.max(500, Math.min(240_000, q.optDouble("timeout", 6) * 1000));
                    return respJson(request(q.getString("url"), m, q.optJSONObject("headers"), body, to));
                } catch (Throwable t) {
                    return new JSONObject().put("status", 0).put("fehler", String.valueOf(t.getMessage()));
                }
            }));
        }
        JSONArray out = new JSONArray();
        for (Future<JSONObject> f : fs) out.put(f.get());
        ex.shutdownNow();
        return new JSONObject().put("antworten", out);
    }

    /* ---------- Meshtastic-HTTP-API (ThinkKira per WLAN) ---------- */

    /** {base: http://ip/api/v1, put_b64: [...], drain_s, stop_leer}: Pakete schicken, dann fromradio leeren. */
    private static JSONObject radio(JSONObject a) throws Exception {
        String base = a.getString("base");
        JSONObject ct = new JSONObject().put("Content-Type", "application/x-protobuf");
        JSONArray put = a.optJSONArray("put_b64");
        if (put != null) {
            for (int i = 0; i < put.length(); i++) {
                byte[] pkt = Base64.decode(put.getString(i), Base64.DEFAULT);
                Resp r = null;
                Exception last = null;
                for (int t = 0; t < 3 && r == null; t++) {  // ESP im Stromsparmodus antwortet manchmal zu spät: nochmal
                    try { r = request(base + "/toradio", "PUT", ct, pkt, 8000 + 4000 * t); } catch (java.io.IOException e) { last = e; Thread.sleep(400); }
                }
                if (r == null) throw new IllegalStateException("Gerät antwortet nicht (" + (last == null ? "?" : last.getMessage()) + ")");
                if (r.status >= 400) throw new IllegalStateException("Gerät lehnt ab (HTTP " + r.status + ")");
                Thread.sleep(150);
            }
        }
        long until = System.currentTimeMillis() + (long) (Math.max(1, Math.min(30, a.optDouble("drain_s", 4))) * 1000);
        boolean stop = a.optBoolean("stop_leer", false);
        JSONArray frames = new JSONArray();
        int empty = 0;
        JSONObject acc = new JSONObject().put("Accept", "application/x-protobuf");
        int slow = 0;
        while (System.currentTimeMillis() < until) {
            Resp r;
            try {
                r = request(base + "/fromradio?all=false", "GET", acc, null, 8000);
            } catch (java.io.IOException e) {  // einzelne Zeitüberschreitung: weiter versuchen statt alles abzubrechen
                if (++slow >= 4 && frames.length() == 0) throw new IllegalStateException("Gerät antwortet nicht (" + e.getMessage() + ")");
                if (slow >= 8) break;
                until = Math.max(until, System.currentTimeMillis() + 2000);
                continue;
            }
            if (r.status == 200 && r.body.length > 0) {
                frames.put(Base64.encodeToString(r.body, Base64.NO_WRAP));
                empty = 0;
                if (frames.length() > 600) break;
            } else {
                empty++;
                if (stop && frames.length() > 0 && empty >= 3) break;
                Thread.sleep(250);
            }
        }
        return new JSONObject().put("frames", frames);
    }

    /* ---------- Firmware hochladen ---------- */

    /** {quelle: https-URL der Firmware, ziel: http://ip/update, feld, dateiname, headers, vorher: [urls]} */
    private static JSONObject upload(JSONObject a) throws Exception {
        String src = a.getString("quelle");
        if (!src.startsWith("https://")) throw new IllegalArgumentException("Firmware nur von https-Adressen");
        HttpURLConnection c = (HttpURLConnection) new URL(src).openConnection();
        c.setConnectTimeout(15000);
        c.setReadTimeout(60000);
        c.setInstanceFollowRedirects(true);
        if (c.getResponseCode() >= 400) throw new IllegalStateException("Firmware-Download HTTP " + c.getResponseCode());
        ByteArrayOutputStream fw = new ByteArrayOutputStream();
        try (InputStream in = c.getInputStream()) {
            byte[] buf = new byte[32768];
            int n;
            while ((n = in.read(buf)) > 0) {
                fw.write(buf, 0, n);
                if (fw.size() > 16_000_000) throw new IllegalStateException("Firmware zu groß");
            }
        }
        JSONObject hd = a.optJSONObject("headers");
        JSONArray pre = a.optJSONArray("vorher");
        if (pre != null) for (int i = 0; i < pre.length(); i++) {
            try { request(pre.getString(i), "GET", hd, null, 8000); } catch (Exception ignored) { }
        }
        String b = "----jarvis" + System.nanoTime();
        String field = a.optString("feld", "update"), name = a.optString("dateiname", "firmware.bin").replaceAll("[\"\r\n]", "");
        ByteArrayOutputStream body = new ByteArrayOutputStream(fw.size() + 512);
        body.write(("--" + b + "\r\nContent-Disposition: form-data; name=\"" + field + "\"; filename=\"" + name
                + "\"\r\nContent-Type: application/octet-stream\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        body.write(fw.toByteArray());
        body.write(("\r\n--" + b + "--\r\n").getBytes(StandardCharsets.UTF_8));
        JSONObject h2 = new JSONObject(hd == null ? "{}" : hd.toString()).put("Content-Type", "multipart/form-data; boundary=" + b);
        Resp r = request(a.getString("ziel"), "POST", h2, body.toByteArray(), 240_000);
        return new JSONObject().put("status", r.status).put("groesse", fw.size())
                .put("text", new String(r.body, 0, Math.min(r.body.length, 4000), StandardCharsets.UTF_8));
    }

}
