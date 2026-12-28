import json
import random
from datetime import datetime, timedelta
from fastapi import APIRouter

META = {
    "name": "RPG Abenteuer",
    "beschreibung": "Ein kleines browserbasiertes RPG-Spiel mit Erinnerung an die Fertigstellungsfrist.",
    "befehle": ["rpg", "spiel", "abenteuer", "game"]
}

router = APIRouter()

# ── Erinnerung ──────────────────────────────────────────────────────────────
_jarvis_ref = None
_reminded = False

async def handle(text: str, jarvis):
    global _jarvis_ref
    _jarvis_ref = jarvis
    t = text.lower()
    if not any(w in t for w in ["rpg", "spiel", "abenteuer", "game"]):
        return None
    return (
        f"Das RPG-Abenteuer ist bereit, {jarvis.user_title}. "
        f"Öffnen Sie es im HUD unter 'RPG Abenteuer'. "
        f"Ich erinnere Sie morgen um 13:00 Uhr, falls es noch nicht fertig sein sollte."
    )

async def tick(jarvis):
    global _jarvis_ref, _reminded
    _jarvis_ref = jarvis
    if _reminded:
        return
    now = jarvis.now()
    # Morgen 13:00 Uhr
    target = (now + timedelta(days=1)).replace(hour=13, minute=0, second=0, microsecond=0)
    # Prüfe ob wir in der Minute von 13:00 sind und es morgen ist
    if now.hour == 13 and now.minute == 0 and now.date() == target.date():
        jarvis.announce(
            f"Erinnerung, {jarvis.user_title}: Das RPG-Spiel sollte jetzt fertig sein – "
            f"bitte überprüfen Sie den Stand im HUD.",
            push_too=True
        )
        _reminded = True

# ── Spieldaten-Endpunkte ─────────────────────────────────────────────────────

GAME_KEY = "rpg_save"

def _default_state():
    return {
        "player": {
            "name": "Held",
            "hp": 100, "max_hp": 100,
            "mp": 40,  "max_mp": 40,
            "atk": 15, "def_": 5,
            "level": 1, "xp": 0, "xp_next": 100,
            "gold": 50,
            "inventory": ["Heiltrank", "Heiltrank"],
            "weapon": "Rostiges Schwert",
            "armor": "Lederrüstung"
        },
        "floor": 1,
        "log": ["Willkommen im Dungeon! Viel Erfolg, tapferer Held."]
    }

def _get_state():
    if _jarvis_ref is None:
        return _default_state()
    raw = _jarvis_ref.get(GAME_KEY, None)
    if raw is None:
        return _default_state()
    return raw

def _save_state(state):
    if _jarvis_ref is not None:
        _jarvis_ref.set(GAME_KEY, state)

def _enemy_for_floor(floor):
    enemies = [
        {"name": "Goblin",       "hp": 30,  "atk": 8,  "def_": 2,  "xp": 20, "gold": 10},
        {"name": "Skelett",      "hp": 45,  "atk": 12, "def_": 4,  "xp": 35, "gold": 15},
        {"name": "Ork",          "hp": 70,  "atk": 18, "def_": 7,  "xp": 55, "gold": 25},
        {"name": "Dunkelelf",    "hp": 60,  "atk": 22, "def_": 6,  "xp": 65, "gold": 30},
        {"name": "Steintroll",   "hp": 100, "atk": 25, "def_": 10, "xp": 90, "gold": 50},
        {"name": "Drachenwelpe", "hp": 130, "atk": 30, "def_": 12, "xp": 120,"gold": 70},
        {"name": "Lich",         "hp": 160, "atk": 35, "def_": 15, "xp": 160,"gold": 100},
        {"name": "Dämonenfürst", "hp": 200, "atk": 42, "def_": 18, "xp": 220,"gold": 150},
    ]
    idx = min(floor - 1, len(enemies) - 1)
    e = dict(enemies[idx])
    # Skalierung
    scale = 1 + (floor - 1) * 0.15
    e["hp"]   = int(e["hp"]   * scale)
    e["atk"]  = int(e["atk"]  * scale)
    e["def_"] = int(e["def_"] * scale)
    e["xp"]   = int(e["xp"]   * scale)
    e["gold"] = int(e["gold"] * scale)
    return e

def _level_up(player, log):
    while player["xp"] >= player["xp_next"]:
        player["xp"] -= player["xp_next"]
        player["level"] += 1
        player["xp_next"] = int(player["xp_next"] * 1.4)
        player["max_hp"] += 20
        player["hp"] = player["max_hp"]
        player["max_mp"] += 8
        player["mp"] = player["max_mp"]
        player["atk"] += 4
        player["def_"] += 2
        log.append(f"⬆️ Level Up! Du bist jetzt Level {player['level']}!")

@router.get("/state")
async def get_state():
    return _get_state()

@router.post("/reset")
async def reset_game():
    state = _default_state()
    _save_state(state)
    return state

@router.post("/action")
async def do_action(body: dict):
    state = _get_state()
    player = state["player"]
    log = state.get("log", [])
    action = body.get("action", "")
    result = {"state": state, "combat": None}

    if action == "explore":
        enemy = _enemy_for_floor(state["floor"])
        # Kampf simulieren
        p_hp = player["hp"]
        e_hp = enemy["hp"]
        rounds = []
        while p_hp > 0 and e_hp > 0:
            # Spieler greift an
            dmg_p = max(1, player["atk"] - enemy["def_"] + random.randint(-3, 3))
            e_hp -= dmg_p
            rounds.append(f"Du triffst {enemy['name']} für {dmg_p} Schaden.")
            if e_hp <= 0:
                break
            # Gegner greift an
            dmg_e = max(1, enemy["atk"] - player["def_"] + random.randint(-3, 3))
            p_hp -= dmg_e
            rounds.append(f"{enemy['name']} trifft dich für {dmg_e} Schaden.")

        player["hp"] = max(0, p_hp)
        won = e_hp <= 0

        if won:
            player["xp"] += enemy["xp"]
            player["gold"] += enemy["gold"]
            # Zufälliger Drop
            drops = ["Heiltrank", "Mana-Trank", "Stärketrank", None, None, None]
            drop = random.choice(drops)
            if drop:
                player["inventory"].append(drop)
                rounds.append(f"Du findest: {drop}!")
            rounds.append(f"✅ Sieg! +{enemy['xp']} XP, +{enemy['gold']} Gold.")
            _level_up(player, rounds)
            state["floor"] += 1
            if state["floor"] > 20:
                rounds.append("🏆 Du hast alle 20 Etagen bezwungen! Das Dungeon ist besiegt!")
                state["floor"] = 20
        else:
            rounds.append(f"💀 Du wurdest besiegt! Spiel vorbei.")
            state["floor"] = 1
            player["hp"] = player["max_hp"]
            player["mp"] = player["max_mp"]
            rounds.append("Du erwachst am Eingang des Dungeons...")

        log.extend(rounds)
        result["combat"] = {"won": won, "enemy": enemy["name"], "rounds": rounds}

    elif action == "use_item":
        item = body.get("item", "")
        if item in player["inventory"]:
            player["inventory"].remove(item)
            if item == "Heiltrank":
                heal = 40
                player["hp"] = min(player["max_hp"], player["hp"] + heal)
                log.append(f"🧪 Heiltrank benutzt: +{heal} HP.")
            elif item == "Mana-Trank":
                restore = 20
                player["mp"] = min(player["max_mp"], player["mp"] + restore)
                log.append(f"🔵 Mana-Trank benutzt: +{restore} MP.")
            elif item == "Stärketrank":
                player["atk"] += 3
                log.append("💪 Stärketrank benutzt: +3 ATK dauerhaft!")
        else:
            log.append("Dieses Item ist nicht im Inventar.")

    elif action == "rest":
        cost = 20
        if player["gold"] >= cost:
            player["gold"] -= cost
            player["hp"] = player["max_hp"]
            player["mp"] = player["max_mp"]
            log.append(f"😴 Du rastest und erholst dich vollständig. (-{cost} Gold)")
        else:
            log.append("Nicht genug Gold zum Rasten (20 Gold benötigt).")

    elif action == "rename":
        new_name = body.get("name", "").strip()[:20]
        if new_name:
            player["name"] = new_name
            log.append(f"Dein Name ist nun: {new_name}")

    # Log auf 30 Einträge begrenzen
    state["log"] = log[-30:]
    _save_state(state)
    result["state"] = state
    return result

# ── HUD-Seite ────────────────────────────────────────────────────────────────

def page() -> str:
    return """<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RPG Abenteuer</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #0d0d0d; color: #e0e0e0; font-family: system-ui, sans-serif;
    min-height: 100vh; padding: 16px;
  }
  h1 { color: #3ad6ff; text-align: center; font-size: 1.6rem; margin-bottom: 4px; }
  .subtitle { text-align: center; color: #888; font-size: 0.85rem; margin-bottom: 16px; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; max-width: 900px; margin: 0 auto; }
  @media(max-width:600px){ .grid { grid-template-columns: 1fr; } }
  .card {
    background: #1a1a2e; border: 1px solid #2a2a4a; border-radius: 10px; padding: 14px;
  }
  .card h2 { color: #3ad6ff; font-size: 1rem; margin-bottom: 10px; border-bottom: 1px solid #2a2a4a; padding-bottom: 6px; }
  .stat-row { display: flex; justify-content: space-between; margin: 4px 0; font-size: 0.88rem; }
  .stat-label { color: #aaa; }
  .stat-val { color: #fff; font-weight: bold; }
  .bar-wrap { background: #111; border-radius: 4px; height: 10px; margin: 3px 0 6px; overflow: hidden; }
  .bar-hp  { background: #e74c3c; height: 100%; transition: width .4s; }
  .bar-mp  { background: #3498db; height: 100%; transition: width .4s; }
  .bar-xp  { background: #f1c40f; height: 100%; transition: width .4s; }
  .btn {
    display: inline-block; padding: 9px 16px; border-radius: 7px; border: none;
    cursor: pointer; font-size: 0.9rem; font-weight: bold; margin: 4px 4px 4px 0;
    transition: opacity .2s, transform .1s;
  }
  .btn:hover { opacity: 0.85; transform: scale(1.03); }
  .btn:active { transform: scale(0.97); }
  .btn-primary { background: #3ad6ff; color: #000; }
  .btn-danger  { background: #e74c3c; color: #fff; }
  .btn-warn    { background: #f39c12; color: #000; }
  .btn-green   { background: #27ae60; color: #fff; }
  .btn-gray    { background: #444; color: #fff; }
  .btn:disabled { opacity: 0.4; cursor: not-allowed; transform: none; }
  .log-box {
    background: #111; border: 1px solid #2a2a4a; border-radius: 7px;
    height: 180px; overflow-y: auto; padding: 8px; font-size: 0.82rem; line-height: 1.5;
  }
  .log-box p { margin: 1px 0; }
  .log-box p:last-child { color: #3ad6ff; }
  .inv-item {
    display: inline-flex; align-items: center; gap: 6px;
    background: #222; border: 1px solid #333; border-radius: 5px;
    padding: 4px 8px; margin: 3px; font-size: 0.82rem; cursor: pointer;
    transition: background .2s;
  }
  .inv-item:hover { background: #2a3a4a; }
  .floor-badge {
    display: inline-block; background: #3ad6ff; color: #000;
    border-radius: 20px; padding: 2px 12px; font-weight: bold; font-size: 0.9rem;
  }
  .dead-overlay {
    display: none; position: fixed; inset: 0; background: rgba(0,0,0,.85);
    align-items: center; justify-content: center; z-index: 100; flex-direction: column; gap: 16px;
  }
  .dead-overlay.show { display: flex; }
  .dead-overlay h2 { color: #e74c3c; font-size: 2rem; }
  .win-overlay {
    display: none; position: fixed; inset: 0; background: rgba(0,0,0,.85);
    align-items: center; justify-content: center; z-index: 100; flex-direction: column; gap: 16px;
  }
  .win-overlay.show { display: flex; }
  .win-overlay h2 { color: #f1c40f; font-size: 2rem; text-align: center; }
  input[type=text] {
    background: #111; border: 1px solid #3ad6ff; color: #fff; border-radius: 5px;
    padding: 6px 10px; font-size: 0.9rem; width: 140px;
  }
  .combat-flash { animation: flash .4s; }
  @keyframes flash { 0%{background:#1a1a2e} 50%{background:#2a1a1a} 100%{background:#1a1a2e} }
</style>
</head>
<body>
<h1>⚔️ Dungeon Abenteuer</h1>
<p class="subtitle">Erkunde den Dungeon, besiege Monster, werde zur Legende</p>

<div class="grid">
  <!-- Charakter -->
  <div class="card" id="char-card">
    <h2>🧙 Charakter</h2>
    <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">
      <span id="p-name" style="font-size:1.1rem;font-weight:bold;color:#3ad6ff">Held</span>
      <span id="p-level" style="background:#2a2a4a;border-radius:4px;padding:1px 7px;font-size:0.8rem;">Lv.1</span>
      <span class="floor-badge" id="floor-badge">Etage 1</span>
    </div>
    <div class="stat-row"><span class="stat-label">❤️ HP</span><span class="stat-val"><span id="p-hp">100</span>/<span id="p-maxhp">100</span></span></div>
    <div class="bar-wrap"><div class="bar-hp" id="bar-hp" style="width:100%"></div></div>
    <div class="stat-row"><span class="stat-label">🔵 MP</span><span class="stat-val"><span id="p-mp">40</span>/<span id="p-maxmp">40</span></span></div>
    <div class="bar-wrap"><div class="bar-mp" id="bar-mp" style="width:100%"></div></div>
    <div class="stat-row"><span class="stat-label">⭐ XP</span><span class="stat-val"><span id="p-xp">0</span>/<span id="p-xpnext">100</span></span></div>
    <div class="bar-wrap"><div class="bar-xp" id="bar-xp" style="width:0%"></div></div>
    <div class="stat-row"><span class="stat-label">⚔️ ATK</span><span class="stat-val" id="p-atk">15</span></div>
    <div class="stat-row"><span class="stat-label">🛡️ DEF</span><span class="stat-val" id="p-def">5</span></div>
    <div class="stat-row"><span class="stat-label">💰 Gold</span><span class="stat-val" id="p-gold">50</span></div>
    <div class="stat-row"><span class="stat-label">🗡️ Waffe</span><span class="stat-val" id="p-weapon">-</span></div>
    <div class="stat-row"><span class="stat-label">🥋 Rüstung</span><span class="stat-val" id="p-armor">-</span></div>
    <div style="margin-top:10px;display:flex;align-items:center;gap:6px;">
      <input type="text" id="rename-input" placeholder="Neuer Name" maxlength="20">
      <button class="btn btn-gray" onclick="rename()">✏️</button>
    </div>
  </div>

  <!-- Aktionen -->
  <div class="card">
    <h2>🎮 Aktionen</h2>
    <p style="font-size:0.82rem;color:#aaa;margin-bottom:10px;">
      Erkunde den Dungeon, kämpfe gegen Monster und steige auf.<br>
      Etage 20 ist das Endziel!
    </p>
    <button class="btn btn-primary" id="btn-explore" onclick="explore()">⚔️ Erkunden & Kämpfen</button>
    <button class="btn btn-green"   id="btn-rest"    onclick="rest()">😴 Rasten (20 Gold)</button>
    <button class="btn btn-danger"  onclick="confirmReset()">🔄 Neu starten</button>
    <hr style="border-color:#2a2a4a;margin:12px 0;">
    <h2 style="margin-bottom:8px;">🎒 Inventar</h2>
    <div id="inventory">–</div>
  </div>

  <!-- Kampflog -->
  <div class="card" style="grid-column: span 2;">
    <h2>📜 Kampflog</h2>
    <div class="log-box" id="log-box"></div>
  </div>
</div>

<!-- Overlays -->
<div class="dead-overlay" id="dead-overlay">
  <h2>💀 Du bist gefallen!</h2>
  <p style="color:#aaa">Du erwachst am Eingang des Dungeons...</p>
  <button class="btn btn-primary" onclick="dismissDead()">Weitermachen</button>
  <button class="btn btn-danger"  onclick="confirmReset()">Neu starten</button>
</div>
<div class="win-overlay" id="win-overlay">
  <h2>🏆 Dungeon bezwungen!</h2>
  <p style="color:#f1c40f;text-align:center;">Du hast alle 20 Etagen gemeistert!<br>Du bist eine Legende!</p>
  <button class="btn btn-primary" onclick="confirmReset()">Neues Spiel</button>
</div>

<script>
let state = null;
let busy = false;

async function loadState() {
  const r = await fetch('state');
  state = await r.json();
  render();
}

function render() {
  if (!state) return;
  const p = state.player;
  document.getElementById('p-name').textContent   = p.name;
  document.getElementById('p-level').textContent  = 'Lv.' + p.level;
  document.getElementById('floor-badge').textContent = 'Etage ' + state.floor;
  document.getElementById('p-hp').textContent     = p.hp;
  document.getElementById('p-maxhp').textContent  = p.max_hp;
  document.getElementById('p-mp').textContent     = p.mp;
  document.getElementById('p-maxmp').textContent  = p.max_mp;
  document.getElementById('p-xp').textContent     = p.xp;
  document.getElementById('p-xpnext').textContent = p.xp_next;
  document.getElementById('p-atk').textContent    = p.atk;
  document.getElementById('p-def').textContent    = p.def_;
  document.getElementById('p-gold').textContent   = p.gold;
  document.getElementById('p-weapon').textContent = p.weapon;
  document.getElementById('p-armor').textContent  = p.armor;

  document.getElementById('bar-hp').style.width  = Math.max(0, (p.hp / p.max_hp * 100)) + '%';
  document.getElementById('bar-mp').style.width  = Math.max(0, (p.mp / p.max_mp * 100)) + '%';
  document.getElementById('bar-xp').style.width  = Math.max(0, (p.xp / p.xp_next * 100)) + '%';

  // Inventar
  const inv = document.getElementById('inventory');
  if (p.inventory.length === 0) {
    inv.innerHTML = '<span style="color:#666;font-size:0.82rem;">Leer</span>';
  } else {
    const counts = {};
    p.inventory.forEach(i => counts[i] = (counts[i]||0)+1);
    inv.innerHTML = Object.entries(counts).map(([item, cnt]) =>
      `<span class="inv-item" onclick="useItem('${item}')" title="Klicken zum Benutzen">
        ${itemEmoji(item)} ${item} ${cnt>1?'x'+cnt:''}
      </span>`
    ).join('');
  }

  // Log
  const lb = document.getElementById('log-box');
  lb.innerHTML = (state.log||[]).map(l => `<p>${escHtml(l)}</p>`).join('');
  lb.scrollTop = lb.scrollHeight;
}

function itemEmoji(item) {
  if (item.includes('Heil')) return '🧪';
  if (item.includes('Mana')) return '🔵';
  if (item.includes('Stärke')) return '💪';
  return '📦';
}

function escHtml(s) {
  return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

async function explore() {
  if (busy) return;
  busy = true;
  document.getElementById('btn-explore').disabled = true;
  document.getElementById('btn-rest').disabled = true;
  try {
    const r = await fetch('action', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({action:'explore'})
    });
    const data = await r.json();
    state = data.state;
    render();
    if (data.combat) {
      const card = document.getElementById('char-card');
      card.classList.add('combat-flash');
      setTimeout(() => card.classList.remove('combat-flash'), 400);
      if (!data.combat.won) {
        document.getElementById('dead-overlay').classList.add('show');
      }
      if (state.floor === 20 && data.combat.won) {
        const lastLog = state.log[state.log.length-1]||'';
        if (lastLog.includes('bezwungen')) {
          document.getElementById('win-overlay').classList.add('show');
        }
      }
    }
  } catch(e) { console.error(e); }
  busy = false;
  document.getElementById('btn-explore').disabled = false;
  document.getElementById('btn-rest').disabled = false;
}

async function rest() {
  if (busy) return;
  busy = true;
  try {
    const r = await fetch('action', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({action:'rest'})
    });
    const data = await r.json();
    state = data.state;
    render();
  } catch(e) { console.error(e); }
  busy = false;
}

async function useItem(item) {
  if (busy) return;
  busy = true;
  try {
    const r = await fetch('action', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({action:'use_item', item})
    });
    const data = await r.json();
    state = data.state;
    render();
  } catch(e) { console.error(e); }
  busy = false;
}

async function rename() {
  const name = document.getElementById('rename-input').value.trim();
  if (!name) return;
  if (busy) return;
  busy = true;
  try {
    const r = await fetch('action', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({action:'rename', name})
    });
    const data = await r.json();
    state = data.state;
    render();
    document.getElementById('rename-input').value = '';
  } catch(e) { console.error(e); }
  busy = false;
}

function confirmReset() {
  if (!confirm('Wirklich neu starten? Alle Fortschritte gehen verloren!')) return;
  resetGame();
}

async function resetGame() {
  document.getElementById('dead-overlay').classList.remove('show');
  document.getElementById('win-overlay').classList.remove('show');
  const r = await fetch('reset', {method:'POST'});
  state = await r.json();
  render();
}

function dismissDead() {
  document.getElementById('dead-overlay').classList.remove('show');
}

loadState();
</script>
</body>
</html>"""
