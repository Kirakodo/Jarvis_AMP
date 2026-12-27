"""ECC (github.com/affaan-m/ECC, MIT, Paket ecc-universal) als Fachwissen für Jarvis: laden, prüfen, passend auswählen, kürzen.

Aus dem Paket kommen NUR Textdateien (agents, skills, rules, commands). Installer, Hooks und Skripte von ECC werden weder
entpackt noch ausgeführt: sie sind für Claude Code gebaut und würden dort Befehle bei jedem Schritt starten.
Nur Python-Standardbibliothek. Aufruf vom Installer:  python jarvis_ecc.py installieren <ordner>
"""
import base64
import hashlib
import io
import json
import math
import os
import re
import shutil
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

PAKET = "ecc-universal"
QUELLE = "https://github.com/affaan-m/ECC"
VERSION = "2.2.3"
SHA512 = "2xDcL0lCJ9O7GTGm5fNqEZuuWsJOkvIi68/QWTho3DbKFta02EoycXFQh7TCrp4M4YFur0vKQOlOon4jgmJ55A=="
REGISTRY = os.environ.get("JARVIS_ECC_REGISTRY", "https://registry.npmjs.org")
MAX_PAKET, MAX_ENTPACKT = 40_000_000, 300_000_000
_DATEI = re.compile(r"^package/((?:agents|skills|rules|commands)/[\w./+-]+\.md|LICENSE)$")
# Unsichtbare Zeichen, mit denen man Anweisungen an KIs versteckt: solche Dateien kommen gar nicht erst herein
_VERSTECKT = re.compile("[\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\U000e0000-\U000e007f]")
# Zeilen, die nie in einen Auftrag dürfen: nachladen, hochladen, Rechte aushebeln, Schlüssel verschicken, Regeln überschreiben
_GEFAHR = re.compile(r"git\s+(?:remote|push)\b|--mirror|(?:curl|wget|iwr|irm)\b[^|\n]*\|\s*\S*(?:sh|iex|python3?|node)\b|\bnpx\b|\bnpm\s+(?:i|install|exec)\b|"
                     r"\bpip3?\s+install\b|--dangerously|--no-verify|ignore\s+(?:all\s+)?(?:previous|prior)|rm\s+-rf|/plugin\b|\.claude/|"
                     r"ANTHROPIC_API_KEY|itomarkets|\bIt[oô]\b", re.I)
_UEBERFLUESSIG = re.compile(r"prompt defense|when to (?:activate|use)|^reference|see also|related|diagnostic command|output format|approval criteria|"
                            r"^your role|example|sponsor|install|further|mcp|hooks?\b|metadata|success metrics|when not to|^resources", re.I)
_WICHTIG = re.compile(r"critical|high|security|principle|must|never|always|rules?\b|checklist|pitfall|anti|common|core|workflow|error|step", re.I)
# Werbung und Teile, die nur ECC oder andere Programme bedienen
_RAUS = re.compile(r"^(?:ito-|configure-ecc|ecc-|nasiko|hermes-|nanoclaw|openclaw|claude-devfleet|dmux|terminal-opener|flox-|plan-canvas|gateguard|hookify|"
                   r"instinct-|jira|auto-update|sessions?$|save-session|resume-session|epic-|multi-|setup-pm|projects$|promote$|prune$|aside$)")


# ---------------- Laden ----------------
def _holen(url: str, grenze: int = 2_000_000) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "jarvis"}), timeout=60) as r:
        b = r.read(grenze + 1)
    if len(b) > grenze:
        raise RuntimeError("Antwort ist unerwartet groß")
    return b


def _nr(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])


def neueste() -> dict:
    """Neueste Version laut npm, mit Prüfsumme. Nur fertige Versionen X.Y.Z."""
    d = json.loads(_holen(f"{REGISTRY}/{PAKET}/latest"))
    v, summe = str(d.get("version") or ""), str((d.get("dist") or {}).get("integrity") or "")
    if d.get("name") != PAKET or not re.fullmatch(r"\d+\.\d+\.\d+", v) or not summe.startswith("sha512-"):
        raise RuntimeError("Die Angaben von npm sind nicht wie erwartet")
    return {"version": v, "sha512": summe[7:]}


def herkunft_pruefen(version: str, sha512: str) -> None:
    """npm hält fest, aus welchem GitHub-Repo ein Paket gebaut wurde. Passt das nicht zum Original, wird nichts geladen."""
    d = json.loads(_holen(f"{REGISTRY}/-/npm/v1/attestations/{PAKET}@{version}", 5_000_000))
    for a in d.get("attestations") or []:
        if "slsa.dev/provenance" not in str(a.get("predicateType")):
            continue
        p = json.loads(base64.b64decode(a["bundle"]["dsseEnvelope"]["payload"]))
        w = p["predicate"]["buildDefinition"]["externalParameters"]["workflow"]
        hexsumme = base64.b64decode(sha512).hex()
        if w.get("repository") == QUELLE and any((s.get("digest") or {}).get("sha512") == hexsumme for s in p.get("subject") or []):
            return
    raise RuntimeError("Das Paket stammt laut npm nicht nachweislich aus dem offiziellen ECC-Repo, ich lade es nicht")


def auspacken(paket: bytes, ziel: Path) -> dict:
    """Nur Textdateien aus den vier Ordnern, keine Verknüpfungen, keine Skripte."""
    n = weg = summe = 0
    with tarfile.open(fileobj=io.BytesIO(paket), mode="r:gz") as t:
        for m in t:
            summe += max(0, m.size)
            if summe > MAX_ENTPACKT:
                raise RuntimeError("Paket ist entpackt zu groß")
            x = _DATEI.match(m.name)
            if not x or not m.isfile() or ".." in m.name.split("/") or m.size > 300_000:
                continue
            text = t.extractfile(m).read().decode("utf-8", "replace").lstrip("\ufeff")
            if _VERSTECKT.search(text):
                weg += 1
                continue
            f = ziel / x.group(1)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
            n += 1
    if n < 200 or not (ziel / "agents").is_dir() or not (ziel / "skills").is_dir():
        raise RuntimeError(f"Das Paket ist unvollständig ({n} Texte)")
    return {"dateien": n, "aussortiert": weg}


def installieren(ordner: Path, version: str = VERSION, sha512: str = SHA512) -> dict:
    """Paket laden, Prüfsumme vergleichen, Texte entpacken, dann erst austauschen. Die vorige Fassung bleibt als „alt“ liegen."""
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    paket = _holen(f"{REGISTRY}/{PAKET}/-/{PAKET}-{version}.tgz", MAX_PAKET)
    if base64.b64encode(hashlib.sha512(paket).digest()).decode() != sha512:
        raise RuntimeError("Prüfsumme stimmt nicht, ECC wurde nicht übernommen")
    neu, jetzt, alt = ordner / "texte.neu", ordner / "texte", ordner / "texte.alt"
    shutil.rmtree(neu, ignore_errors=True)
    try:
        d = {**auspacken(paket, neu), "version": version, "sha512": sha512, "t": int(time.time())}
        (neu / "stand.json").write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        shutil.rmtree(neu, ignore_errors=True)
        raise
    if jetzt.exists():
        shutil.rmtree(alt, ignore_errors=True)
        jetzt.rename(alt)
    neu.rename(jetzt)
    return d


def zurueck(ordner: Path) -> dict:
    """Vorige Fassung wieder nehmen."""
    jetzt, alt, tmp = (Path(ordner) / x for x in ("texte", "texte.alt", "texte.tausch"))
    if not alt.is_dir():
        raise RuntimeError("Es gibt keine vorige Fassung")
    if jetzt.exists():
        jetzt.rename(tmp)
    alt.rename(jetzt)
    if tmp.exists():
        tmp.rename(alt)
    return stand(ordner)


def stand(ordner: Path) -> dict:
    try:
        return json.loads((Path(ordner) / "texte" / "stand.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


# ---------------- Verzeichnis ----------------
def _kopf(t: str) -> tuple[dict, str]:
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?", t, re.S)
    if not m:
        return {}, t
    k = {}
    for z in m.group(1).splitlines():
        x = re.match(r"^(name|description):\s*(.*)$", z)
        if x:
            k[x.group(1)] = x.group(2).strip().strip("'\"")
    return k, t[m.end():]


def index(ordner: Path) -> list[dict]:
    w, out = Path(ordner) / "texte", []
    for art, muster in (("agent", "agents/*.md"), ("skill", "skills/*/SKILL.md"), ("befehl", "commands/*.md"), ("regel", "rules/*/*.md")):
        for f in sorted(w.glob(muster)):
            rel = f.relative_to(w).as_posix()
            name = f.parent.name if art == "skill" else f"{f.parent.name}/{f.stem}" if art == "regel" else f.stem
            if _RAUS.match(name):
                continue
            k, _b = _kopf(f.read_text("utf-8", "replace"))
            out.append({"art": art, "name": name, "desc": (k.get("description") or "")[:400], "pfad": rel})
    return out


# ---------------- Auswahl ----------------
SPRACHEN = {".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "react", ".ts": "typescript", ".tsx": "react",
            ".php": "php", ".kt": "kotlin", ".kts": "kotlin", ".java": "java", ".go": "golang", ".rs": "rust", ".cpp": "cpp", ".cc": "cpp", ".c": "cpp",
            ".h": "cpp", ".hpp": "cpp", ".ino": "cpp", ".cs": "csharp", ".rb": "ruby", ".swift": "swift", ".dart": "dart", ".vue": "vue", ".html": "web",
            ".css": "web", ".scss": "web", ".pl": "perl", ".fs": "fsharp", ".sql": "sql"}
_REGELN = {"javascript": "typescript"}  # ECC führt JavaScript unter TypeScript
_PRUEFER = {"python": "python-reviewer", "javascript": "typescript-reviewer", "typescript": "typescript-reviewer", "react": "react-reviewer", "php": "php-reviewer",
            "kotlin": "kotlin-reviewer", "java": "java-reviewer", "golang": "go-reviewer", "rust": "rust-reviewer", "cpp": "cpp-reviewer", "csharp": "csharp-reviewer",
            "swift": "swift-reviewer", "dart": "flutter-reviewer", "vue": "vue-reviewer", "fsharp": "fsharp-reviewer", "sql": "database-reviewer"}
_BAU = {"cpp": "cpp-build-resolver", "golang": "go-build-resolver", "kotlin": "kotlin-build-resolver", "java": "java-build-resolver", "rust": "rust-build-resolver",
        "swift": "swift-build-resolver", "dart": "dart-build-resolver", "react": "react-build-resolver", "typescript": "build-error-resolver",
        "javascript": "build-error-resolver", "django": "django-build-resolver", "pytorch": "pytorch-build-resolver"}
_PRUEFART = {"sicherheit": ["security-reviewer"], "performance": ["performance-optimizer"], "refactor": ["refactor-cleaner", "code-simplifier"],
             "tests": ["tdd-guide"], "architektur": ["architect"], "fehler": ["silent-failure-hunter"], "doku": ["comment-analyzer"]}
# Namensteile, die eine Technik verlangen: ohne sie im Projekt oder im Auftrag kommt der Eintrag nicht von allein
_TECHNIK = {"python", "django", "fastapi", "pytorch", "php", "laravel", "kotlin", "android", "compose", "java", "jpa", "springboot", "quarkus", "golang", "go", "rust",
            "cpp", "csharp", "dotnet", "fsharp", "swift", "swiftui", "ios", "dart", "flutter", "vue", "nuxt", "nuxt4", "react", "nextjs", "angular", "nestjs", "vite",
            "bun", "rails", "ruby", "perl", "postgres", "mysql", "redis", "clickhouse", "mongodb", "prisma", "docker", "kubernetes", "homelab", "network", "cisco",
            "netmiko", "healthcare", "hipaa", "defi", "evm", "nodejs", "keccak256", "trading", "prediction", "x402", "manim", "remotion", "blender", "videodb", "fal",
            "exa", "tinystruct", "uncloud", "tasteforge", "harmonyos", "arkts", "foundation", "liquid", "windows", "mle", "ml", "recsys", "rag", "mcp", "agent",
            "agentic", "autonomous", "llm", "claude", "scientific", "customs", "energy", "logistics", "carrier", "returns", "inventory", "visa", "investor",
            "marketing", "seo", "motion", "x", "bounty", "scan", "demo", "opensource", "slides", "mailtrap", "nutrient", "esign", "homelab", "ck", "gan", "santa", "council", "team", "google", "github", "ui", "native"}
_VERWANDT = {"kotlin": {"android", "compose"}, "react": {"nextjs", "vite", "ui"}, "javascript": {"nodejs", "vite", "ui"}, "typescript": {"nodejs", "nestjs", "vite", "ui"},
             "vue": {"nuxt", "nuxt4", "vite", "ui"}, "golang": {"go"}, "java": {"jpa"}, "swift": {"swiftui", "ios"}, "dart": {"flutter"}, "web": {"ui"}}
# Deutsch -> Suchwörter in ECC
_DE = (("sicher|lücke|luecke|passw|anmeld|login|rechte|token|verschlüssel|xss|csrf", "security authentication authorization vulnerability secrets"),
       ("test", "testing tests tdd coverage"), ("fehlerbehand|ausnahme|absturz|abgestürzt|exception|wiederhol|timeout|zeitüberschreit", "error handling exceptions retry"),
       ("datenbank|tabelle|sql|abfrage|index", "database query schema postgres mysql"), ("migration|umzug der daten", "migration migrations schema"),
       ("schnittstelle|endpunkt|endpoint|\\bapi\\b|\\brest\\b", "api rest endpoint design"), ("langsam|schneller|leistung|performance|ruckel|speicherverbrauch", "performance latency optimization"),
       ("oberfläche|fenster|knopf|button|layout|design|css|formular|handyansicht", "frontend ui interface components design"), ("barriere|screenreader|kontrast", "accessibility a11y wcag"),
       ("umbau|aufräum|refactor|vereinfach|doppelt", "refactor simplify duplicate cleanup"), ("docker|container", "docker container compose"),
       ("auslieferung|deploy|veröffentlich|ci\\b|pipeline|github action", "deployment ci pipeline release"), ("zwischenspeich|cache", "cache caching"),
       ("nebenläuf|gleichzeitig|parallel|thread|async|koroutine", "concurrency async parallel coroutines"), ("architektur|aufbau|struktur|modul", "architecture structure hexagonal"),
       ("animation|bewegung", "motion animation"), ("netzwerk|router|\\bvlan|firewall|\\bdns\\b|pi-?hole|\\bvpn\\b|wireguard", "homelab network vlan dns wireguard"),
       ("recherch|vergleich.*(?:markt|anbieter)|marktanalyse", "research market sources"), ("dokumentation|anleitung|readme", "documentation docs"),
       ("browser|playwright|e2e|ende.zu.ende", "e2e browser playwright"), ("regex|regulär", "regex parsing"), ("artikel|blog", "article writing"))
_STOPP = set("und oder der die das ein eine einen mit für fuer von auf aus bei soll sollen wird werden bitte mach mache noch auch nicht wenn dann the and for with use when "
             "plus per this that from into code datei dateien projekt jarvis app neue neuen neu test1 are you your not all any can has have patterns workflow including covers".split())
# Alltagsfragen (außerhalb des Programmierens): nur diese Themen, sonst bläht es jede Antwort auf
ALLTAG = ("homelab-", "network-", "docker-patterns", "deep-research", "market-research", "article-writing", "accessibility", "postgres-patterns", "mysql-patterns",
          "database-migrations", "api-design", "security-review", "architecture-decision-records", "deployment-patterns")


def worte(text: str) -> set:
    t = str(text or "").lower()
    w = {x for x in re.findall(r"[a-zäöüß][\wäöüß]+", t) if len(x) > 2 and x not in _STOPP}
    for muster, en in _DE:
        if re.search(muster, t):
            w |= set(en.split())
    return w


def techniken(endungen: dict, zusatz: str = "") -> list[str]:
    """Sprachen eines Projekts nach Häufigkeit (ab 3 % der Dateien), dazu Rahmenwerke aus den Bibliotheksnamen."""
    z: dict = {}
    for e, n in endungen.items():
        if e in SPRACHEN:
            z[SPRACHEN[e]] = z.get(SPRACHEN[e], 0) + n
    ges = sum(z.values()) or 1
    out = [k for k, n in sorted(z.items(), key=lambda x: -x[1]) if n / ges >= 0.03][:6]
    low = str(zusatz).lower()
    out += [t for t in ("django", "fastapi", "laravel", "react", "vue", "angular", "nestjs", "nextjs", "springboot", "pytorch", "flutter", "vite", "docker")
            if re.search(rf"\b{t}\b", low) and t not in out]
    return out


def suchen(idx: list, text: str, technik: list | None = None, arten: tuple = ("skill",), n: int = 5, noten: dict | None = None,
           streng: bool = True) -> list[tuple[float, dict]]:
    w = worte(text)
    if not w:
        return []
    selbst = set(re.findall(r"[a-zäöüß][\wäöüß]+", text.lower()))
    te = {t for x in technik or [] for t in ({x} | _VERWANDT.get(x, set()))}
    menge = [e for e in idx if e["art"] in arten]
    teile = [(e, set(re.split(r"[-/]", e["name"].lower())), set(re.findall(r"[a-z][a-z0-9+#]{2,}", e["desc"].lower()))) for e in menge]
    haeufig: dict = {}
    for _e, a, b in teile:
        for x in (a | b) & w:
            haeufig[x] = haeufig.get(x, 0) + 1
    out = []
    for e, a, b in teile:
        fremd = (a & _TECHNIK) - te - w
        if streng and (fremd or (not a & w and len(b & w) < 2)):  # ein einzelnes Wort in der Beschreibung ist Zufall
            continue
        gew = lambda x: math.log(1 + len(teile) / haeufig[x]) * (2 if x in selbst else 1)  # noqa: E731 - Seltenes und selbst Gesagtes zählt mehr
        s = sum(3 * gew(x) for x in a & w) + sum(gew(x) for x in (b - a) & w)
        if s <= 0:
            continue
        if a & te:
            s += 3
        g, f = (noten or {}).get(e["name"], (0, 0))
        s *= max(0.6, min(1.4, 1 + 0.08 * (g - f)))  # was hier schon geholfen hat, kommt eher wieder
        out.append((s, e))
    return sorted(out, key=lambda x: -x[0])[:n]


# ---------------- Kürzen ----------------
def saeubern(text: str) -> str:
    """Gefährliche Zeilen raus (nachladen, hochladen, Sperren umgehen). Gilt für alles, was eine KI von ECC zu sehen bekommt."""
    return "\n".join(z for z in _VERSTECKT.sub("", text).splitlines() if not _GEFAHR.search(z))


def kurz(text: str, zeichen: int, w: set | None = None) -> str:
    """Aus einer langen Anleitung die passenden Merksätze: ohne Beispiel-Code, Befehle und Füllabschnitte, in der Reihenfolge des Originals."""
    _k, t = _kopf(text)
    t = saeubern(re.sub(r"```.*?(?:```|\Z)", "", t, flags=re.S))
    w = w or set()
    titel, punkte, erst = "", [], True
    roh: list = []
    for z in t.splitlines():  # umbrochene Sätze zusammensetzen, Tabellenköpfe weg
        s = z.strip()
        if re.match(r"^\|[\s:|-]+\|?$", s):
            if roh and roh[-1].startswith("|"):
                roh.pop()
        elif s and roh and roh[-1].strip() and not re.match(r"^(?:#|[-*]\s|\d+[.)]\s|\||>)", s) and not roh[-1].lstrip().startswith(("#", "|", ">")):
            roh[-1] += " " + s
        else:
            roh.append(z)
    for z in roh:
        m = re.match(r"^#+\s*(.*)", z)
        if m:
            titel, erst = m.group(1).strip(), True
            continue
        s = z.strip()
        if _UEBERFLUESSIG.search(titel) or not s or s.startswith((">", "<", "---", "|--", "|:", "!")):
            continue
        liste = bool(re.match(r"^(?:[-*]\s|\d+[.)]\s|\|)", s))
        if not liste and (not erst or len(s) > 260 or s.endswith(":")):
            continue
        erst = False
        s = re.sub(r"\*\*|__|\[[ x]\]\s*", "", re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s))
        s = re.sub(r"\s+", " ", re.sub(r"^(?:[-*]|\d+[.)])\s*", "", s)).strip(" |")
        s = s if len(s) <= 230 else s[:230].rsplit(" ", 1)[0] + " …"
        if len(s) < 12 or re.match(r"(?:you are an?|this skill|use this|your mission|comprehensive)\b", s, re.I):
            continue
        low = (titel + " " + s).lower()
        punkt = sum(2 for x in w if x in low) + (2 if _WICHTIG.search(titel) else 0) + (1 if _WICHTIG.search(s) else 0) + (0.5 if liste else 0)
        punkte.append((punkt - len(punkte) * 0.01, len(punkte), titel, s))
    aus, frei = [], zeichen
    for p in sorted(punkte, key=lambda x: -x[0]):
        if len(p[3]) + 3 <= frei:
            aus.append(p)
            frei -= len(p[3]) + 3
        if frei < 40:
            break
    return "\n".join("- " + p[3] for p in sorted(aus, key=lambda x: x[1]))


class Wissen:
    """Geladenes Verzeichnis mit Auswahl nach Rolle. Der Aufrufer sagt, wie viele Zeichen in den Kontext passen."""

    def __init__(self, ordner: Path):
        self.ordner = Path(ordner)
        self.stand = stand(self.ordner)
        self.idx = index(self.ordner) if self.stand else []
        self.name = {(e["art"], e["name"]): e for e in self.idx}

    def text(self, e: dict) -> str:
        f = (self.ordner / "texte" / e["pfad"]).resolve()
        if (self.ordner / "texte").resolve() not in f.parents:
            raise RuntimeError("Pfad liegt außerhalb")
        return f.read_text("utf-8", "replace")

    def holen(self, name: str, arten: tuple = ("skill", "agent", "befehl", "regel")) -> dict | None:
        n = str(name or "").strip().lower().removeprefix("ecc:").strip("/ ")
        return next((self.name[(a, n)] for a in arten if (a, n) in self.name), None)

    def _teil(self, e: dict | None, zeichen: int, w: set, namen: list) -> str:
        k = kurz(self.text(e), zeichen, w) if e and zeichen >= 150 else ""
        if not k:
            return ""
        namen.append(e["name"])
        return f"[{e['name']}]\n{k}\n"

    def entwickler(self, ziel: str, technik: list, zeichen: int, noten: dict | None = None) -> tuple[str, list]:
        """Regeln der Hauptsprache + höchstens zwei passende Skills + Namen weiterer Skills zum Nachladen."""
        w, namen, out = worte(ziel), [], ""
        gen = [t for t in technik if ("regel", f"{_REGELN.get(t, t)}/coding-style") in self.name]
        genannt = [t for t in gen if t in w] or [t for t in ("react", "vue", "web") if t in gen and "frontend" in w]
        spr = (genannt or gen)[:1]
        treffer = [x for x in suchen(self.idx, ziel, technik, n=20, noten=noten) if not x[1]["name"].startswith(("homelab-", "network-")) and x[0] >= 6][:6]
        gut = [e for s, e in treffer if s >= 8 and s >= 0.55 * treffer[0][0]][:2]
        if spr:
            r = _REGELN.get(spr[0], spr[0])
            teile = ["security"] if w & {"security"} else []
            teile = (teile + ["coding-style", "testing"])[:2]
            for x in teile:
                out += self._teil(self.name.get(("regel", f"{r}/{x}")), int(zeichen * (0.15 if gut else 0.35)), w, namen)
        for e in gut:
            out += self._teil(e, int(zeichen * 0.62 / len(gut)), w, namen)
        rest = [e["name"] for _s, e in treffer if e["name"] not in namen][:3]
        if rest:
            out += "Mehr dazu mit skill laden: " + ", ".join("ecc:" + x for x in rest) + "\n"
        return out[:int(zeichen * 1.15)], namen

    def pruefer(self, dateien: list, zeichen: int, sicherheit: bool = False) -> tuple[str, list]:
        """Prüfliste je Sprache der geänderten Dateien."""
        z: dict = {}
        for f in dateien:
            t = SPRACHEN.get(Path(str(f)).suffix.lower())
            if t in _PRUEFER:
                z[_PRUEFER[t]] = z.get(_PRUEFER[t], 0) + 1
        namen = sorted(z, key=lambda k: -z[k])[:2]
        namen = (["security-reviewer"] if sicherheit else []) + (namen or ["code-reviewer"])
        gen: list = []
        out = "".join(self._teil(self.name.get(("agent", x)), zeichen // len(namen), {"security", "critical", "error"}, gen) for x in namen)
        return out, gen

    def art(self, art: str, dateien: list, zeichen: int) -> tuple[str, list]:
        if art == "review":
            return self.pruefer(dateien, zeichen)
        namen, gen = _PRUEFART.get(art) or [], []
        return "".join(self._teil(self.name.get(("agent", x)), zeichen // len(namen), set(), gen) for x in namen), gen

    def bau(self, technik: list, fehler: str, zeichen: int) -> tuple[str, list]:
        """Hilfe, wenn Bau oder Tests scheitern."""
        gen: list = []
        x = next((_BAU[t] for t in technik if t in _BAU), "")
        return self._teil(self.name.get(("agent", x)), zeichen, worte(fehler[-1500:]), gen), gen

    def alltag(self, text: str, zeichen: int) -> tuple[str, list]:
        gen: list = []
        tr = [(s, e) for s, e in suchen(self.idx, text, ["homelab", "network", "docker", "postgres", "mysql"], n=8) if e["name"].startswith(ALLTAG)]
        return (self._teil(tr[0][1], zeichen, worte(text), gen), gen) if tr and tr[0][0] >= 11 else ("", gen)


# ---------------- AgentShield ----------------
# „Es fehlt noch …“-Hinweise sind keine Gefahr und kämen bei jedem Projekt
_SCHILD_EGAL = re.compile(r"^(?:prompt-defense-missing|permissions-missing-deny|permissions-no-|hooks-no-)")


def schild_lesen(roh: str) -> list[dict]:
    d = json.loads(roh)
    return [{"schwere": f["severity"], "titel": str(f.get("title") or "")[:160], "datei": str(f.get("file") or "")[:200], "id": str(f.get("id") or "")[:200]}
            for f in d.get("findings") or [] if f.get("severity") in ("critical", "high") and not _SCHILD_EGAL.match(str(f.get("id") or ""))][:30]


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "installieren":
        sys.exit("Aufruf: jarvis_ecc.py installieren <ordner>")
    s = stand(Path(sys.argv[2]))
    if s and _nr(s["version"]) >= _nr(VERSION):  # selbst eine neuere Fassung geholt: nicht zurückdrehen
        print(f"ECC ist aktuell ({s['version']}).")
    else:
        d = installieren(Path(sys.argv[2]))
        print(f"ECC {d['version']} geladen: {d['dateien']} Texte" + (f", {d['aussortiert']} mit versteckten Zeichen aussortiert" if d["aussortiert"] else "") + ".")
