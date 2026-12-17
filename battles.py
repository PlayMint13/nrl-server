"""Motor de batalha server-side — fiel ao original, fórmula MEDIDA (não forjado).

Fonte da fórmula: data/combat_rules.json (multiplicadores por skill medidos de 8 replays
reais 5*/nv110 + constantes IL2CPP ArmorConfig/CriticalConfig). Stats dos times vêm do
request (o cliente computa e envia); se faltarem, computo por stats.py (stat_rules real).

Fórmula de dano (por golpe):
  dano = ATAQUE * M_skill * F_armadura(armadura_alvo - quebra_atacante) * F_defesa(defesa_alvo)
         * (pvp se aplicavel) ; crítico multiplica por 1.7
  F_armadura: ef>0 -> 1 - min(0.90, ef/(ef+5820))         [REAL: ArmorConfig]
              ef<0 -> 1 + |ef|/5820                         [HIPOTESE marcada]
  F_defesa:   1 - min(0.60, def/(def+5820))                [cap REAL; K=5820 HIPOTESE]
  cura = ATAQUE * M_cura * (1 + Curado/100)                [M_cura medido]

APROXIMACOES marcadas (regras do FAQ, exatidao server-side desconhecida):
  - Ordem de turno: maior velocidade primeiro; empate por slot, player antes de enemy.
  - Alvo único: inimigo vivo de menor slot (frente primeiro). AoE: todos os vivos.
  - Especial: a cada `specialEvery` (3) rodadas. 30 rodadas -> vence maior % de vida total.
  - Multiplicadores vêm de PvP 5*/110; p/ PvE podem diferir levemente. Skills nao tabeladas
    usam a mediana global (defaultBasic/defaultSpecial), marcadas via `calibrado`.
"""
import json, uuid, time, math, random
from pathlib import Path
from fastapi import APIRouter, Request

try:
    import stats as statlib
except Exception:
    statlib = None

BASE = Path(__file__).parent
router = APIRouter(prefix="/api/battles")

_RULES = json.load(open(BASE / "data" / "combat_rules.json", encoding="utf-8"))
_C = _RULES["constants"]
try:
    _CAT = {c["id"]: c for c in json.load(open(BASE / "data" / "characters_catalog.json", encoding="utf-8"))}
except Exception:
    _CAT = {}

try:
    _JOURNEYS = json.load(open(BASE / "data" / "journeys_config.json", encoding="utf-8"))
except Exception:
    _JOURNEYS = []

try:
    _BOSSES = json.load(open(BASE / "data" / "boss_enemies.json", encoding="utf-8"))
except Exception:
    _BOSSES = {}

# Config OFICIAL de jornadas (captura real do servidor: 341 jornadas com inimigos +
# rewards exatos). Chave unica = `name` (BossData_X[j-s]); o corpo da batalha manda
# `journeyName` = esse name. missionNumber = o "[j-s]" dentro do name.
import re as _re
try:
    _off = json.load(open(BASE / "data" / "journeys_official.json", encoding="utf-8"))
    _JO_LIST = _off.get("journeys", _off) if isinstance(_off, dict) else _off
except Exception:
    _JO_LIST = []
_JO_BY_NAME = {j.get("name"): j for j in _JO_LIST if j.get("name")}
_JO_BY_MISSION = {}
for _j in _JO_LIST:
    _m = _re.search(r"\[([^\]]+)\]", _j.get("name", "") or "")
    if _m and _m.group(1) not in _JO_BY_MISSION:
        _JO_BY_MISSION[_m.group(1)] = _j
# tutorial: targetId "Mission0" == missao "1-1" (BossData_Anbu[1-1])
_TUTORIAL_JOURNEY_NAME = "BossData_Anbu[1-1]"


def _find_journey(body):
    """Acha a jornada no config oficial pelo journeyName (chave unica) ou pelo targetId
    (tutorial 'Mission0' -> Anbu[1-1]; senao pelo missionNumber '[j-s]')."""
    name = body.get("journeyName")
    if name and name in _JO_BY_NAME:
        return _JO_BY_NAME[name]
    tgt = str(body.get("targetId") or "")
    if tgt == "Mission0":
        return _JO_BY_NAME.get(_TUTORIAL_JOURNEY_NAME)
    return _JO_BY_MISSION.get(tgt)


def _roll_reward_list(rewards, rng):
    """Rola a lista `rewards` do config oficial (chance + amount ponderado) e separa em
    (itens, personagens, pets). amountWeights/amountMin/amountMax definem a quantidade."""
    items, chars, pets = [], [], []
    for r in rewards or []:
        if rng.random() > float(r.get("chance", 1)):
            continue
        amin, amax = r.get("amountMin"), r.get("amountMax")
        weights = r.get("amountWeights")
        if amin is not None and amax is not None:
            choices = list(range(int(amin), int(amax) + 1))
            amount = rng.choices(choices, weights=weights)[0] if weights else rng.choice(choices)
        else:
            amount = int(r.get("amount", 1))
        if r.get("charactersId"):
            chars.append({"charactersId": str(r["charactersId"]), "amount": int(amount)})
        elif r.get("petId"):
            pets.append({"petId": str(r["petId"]), "amount": int(amount)})
        elif r.get("itemId"):
            items.append({"itemId": str(r["itemId"]), "amount": int(amount)})
    return items, chars, pets

# Mapa bossId do tutorial -> chave em boss_enemies. MEDIDO na CampaignConfig
# (Journey_00 "mission1", boss "Mission0", missionNumber "1-1") e confirmado pela
# chave [1-1] do boss_enemies: BossData_Anbu[1-1] = 3x Ninja Anbu (6003), 1 wave.
# A journeys_config tinha dado de stage diferente (Ino/Tenten/Lee) e estava errada
# para o BOSS do tutorial; o cliente espera o time do boss.
_TUTORIAL_BOSS_KEY = "BossData_Anbu[1-1]"


def _enemies_from_boss(boss_key, wave_index=0, level=1):
    bd = _BOSSES.get(boss_key) or {}
    waves = bd.get("waves") or []
    if not waves:
        return []
    wave = waves[min(wave_index, len(waves) - 1)]
    return [{"catalogId": str(e.get("characterId")), "star": e.get("star"),
             "level": level, "slot": e.get("slot")} for e in wave]


def _enemies_from_journey(journey, wave_index=0):
    """Inimigos da jornada oficial (stages[wave].enemies)."""
    stages = (journey or {}).get("stages") or []
    if not stages:
        return []
    st = stages[min(wave_index, len(stages) - 1)]
    lvl = st.get("level") or 1
    out = []
    for i, e in enumerate(st.get("enemies", [])):
        out.append({"catalogId": str(e.get("characterId")), "star": e.get("star"),
                    "level": lvl, "slot": e.get("slot", i)})
    return out


def _resolve_enemies(target_id, difficulty=None, body=None):
    """Resolve o time inimigo quando o cliente manda enemyTeam vazio. Prioridade:
    1) config OFICIAL de jornadas (por journeyName/targetId) -> inimigos exatos;
    2) fallback: boss_enemies (tutorial Mission0) ou journeys_config legado."""
    j = _find_journey(body or {"targetId": target_id})
    if j:
        en = _enemies_from_journey(j, int((body or {}).get("currentWaveIndex") or 0))
        if en:
            return en
    tgt = str(target_id or "")
    if tgt == "Mission0":
        return _enemies_from_boss(_TUTORIAL_BOSS_KEY, 0, 1)
    for jj in _JOURNEYS:
        for st in jj.get("stages", []):
            if str(st.get("id")) == tgt:
                lvl = st.get("level") or 1
                return [{"catalogId": str(e.get("characterId")), "star": e.get("star"),
                         "level": lvl, "slot": e.get("slot")} for e in st.get("enemies", [])]
    return []


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())


# ---------- fórmula ----------
def _skill_mult(skill_id, is_special):
    s = _RULES["skillMultiplier"].get(skill_id)
    if s:
        return float(s["mult"])
    return float(_C["defaultSpecial"] if is_special else _C["defaultBasic"])


def _heal_mult(skill_id):
    h = _RULES["healMultiplier"].get(skill_id)
    return float(h["mult"]) if h else 0.5


def _f_armor(armor, brk):
    ef = float(armor) - float(brk)
    s = float(_C["armorScale"])
    if ef > 0:
        return 1.0 - min(float(_C["armorMaxReduction"]), ef / (ef + s))
    if ef < 0:
        return 1.0 + abs(ef) / float(_C["armorBreakScale"])
    return 1.0


def _f_defense(defense):
    d = float(defense)
    K = float(_C["defenseK"])
    return 1.0 - min(float(_C["defenseCap"]), d / (d + K))


def _card_skills(catalog_id):
    c = _CAT.get(str(catalog_id), {})
    sk = c.get("skills") or {}
    basic = sk.get("basic1") or sk.get("basic") or sk.get("basic2") or "DashDirectStrike_"
    special = sk.get("special") or ""
    return basic, special


def _is_heal_skill(skill_id):
    return skill_id in _RULES["healMultiplier"]


# ---------- modelo de carta ----------
def _mk_card(raw, side, idx):
    cid = str(raw.get("catalogId") or "")
    star = raw.get("star")
    level = raw.get("level") or 1
    attack = float(raw.get("attack") or 0)
    maxhp = float(raw.get("maxHp") or raw.get("hp") or 0)
    # se o request nao trouxe stats, computa pela regra real
    if (attack <= 0 or maxhp <= 0) and statlib is not None and cid:
        comp, _ex = statlib.compute_final(cid, star, level)
        if attack <= 0:
            attack = float(comp.get("attack") or 0)
        if maxhp <= 0:
            maxhp = float(comp.get("hp") or 1)
        defense = float(raw.get("defense") if raw.get("defense") is not None else comp.get("defense", 0))
        armor = float(raw.get("armor") if raw.get("armor") is not None else comp.get("armor", 0))
        brk = float(raw.get("armorBreak") if raw.get("armorBreak") is not None else comp.get("armorBreak", 0))
    else:
        defense = float(raw.get("defense") or 0)
        armor = float(raw.get("armor") or 0)
        brk = float(raw.get("armorBreak") or 0)
    maxhp = maxhp or 1.0
    hp = float(raw.get("hp") if raw.get("hp") is not None else maxhp)
    basic, special = _card_skills(cid)
    return {
        "id": raw.get("battleCardId") or f"{side[0].lower()}{idx+1}",
        "uid": raw.get("characterUid") or raw.get("battleCardId") or f"{side[0].lower()}{idx+1}",
        "side": side, "slot": int(raw.get("slot", idx)), "catalogId": cid,
        "hp": hp, "maxHp": maxhp, "attack": attack, "defense": defense, "armor": armor, "armorBreak": brk,
        "speed": float(raw.get("speed") or 10), "chakra": float(raw.get("chakra") or 0),
        "critChance": float(raw.get("criticalChance") if raw.get("criticalChance") is not None else 0.05),
        "critMult": float(raw.get("criticalMultiplier") or _C["critMultiplier"]),
        "tenacity": float(raw.get("tenacity") or 0), "evasion": float(raw.get("evasion") or 0),
        "precision": float(raw.get("precision") if raw.get("precision") is not None else 1.0),
        "cured": float(raw.get("cured") or raw.get("durability") or 0),
        "star": star if star is not None else 2.0, "level": level,
        "alive": hp > 0, "basic": basic, "special": special, "effects": []}


def _snap_card(c):
    return {
        "battleCardId": c["id"], "characterUid": c["uid"], "catalogId": c["catalogId"], "skinId": None,
        "slot": c["slot"], "hp": round(c["hp"], 1), "maxHp": round(c["maxHp"], 1), "chakra": c["chakra"],
        "speed": c["speed"], "attack": c["attack"], "defense": c["defense"], "armor": c["armor"],
        "armorBreak": c["armorBreak"], "criticalChance": c["critChance"], "criticalMultiplier": c["critMult"],
        "evasion": c["evasion"], "precision": c["precision"], "durability": c["cured"], "damageReduction": 0.0,
        "alive": c["alive"], "star": float(c["star"]), "level": c["level"], "effects": []}


def _snapshot(players, enemies):
    return {"playerTeam": [_snap_card(c) for c in players],
            "enemyTeam": [_snap_card(c) for c in enemies],
            "playerBijuu": None, "enemyBijuu": None}


def _living(team):
    return [c for c in team if c["alive"]]


def _front_target(enemies):
    liv = _living(enemies)
    return min(liv, key=lambda c: c["slot"]) if liv else None


# ---------- motor ----------
def simulate(players, enemies, pvp=False, max_rounds=None, protect_players=False):
    max_rounds = int(max_rounds or _C["maxRounds"])
    rng = random.Random()
    rounds = []
    order_counter = [0]

    def do_damage(attacker, targets, skill_id, is_special, pvp_active):
        tgt_logs = []
        mult = _skill_mult(skill_id, is_special)
        for t in targets:
            if not t["alive"]:
                continue
            # acerto/evasao (subtracao simples; curva exata server-side)
            miss = rng.random() < max(0.0, t["evasion"] - attacker["precision"] + 1.0 - 1.0) and False
            base = attacker["attack"] * mult * _f_armor(t["armor"], attacker["armorBreak"]) * _f_defense(t["defense"])
            if pvp_active:
                base *= _C["pvpMultiplier"]
            crit = rng.random() < max(0.0, attacker["critChance"] - t["tenacity"])
            if crit:
                base *= _C["critMultiplier"]
            dmg = max(0.0, math.floor(base))
            t["hp"] = max(0.0, t["hp"] - dmg)
            # tutorial: o time do jogador nao morre (1a batalha e vitoria garantida)
            if protect_players and t["side"] == "PLAYER" and t["hp"] <= 0:
                t["hp"] = 1.0
            if t["hp"] <= 0:
                t["alive"] = False
            tgt_logs.append({
                "targetBattleCardId": t["id"], "targetSide": t["side"], "damage": float(dmg), "heal": 0.0,
                "healRolled": 0.0, "isCritical": crit, "isMiss": False, "appliedEffects": [],
                "resultState": {"hp": round(t["hp"], 1), "chakra": t["chakra"], "alive": t["alive"], "effects": []},
                "renown": 0})
        return tgt_logs

    def do_heal(actor, targets, skill_id):
        tgt_logs = []
        mult = _heal_mult(skill_id)
        for t in targets:
            if not t["alive"]:
                continue
            rolled = actor["attack"] * mult * (1.0 + t["cured"] / 100.0)
            new_hp = min(t["maxHp"], t["hp"] + rolled)
            eff = new_hp - t["hp"]
            t["hp"] = new_hp
            tgt_logs.append({
                "targetBattleCardId": t["id"], "targetSide": t["side"], "damage": 0.0,
                "heal": float(math.floor(eff)), "healRolled": float(math.floor(rolled)),
                "isCritical": False, "isMiss": False, "appliedEffects": [],
                "resultState": {"hp": round(t["hp"], 1), "chakra": t["chakra"], "alive": t["alive"], "effects": []},
                "renown": 0})
        return tgt_logs

    def act(card, rnum):
        is_special = (rnum % int(_C["specialEvery"]) == 0) and bool(card["special"])
        skill_id = card["special"] if is_special else card["basic"]
        allies = players if card["side"] == "PLAYER" else enemies
        foes = enemies if card["side"] == "PLAYER" else players
        pvp_active = pvp and rnum >= int(_C["pvpRound"])
        order_counter[0] += 1
        base = {"order": order_counter[0], "actionId": f"a{order_counter[0]:03d}",
                "actorBattleCardId": card["id"], "actorSide": card["side"], "skillId": skill_id,
                "skillType": "SPECIAL" if is_special else "BASIC", "animationHints": None,
                "bijuuFuryAfter": -1, "playerBijuuFuryAfter": -1, "enemyBijuuFuryAfter": -1,
                "isSpecial": is_special, "isConfused": False}
        if _is_heal_skill(skill_id):
            # cura: AllHeal=todos aliados vivos; senao o aliado vivo de menor HP%
            liv = _living(allies)
            if "AllHeal" in skill_id:
                targets = liv
            else:
                targets = [min(liv, key=lambda c: c["hp"] / c["maxHp"])] if liv else []
            logs = do_heal(card, targets, skill_id)
            base["logType"] = "HEAL"
        else:
            sk = _RULES["skillMultiplier"].get(skill_id, {})
            if is_special and sk.get("target") == "AOE":
                targets = _living(foes)
            else:
                ft = _front_target(foes)
                targets = [ft] if ft else []
            logs = do_damage(card, targets, skill_id, is_special, pvp_active)
            base["logType"] = "DAMAGE"
        base["targets"] = logs
        return base if logs else None

    initial = _snapshot(players, enemies)
    rnum = 0
    while rnum < max_rounds and _living(players) and _living(enemies):
        rnum += 1
        # ordem: maior velocidade; empate slot; player antes de enemy
        combatants = sorted(_living(players) + _living(enemies),
                            key=lambda c: (-c["speed"], c["slot"], 0 if c["side"] == "PLAYER" else 1))
        actions = []
        for c in combatants:
            if not c["alive"]:
                continue
            if not _living(players) or not _living(enemies):
                break
            a = act(c, rnum)
            if a:
                actions.append(a)
        rounds.append({"roundNumber": rnum, "startSnapshot": None, "actions": actions,
                       "endSnapshot": _snapshot(players, enemies)})

    pl_alive = bool(_living(players))
    en_alive = bool(_living(enemies))
    if pl_alive and not en_alive:
        result = "PLAYER_WIN"
    elif en_alive and not pl_alive:
        result = "ENEMY_WIN"
    else:
        # 30 rodadas: maior % de vida total
        pf = sum(c["hp"] for c in players) / max(1.0, sum(c["maxHp"] for c in players))
        ef = sum(c["hp"] for c in enemies) / max(1.0, sum(c["maxHp"] for c in enemies))
        result = "PLAYER_WIN" if pf >= ef else "ENEMY_WIN"
    return initial, rounds, _snapshot(players, enemies), result


# ====== RECOMPENSA DE JORNADA — valores EXATOS da captura oficial ======
# Fonte: respostas reais battles/start do servidor oficial (RELATORIO_NRLegends).
# Regras MEDIDAS:
#   - journeyCompletion.baseExp == journeyRewardWave.silverTotal (EXP = prata do estagio)
#   - EXP e level-up sao concedidos AQUI (expDetails); experience/process -> 410.
#   - Level-up da SO energy: energy(nivel_anterior) = floor(103 + 2.5*nivel).
#   - Rank por rodadas: <=4 S, 5-6 A (B/C nao observados -> 7-8 B, >8 C).

# Limiares de EXP p/ subir de nivel: EXATOS (niveis 1..15 da captura); >15 via fit aprox.
_EXP_THRESHOLDS = {1: 113, 2: 226, 3: 339, 4: 452, 5: 572, 6: 662, 7: 754, 8: 848,
                   9: 943, 10: 1041, 11: 1141, 12: 1242, 13: 1346, 14: 1452, 15: 1560}


def _exp_to_next(level):
    if level in _EXP_THRESHOLDS:
        return _EXP_THRESHOLDS[level]
    return int(round(level * level + 78.75 * level + 153.5))  # fit p/ >15 (aprox)


def _levelup_energy(from_level):
    return int(103 + 2.5 * from_level)  # floor; de N p/ N+1 (1->105 .. 15->140)


# Recompensas EXATAS por missao capturada (silver == baseExp; itens reais do servidor).
_CAPTURED_REWARDS = {
    "1-1": {"silver": 113, "items": [{"itemId": "5014", "amount": 5}, {"itemId": "5015", "amount": 3}]},
    "1-2": {"silver": 122, "items": [{"itemId": "5014", "amount": 4}, {"itemId": "5015", "amount": 3}, {"itemId": "200", "amount": 1}]},
}
_MISSION_ALIAS = {"Mission0": "1-1"}  # tutorial Mission0 == missao 1-1

# fator calibrado no 1-1 (3 Anbu: values.silver 300*3=900 -> 113) p/ missoes sem captura
_SILVER_SCALE = 113.0 / 900.0


def _enemy_values(cid):
    v = (_CAT.get(str(cid), {}) or {}).get("values") or {}
    return int(v.get("silver") or 0), int(v.get("exp") or 0)


def _stage_reward(target_id, enemies):
    """(silver, items). EXATO se a missao foi capturada; senao aproxima a prata pela
    soma de values.silver dos inimigos (fator calibrado no 1-1) e itens vazios."""
    key = _MISSION_ALIAS.get(str(target_id or ""), str(target_id or ""))
    cap = _CAPTURED_REWARDS.get(key)
    if cap:
        return int(cap["silver"]), [dict(i) for i in cap["items"]]
    raw = sum(_enemy_values(e["catalogId"])[0] for e in enemies)
    return int(round(raw * _SILVER_SCALE)), []


def _assign_renown(rounds, total_silver):
    """Distribui a prata pelos golpes nos inimigos (campo renown) -> ▣ sobe ao vivo.
    Retorna silverByEnemy (prata por battleCardId do inimigo)."""
    hits = [t for rd in rounds for a in rd["actions"] for t in a["targets"]
            if t.get("targetSide") == "ENEMY" and float(t.get("damage", 0)) > 0]
    n = len(hits)
    if n == 0 or total_silver <= 0:
        return {}
    per = total_silver // n
    rem = total_silver - per * n
    by_enemy = {}
    for i, t in enumerate(hits):
        val = per + (1 if i >= n - rem else 0)  # sobra nos ultimos golpes
        t["renown"] = int(val)
        eid = t.get("targetBattleCardId")
        by_enemy[eid] = by_enemy.get(eid, 0) + int(val)
    return by_enemy


def _rank_for(rounds_count):
    # Limiares da captura oficial: S 2-4, A 5-6, B 7, C 10 (8-9 inferidos: B<=9, C>=10).
    # OBS: meu motor leva mais rodadas que o original, entao o rank nao-tutorial ainda
    # fica aproximado (o numero de rodadas da minha simulacao difere do oficial).
    if rounds_count <= 4:
        return "S"
    if rounds_count <= 6:
        return "A"
    if rounds_count <= 9:
        return "B"
    return "C"


def _apply_exp(user, base_exp):
    """Credita EXP e sobe nivel no usuario; devolve (expDetails oficial, energy_gain).
    Level-up da SO energy. user guarda nivel + exp (exp = sobra dentro do nivel)."""
    if user is None:
        return None, 0
    prev_level = int(user.get("nivel") or 1)
    level = prev_level
    exp = int(user.get("exp") or 0) + int(base_exp)
    energy_gain = 0
    while exp >= _exp_to_next(level) and level < 999:
        exp -= _exp_to_next(level)
        energy_gain += _levelup_energy(level)
        level += 1
    user["nivel"] = level
    user["exp"] = exp
    leveled = level > prev_level
    det = {"uid": user.get("userId", ""), "previousLevel": prev_level, "level": level,
           "exp": exp, "rewards": {"gold": 0, "silver": 0, "energy": energy_gain},
           "levelUp": leveled, "maxLevel": False}
    if leveled:
        det["energyCredited"] = True
    return det, energy_gain


def _energy_cost(target_id):
    tgt = str(target_id or "")
    j = _JO_BY_NAME.get(_TUTORIAL_JOURNEY_NAME) if tgt == "Mission0" else _JO_BY_MISSION.get(tgt)
    if j and j.get("energyCost") is not None:
        return int(j.get("energyCost"))
    key = _MISSION_ALIAS.get(tgt, tgt)
    for jj in _JOURNEYS:
        for st in jj.get("stages", []):
            if str(st.get("id")) == key:
                return int(st.get("energyCost") or 6)
    return 6  # 1-1 custa 6 (captura oficial)


def run_battle(body, user=None):
    praw = body.get("playerTeam") or []
    eraw = body.get("enemyTeam") or []
    btype_pre = str(body.get("battleType") or "JOURNEY").upper()
    # cliente manda enemyTeam vazio em jornada/tutorial -> servidor resolve pelo targetId
    if not eraw and btype_pre == "JOURNEY":
        eraw = _resolve_enemies(body.get("targetId"), body.get("difficulty") or body.get("dificuldade"), body=body)
    # friendHelper (aliado do tutorial) luta do lado do jogador. Medido na RE:
    # TutorialAlly.CatalogId = "6013" (Naruto), SlotPreferido = 5.
    fh = body.get("friendHelper")
    if isinstance(fh, dict):
        fh_cid = str(fh.get("catalogId") or fh.get("cardId") or "6013")
        praw = list(praw) + [{"catalogId": fh_cid, "star": fh.get("star"),
                              "level": fh.get("level") or 1, "slot": fh.get("slot", 5),
                              "characterUid": fh.get("battleCardId") or "friend_tutorial",
                              "battleCardId": fh.get("battleCardId") or "friend_tutorial"}]
    players = [_mk_card(c, "PLAYER", i) for i, c in enumerate(praw)]
    enemies = [_mk_card(e, "ENEMY", i) for i, e in enumerate(eraw)]
    btype = (body.get("battleType") or "JOURNEY")
    pvp = str(btype).upper() in ("RANK", "RANKED", "ARENA", "DOJO", "DUEL5", "PVP")
    max_rounds = body.get("maxRounds")
    # 1a batalha do tutorial (Mission0) = vitoria garantida: protege o time do jogador
    is_tutorial = str(body.get("targetId") or "") == "Mission0"
    initial, rounds, final, result = simulate(players, enemies, pvp=pvp, max_rounds=max_rounds,
                                              protect_players=is_tutorial)

    bid = str(uuid.uuid4())
    phase_id = f"{bid}-ph1"
    stats = {"byBattleCard": [], "totals": {
        "damageDoneByPlayer": 0, "damageDoneByEnemy": 0, "healingDoneByPlayer": 0, "healingDoneByEnemy": 0,
        "buffsAppliedByPlayer": 0, "buffsAppliedByEnemy": 0, "debuffsAppliedByPlayer": 0, "debuffsAppliedByEnemy": 0}}
    phase = {"battlePhaseId": phase_id, "phaseNumber": 1, "status": "COMPLETED",
             "maxRounds": int(max_rounds or _C["maxRounds"]), "initialSnapshot": initial,
             "rounds": rounds, "finalSnapshot": final, "phaseStats": stats, "result": result}
    battle = {"battleId": bid, "ownerUserId": "", "battleType": btype,
              "targetId": body.get("targetId") or "", "status": "COMPLETED", "currentPhaseId": phase_id,
              "nextPhaseId": None, "result": result, "replayVisibility": "PRIVATE", "createdAt": _now_iso(),
              "lastUpdatedAt": _now_iso(), "expiresAt": None, "opponentUserId": body.get("opponentUserId") or "",
              "serverId": body.get("serverId") or "local-1", "reviveSilverCost": 0, "isElite": bool(body.get("isElite")),
              "totalWaves": int(body.get("totalWaves") or 1), "currentWaveIndex": 0,
              "rewardBank": {"journeyName": body.get("journeyName")}, "lockedTeamSnapshot": initial,
              "currentSnapshot": final, "battleStats": stats}
    # energia: debita o custo do estagio; devolve energyBalance (apos custo, antes do
    # credito de level-up, como no oficial). O credito de level-up vai pro saldo do user.
    energy_balance = None
    if user is not None:
        cost = _energy_cost(body.get("targetId"))
        user["energy"] = max(0, int(user.get("energy") or 0) - cost)
        energy_balance = int(user["energy"])

    # recompensa de jornada (so em vitoria de JOURNEY). EXP/level-up concedidos aqui
    # (expDetails), prata == baseExp, itens exatos das missoes capturadas.
    journey_reward_wave = None
    journey_completion = None
    journey_stage_rank = None
    if str(btype).upper() == "JOURNEY" and result == "PLAYER_WIN":
        rng = random.Random()
        journey = _find_journey(body)
        if journey:
            # EXATO do config oficial: silver, exp e drops (itens/personagens) da jornada
            smin = int(journey.get("minSilverReward") or 0)
            smax = int(journey.get("maxSilverReward") or smin)
            silver = rng.randint(smin, smax) if smax > smin else smin
            base_exp = int(journey.get("expReward") or silver)
            items, drop_chars, drop_pets = _roll_reward_list(journey.get("rewards"), rng)
        else:
            # fallback: missao sem config oficial -> prata aproximada pelos inimigos
            silver, items = _stage_reward(body.get("targetId"), enemies)
            base_exp = silver
            drop_chars, drop_pets = [], []
        silver_by_enemy = _assign_renown(rounds, silver)  # ▣ sobe por golpe
        # tutorial oficial e sempre S; nas demais, rank por rodadas (aprox: meu motor
        # leva mais rodadas que o original, entao o rank nao-tutorial e aproximado).
        rank = "S" if is_tutorial else _rank_for(len(rounds))
        wave_idx = int(body.get("currentWaveIndex") or 0)
        exp_details, energy_gain = _apply_exp(user, base_exp)
        if user is not None:
            if energy_gain:
                user["energy"] = int(user.get("energy") or 0) + energy_gain  # energia do level-up
            user["silver"] = int(user.get("silver") or 0) + silver           # credita a prata
            for dc in drop_chars:                                            # concede carta dropada
                import characters as _charlib
                for _ in range(int(dc.get("amount", 1))):
                    _charlib.grant(user, str(dc["charactersId"]))
        journey_stage_rank = {"stageIndex": wave_idx, "rank": rank,
                              "rounds": len(rounds), "improved": True}
        journey_completion = {"characters": drop_chars, "pets": drop_pets, "items": [],
                              "baseExp": base_exp, "vipExp": 0, "expDetails": exp_details}
        journey_reward_wave = {"waveIndex": wave_idx, "silverTotal": silver, "itemsTotal": items,
                               "silverByEnemy": silver_by_enemy, "itemsByEnemy": {}}

    return {"success": True, "error": None, "code": None, "battle": battle, "phase": phase,
            "rankedReward": None, "journeyRewardWave": journey_reward_wave,
            "journeyCompletion": journey_completion, "journeyStageRank": journey_stage_rank,
            "journeyRewardsAccumulated": None, "energyBalance": energy_balance,
            "eliteAttemptsUsed": None, "towerOutcome": None}


@router.post("/start")
async def start(request: Request):
    from main import load, save, find_user
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user(db, request)
    resp = run_battle(body, user=u)
    if u is not None:
        save(db)  # persiste nivel/exp/energia/silver creditados na batalha
    return resp


@router.get("/active")
def active():
    return {"success": True, "error": None, "battle": None, "phase": None,
            "journeyRewardWave": None, "journeyRewardsAccumulated": None}
