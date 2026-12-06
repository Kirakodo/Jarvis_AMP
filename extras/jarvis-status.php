<?php
/**
 * Prüfseite für Jarvis: Die App prüft sich selbst und meldet jedes Teil einzeln.
 *
 * So geht's:
 *  1. Diese Datei in den Web-Ordner der App hochladen (z. B. per FTP oder Datei-Manager des Hosters).
 *  2. Unten bei $CONFIG die Werte eintragen. Nicht genutzte Teile leer lassen (''), dann werden sie übersprungen.
 *  3. In Jarvis: Einstellungen → Verbindungen → Apps und Systeme → Art „Prüfseite (JSON)“,
 *     Adresse dieser Datei und als Prüfschlüssel den Wert von 'token' eintragen.
 *
 * Antwort: {"ok": true, "checks": {"php": {"ok": true, "msg": "…"}, "datenbank": {…}, …}}
 * Ohne gültigen Schlüssel antwortet die Seite mit 403 und verrät nichts.
 */

$CONFIG = [
    // Langer Zufallswert, z. B. 40 Zeichen. Derselbe Wert kommt in Jarvis als „Prüfschlüssel“.
    'token' => '',

    // Datenbank (MySQL/MariaDB). Leer lassen, wenn die App keine nutzt.
    // Tipp: Steht die Verbindung schon in einer Konfig-Datei der App, kann man sie hier mit require einbinden.
    'db_host' => '',
    'db_name' => '',
    'db_user' => '',
    'db_pass' => '',

    // HiDrive über WebDAV (WebDAV muss in HiDrive freigeschaltet sein).
    'hidrive_url'  => 'https://webdav.hidrive.strato.com/',
    'hidrive_user' => '',
    'hidrive_pass' => '',

    // AMP-Server, so wie die App ihn erreicht (Adresse des Panels oder der Schnittstelle). Leer = überspringen.
    'amp_url' => '',

    // Weitere Adressen, die die App braucht: 'Name' => 'https://…'
    'urls' => [
        // 'Zahlungsdienst' => 'https://api.example.org/health',
    ],

    // Ordner, in die die App schreiben muss (relativ zu dieser Datei oder absolut).
    'writable' => [
        // 'uploads',
    ],

    // Warnung, wenn weniger als so viele MB Webspace frei sind (0 = aus).
    'min_free_mb' => 200,
];

// ---------------------------------------------------------------------------

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Robots-Tag: noindex');

function jarvis_token(): string {
    if (!empty($_SERVER['HTTP_X_JARVIS_TOKEN'])) return (string)$_SERVER['HTTP_X_JARVIS_TOKEN'];
    $auth = $_SERVER['HTTP_AUTHORIZATION'] ?? ($_SERVER['REDIRECT_HTTP_AUTHORIZATION'] ?? '');
    if (stripos($auth, 'Bearer ') === 0) return trim(substr($auth, 7));
    return (string)($_GET['token'] ?? '');
}

if (strlen($CONFIG['token']) < 16 || !hash_equals($CONFIG['token'], jarvis_token())) {
    http_response_code(403);
    echo json_encode(['ok' => false, 'msg' => 'kein Zugriff']);
    exit;
}

function jarvis_http(string $url, string $method = 'GET', array $opts = []): array {
    if (!function_exists('curl_init')) return [0, 'curl fehlt', 0];
    $ch = curl_init($url);
    curl_setopt_array($ch, [
        CURLOPT_CUSTOMREQUEST => $method,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_FOLLOWLOCATION => true,
        CURLOPT_CONNECTTIMEOUT => 8,
        CURLOPT_TIMEOUT => 15,
        CURLOPT_USERAGENT => 'Jarvis-Status/1.0',
    ] + $opts);
    $t0 = microtime(true);
    $body = curl_exec($ch);
    $ms = (int)((microtime(true) - $t0) * 1000);
    $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
    $err = $body === false ? curl_error($ch) : '';
    curl_close($ch);
    return [$code, $err, $ms];
}

$checks = [];

$checks['php'] = ['ok' => true, 'msg' => 'PHP ' . PHP_VERSION];

if ($CONFIG['db_host'] !== '') {
    try {
        $t0 = microtime(true);
        $pdo = new PDO("mysql:host={$CONFIG['db_host']};dbname={$CONFIG['db_name']};charset=utf8mb4",
            $CONFIG['db_user'], $CONFIG['db_pass'], [PDO::ATTR_TIMEOUT => 5, PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
        $pdo->query('SELECT 1');
        $checks['datenbank'] = ['ok' => true, 'msg' => (int)((microtime(true) - $t0) * 1000) . ' ms'];
    } catch (Throwable $e) {
        $checks['datenbank'] = ['ok' => false, 'msg' => 'keine Verbindung'];
    }
}

if ($CONFIG['hidrive_user'] !== '') {
    [$code, $err, $ms] = jarvis_http($CONFIG['hidrive_url'], 'PROPFIND', [
        CURLOPT_USERPWD => $CONFIG['hidrive_user'] . ':' . $CONFIG['hidrive_pass'],
        CURLOPT_HTTPHEADER => ['Depth: 0'],
    ]);
    $ok = in_array($code, [200, 207], true);
    $checks['hidrive'] = ['ok' => $ok, 'msg' => $ok ? "$ms ms" : ($code === 401 ? 'Anmeldung abgelehnt' : ($err ?: "HTTP $code"))];
}

if ($CONFIG['amp_url'] !== '') {
    [$code, $err, $ms] = jarvis_http($CONFIG['amp_url']);
    $ok = $code > 0 && $code < 500;
    $checks['amp'] = ['ok' => $ok, 'msg' => $ok ? "erreichbar, $ms ms" : ($err ?: "HTTP $code")];
}

foreach ($CONFIG['urls'] as $name => $url) {
    [$code, $err, $ms] = jarvis_http($url);
    $ok = $code > 0 && $code < 400;
    $checks[(string)$name] = ['ok' => $ok, 'msg' => $ok ? "$ms ms" : ($err ?: "HTTP $code")];
}

foreach ($CONFIG['writable'] as $dir) {
    $path = ($dir !== '' && $dir[0] === '/') ? $dir : __DIR__ . '/' . $dir;
    $checks['schreiben ' . basename($dir)] = ['ok' => is_dir($path) && is_writable($path), 'msg' => is_dir($path) ? '' : 'Ordner fehlt'];
}

if ($CONFIG['min_free_mb'] > 0) {
    $free = @disk_free_space(__DIR__);
    if ($free !== false) {
        $mb = (int)($free / 1048576);
        $checks['speicher'] = ['ok' => $mb >= $CONFIG['min_free_mb'], 'msg' => "$mb MB frei"];
    }
}

$ok = true;
foreach ($checks as $c) { $ok = $ok && $c['ok']; }
echo json_encode(['ok' => $ok, 'checks' => $checks, 'time' => date('c')], JSON_UNESCAPED_UNICODE);
