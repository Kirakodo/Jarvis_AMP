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
                if (n.startsWith("rmnet") || n.startsWith("ccmni") || n.startsWith("tun") || n.startsWith("dummy") || n.startsWith("p2p")) continue;
                for (InterfaceAddress ia : ni.getInterfaceAddresses()) {
                    InetAddress ad = ia.getAddress();
                    if (!(ad instanceof Inet4Address) || !isPrivate(ad.getAddress())) continue;
                    int pre = Math.max(24, Math.min(30, ia.getNetworkPrefixLength()));
                    boolean hs = n.startsWith("ap") || n.startsWith("swlan") || n.startsWith("softap") || n.startsWith("wlan1")
                            || n.startsWith("wigig") || (ad.getHostAddress().endsWith(".1") && !n.equals("wlan0"));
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

    private static JSONObject knock(JSONObject a) throws Exception {
        List<String> hosts = new ArrayList<>();
        JSONArray hs = a.optJSONArray("hosts");
        if (hs != null) for (int i = 0; i < hs.length(); i++) if (hostOk(hs.optString(i))) hosts.add(hs.optString(i));
        JSONArray ns = a.optJSONArray("netze");
        if (ns != null) for (int i = 0; i < ns.length(); i++) hosts.addAll(hostsOf(ns.optString(i)));
        if (hosts.size() > 2048) hosts = hosts.subList(0, 2048);
        JSONArray ps = a.optJSONArray("ports");
        final int[] ports = new int[ps == null ? 1 : Math.min(6, ps.length())];
        if (ps == null) ports[0] = 80; else for (int i = 0; i < ports.length; i++) ports[i] = ps.optInt(i, 80);
        final int to = Math.max(100, Math.min(3000, a.optInt("timeout_ms", 350)));
        ExecutorService ex = Executors.newFixedThreadPool(64);
        List<Future<String>> fs = new ArrayList<>();
        for (String h : hosts) {
            fs.add(ex.submit(() -> {
                StringBuilder open = new StringBuilder();
                for (int p : ports) {
                    try (Socket s = new Socket()) {
                        s.connect(new InetSocketAddress(h, p), to);
                        open.append(open.length() > 0 ? "," : "").append(p);
                    } catch (Exception ignored) { }
                }
                return open.length() > 0 ? h + "|" + open : null;
            }));
        }
        JSONObject live = new JSONObject();
        for (Future<String> f : fs) {
            String r = f.get();
            if (r == null) continue;
            String[] p = r.split("\\|");
            JSONArray op = new JSONArray();
            for (String x : p[1].split(",")) op.put(Integer.parseInt(x));
            live.put(p[0], op);
        }
        ex.shutdownNow();
        return new JSONObject().put("offen", live).put("geprueft", hosts.size());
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
            }
            return parse(all.toByteArray());
        }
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
                Resp r = request(base + "/toradio", "PUT", ct, Base64.decode(put.getString(i), Base64.DEFAULT), 6000);
                if (r.status >= 400) throw new IllegalStateException("Gerät lehnt ab (HTTP " + r.status + ")");
                Thread.sleep(150);
            }
        }
        long until = System.currentTimeMillis() + (long) (Math.max(1, Math.min(30, a.optDouble("drain_s", 4))) * 1000);
        boolean stop = a.optBoolean("stop_leer", false);
        JSONArray frames = new JSONArray();
        int empty = 0;
        JSONObject acc = new JSONObject().put("Accept", "application/x-protobuf");
        while (System.currentTimeMillis() < until) {
            Resp r = request(base + "/fromradio?all=false", "GET", acc, null, 6000);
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
