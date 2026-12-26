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

# mapa char->{basic,special} MEDIDO nos replays oficiais (gerado dos logs de combate).
try:
    _MEASURED_SKILLS = json.load(open(BASE / "data" / "skills_measured.json", encoding="utf-8"))
except Exception:
    _MEASURED_SKILLS = {}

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


# Prioridade de posicao dos inimigos NAO-boss, medida no layout oficial (grade 2x3:
# fileira da frente = 0,1,2 / fundo = 3,4,5; o boss fica no 4 = centro-fundo).
# MEDIDO na captura do 1-2: slots 0,2,3,4,5 com o boss (6153) no 4 -> o preenchimento
# [0,2,3,5,1] + boss no 4 reproduz exatamente esse conjunto. Fases de 3 inimigos viram
# triangulo (0,2 na frente + boss no 4), igual ao original.
_POS_PRIORITY = [0, 2, 3, 5, 1]


def _assign_formation_slots(enemies):
    """Atribui slots staggered QUANDO o config nao traz slot (slot None). Se o config
    ja traz slots (fases capturadas, ex. 1-2), mantem como esta. Boss = minoria por
    catalogId (empate: maior star, depois ultimo indice) -> slot 4 (centro-fundo)."""
    if not enemies or any(e.get("slot") is not None for e in enemies):
        return enemies
    n = len(enemies)
    if n == 1:
        enemies[0]["slot"] = 1
        return enemies
    from collections import Counter
    cnt = Counter(str(e.get("catalogId")) for e in enemies)
    boss_idx = sorted(range(n), key=lambda i: (cnt[str(enemies[i].get("catalogId"))],
                      -float(enemies[i].get("star") or 0), -i))[0]
    pi = 0
    for i, e in enumerate(enemies):
        if i == boss_idx:
            e["slot"] = 4
        else:
            e["slot"] = _POS_PRIORITY[pi] if pi < len(_POS_PRIORITY) else (6 + pi)
            pi += 1
    return enemies


def _enemies_from_journey(journey, wave_index=0):
    """Inimigos da jornada oficial (stages[wave].enemies). Slots: do config quando
    presentes (capturados); senao formacao staggered (centro-fundo p/ boss)."""
    stages = (journey or {}).get("stages") or []
    if not stages:
        return []
    # level de fallback: herda o primeiro wave com level definido na MESMA jornada
    # (waves com level null nao devem cair para 1 se a fase tem outras waves com level).
    jlvl = next((s.get("level") for s in stages if s.get("level") is not None), 1)
    st = stages[min(wave_index, len(stages) - 1)]
    lvl = st.get("level") if st.get("level") is not None else jlvl
    out = []
    for e in st.get("enemies", []):
        out.append({"catalogId": str(e.get("characterId")), "star": e.get("star"),
                    "level": lvl, "slot": e.get("slot")})
    return _assign_formation_slots(out)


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
        return _assign_formation_slots(_enemies_from_boss(_TUTORIAL_BOSS_KEY, 0, 1))
    for jj in _JOURNEYS:
        for st in jj.get("stages", []):
            if str(st.get("id")) == tgt:
                lvl = st.get("level") or 1
                out = [{"catalogId": str(e.get("characterId")), "star": e.get("star"),
                        "level": lvl, "slot": e.get("slot")} for e in st.get("enemies", [])]
                return _assign_formation_slots(out)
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
    # 1) mapa MEDIDO nos replays oficiais (char->basic/special) tem prioridade: o catalogo
    #    traz specials errados p/ varios chars (ex.: 6012 special=Action_Shino, mas no combate
    #    usa Action_ShikamaruKagemane). So cobre os chars observados; o resto cai no catalogo.
    m = _MEASURED_SKILLS.get(str(catalog_id))
    if m:
        return m.get("basic") or "DashDirectStrike_", m.get("special") or ""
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
        "alive": c["alive"], "star": float(c["star"]), "level": c["level"], "effects": [],
        # campos do snapshot MEDIDOS no 040 (faltavam): skillIds do personagem (_card_skills) +
        # energy/revivable/reviveHpPercent/healingTakenBonus com os valores observados.
        "basicSkillId": c.get("basic") or "", "basicSkillId2": c.get("basic") or "",
        "specialSkillId": c.get("special") or "", "energy": 0, "healingTakenBonus": 0,
        "revivable": True, "reviveHpPercent": 0.3}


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
        # special ABRE o combate: rodadas 1,4,7... = (rnum-1) % 3 == 0 (medido nos replays
        # oficiais; antes era rnum%3 -> especiais nas rodadas 3,6,9, atrasando o AoE).
        is_special = ((rnum - 1) % int(_C["specialEvery"]) == 0) and bool(card["special"])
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
                # cap de alvos POR-SKILL (medido): Kagemane=3, MeiGata=6 (time todo), etc.
                _cap = int(sk.get("maxTargets") or 3)
                # AoE acerta no MAXIMO 3 alvos (os da frente, por slot) — medido nos replays
                # (Kagemane com 5 inimigos vivos atingiu so 3).
                targets = sorted(_living(foes), key=lambda c: c["slot"])[:_cap]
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
    # Limiares EXATOS da captura oficial: S 2-4, A 5-6, B 7-8, C 9-10, D 11+.
    # OBS: meu motor leva mais rodadas que o original, entao o rank nao-tutorial ainda
    # fica aproximado (o numero de rodadas da minha simulacao difere do oficial).
    if rounds_count <= 4:
        return "S"
    if rounds_count <= 6:
        return "A"
    if rounds_count <= 8:
        return "B"
    if rounds_count <= 10:
        return "C"
    return "D"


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


_EMPTY_STATS = {"byBattleCard": [], "totals": {
    "damageDoneByPlayer": 0, "damageDoneByEnemy": 0, "healingDoneByPlayer": 0, "healingDoneByEnemy": 0,
    "buffsAppliedByPlayer": 0, "buffsAppliedByEnemy": 0, "debuffsAppliedByPlayer": 0, "debuffsAppliedByEnemy": 0}}


def _wave_silver(total, wave_index, total_waves):
    """Distribui a prata TOTAL da jornada pelas ondas com peso (onda+1), igual ao
    oficial (ex.: 113 em 3 ondas -> 19/38/56). A ultima onda absorve a sobra."""
    total = int(total)
    if total_waves <= 1:
        return total
    s = sum(range(1, total_waves + 1))
    if wave_index >= total_waves - 1:
        prev = sum(int(round((w + 1) * total / s)) for w in range(total_waves - 1))
        return total - prev
    return int(round((wave_index + 1) * total / s))


def _mk_players(praw, body):
    """Cartas do jogador + friendHelper (Naruto 6013, medido na RE)."""
    praw = list(praw or [])
    fh = body.get("friendHelper")
    if isinstance(fh, dict):
        fh_cid = str(fh.get("catalogId") or fh.get("cardId") or "6013")
        praw = praw + [{"catalogId": fh_cid, "star": fh.get("star"), "level": fh.get("level") or 1,
                        "slot": fh.get("slot", 5),
                        "characterUid": fh.get("battleCardId") or "friend_tutorial",
                        "battleCardId": fh.get("battleCardId") or "friend_tutorial"}]
    # battleCardId no formato OFICIAL (snapshot 040): player_slot_<slot>_<idx>. O cliente usa
    # esse id pra mapear cartas no reveal/rounds; gerado pelo servidor (autoritativo).
    out = []
    for i, c in enumerate(praw):
        c = dict(c)
        c["battleCardId"] = "player_slot_%d_%d" % (int(c.get("slot", i)), i)
        out.append(_mk_card(c, "PLAYER", i))
    return out


def _reward_split(total_silver, items, enemy_keys, boss_pos):
    """Distribui silver e itens pelos inimigos, reproduzindo a regra MEDIDA no 1-2
    (4 amostras, BossData_Anbu[1-2]) e confirmada no silver do 4-1:
      silver: peso 2 no boss (maior maxHp), 1 nos demais; round(total*peso/pesoTotal)
              e a sobra nos primeiros slots. DETERMINISTICO (bate exato nas capturas).
      itens:  ultimo item do config -> ultimo inimigo (especial, ex 200);
              penultimo -> boss (raro, ex 5015); comuns restantes -> espalhados nos
              slots ANTES do boss (par com sobra nos primeiros). O split fino do comum
              e aleatorio no oficial; aqui e deterministico e estruturalmente identico.
    Devolve (silverByEnemy, itemsByEnemy, itemsTotal)."""
    keys = list(enemy_keys)
    n = len(keys)
    if n == 0:
        return {}, {}, [dict(it) for it in (items or [])]
    bp = boss_pos if 0 <= boss_pos < n else 0
    # ---- silver ----
    weights = [2 if i == bp else 1 for i in range(n)]
    tw = sum(weights)
    sv = [int(round(int(total_silver) * w / tw)) for w in weights]
    rem = int(total_silver) - sum(sv)
    i = 0
    while rem != 0:
        sv[i % n] += 1 if rem > 0 else -1
        rem += -1 if rem > 0 else 1
        i += 1
    sby = {keys[i]: int(sv[i]) for i in range(n)}
    # ---- itens ----
    ibe = {k: [] for k in keys}
    its = [{"itemId": str(it.get("itemId") or it.get("id") or ""), "amount": int(it.get("amount") or 0)}
           for it in (items or []) if (it.get("itemId") or it.get("id")) and int(it.get("amount") or 0)]
    itotal = [dict(it) for it in its]
    if its:
        special = its.pop()                      # ultimo -> ultimo inimigo
        ibe[keys[n - 1]].append(dict(special))
        if its:
            rare = its.pop()                     # penultimo -> boss
            ibe[keys[bp]].append(dict(rare))
        front = [j for j in range(n) if j != n - 1 and j != bp] or \
                [j for j in range(n) if j != n - 1] or [0]
        for it in its:                           # comuns -> slots antes do boss
            amt = it["amount"]; m = len(front)
            base, extra = divmod(amt, m)
            for idx, j in enumerate(front):
                a = base + (1 if idx < extra else 0)
                if a:
                    ibe[keys[j]].append({"itemId": it["itemId"], "amount": a})
    return sby, ibe, itotal


def _phase_and_reward(players, enemies, body, wave_index, total_waves, is_tutorial,
                      max_rounds, total_silver, user, wave_items=None):
    """Simula UMA onda. Devolve (phase, result, reward_wave, stage_rank, final).
    Credita a prata da onda no saldo; NAO aplica EXP (so no fim da jornada).
    wave_items: itens a exibir no bau desta onda (display; o credito no bag e no finalize)."""
    initial, rounds, final, result = simulate(players, enemies, pvp=False,
                                              max_rounds=max_rounds, protect_players=is_tutorial)
    phase_id = "phase_%03d" % (wave_index + 1)
    phase = {"battlePhaseId": phase_id, "phaseNumber": wave_index + 1, "status": "CONCLUDED",
             "maxRounds": int(max_rounds or _C["maxRounds"]), "initialSnapshot": initial,
             "rounds": rounds, "finalSnapshot": final, "phaseStats": dict(_EMPTY_STATS), "result": result}
    reward_wave = None
    stage_rank = None
    if result == "PLAYER_WIN":
        wsilver = _wave_silver(total_silver, wave_index, total_waves)
        _assign_renown(rounds, wsilver)        # ▣ sobe por golpe (barra ao vivo)
        rank = "S" if is_tutorial else _rank_for(len(rounds))
        stage_rank = {"stageIndex": wave_index, "rank": rank, "rounds": len(rounds), "improved": True}
        enemy_keys = [c.get("id") for c in enemies]
        boss_pos = max(range(len(enemies)), key=lambda i: enemies[i].get("maxHp") or 0) if enemies else 0
        sbe, ibe, itotal = _reward_split(wsilver, wave_items, enemy_keys, boss_pos)
        reward_wave = {"waveIndex": wave_index, "silverTotal": wsilver, "itemsTotal": itotal,
                       "silverByEnemy": sbe, "itemsByEnemy": ibe}
        if user is not None:
            user["silver"] = int(user.get("silver") or 0) + wsilver
    return phase, result, reward_wave, stage_rank, final


def _mark_journey_beaten(user, journey_name):
    if user is not None and journey_name:
        b = user.setdefault("beatenJourneys", [])
        if journey_name not in b:
            b.append(journey_name)


def _finalize_journey(user, base_exp, items, drop_chars, drop_pets, reward_wave):
    """Fim da jornada: aplica EXP/level-up, credita itens+cartas, devolve journeyCompletion."""
    exp_details, energy_gain = _apply_exp(user, base_exp)
    if user is not None:
        if energy_gain:
            user["energy"] = int(user.get("energy") or 0) + energy_gain
        # credita os itens dropados na bag do usuario (user['bag'] = {id: qtd}).
        # Sem isso a batalha mostrava os itens no resultado mas /api/bag vinha vazio.
        bag = user.setdefault("bag", {})
        for it in (items or []):
            iid = str(it.get("itemId") or it.get("id") or "")
            amt = int(it.get("amount") or it.get("Quantidade") or 0)
            if iid and amt:
                bag[iid] = int(bag.get(iid, 0)) + amt
        for dc in drop_chars:
            import characters as _charlib
            for _ in range(int(dc.get("amount", 1))):
                _charlib.grant(user, str(dc["charactersId"]))
    # reward_wave.itemsTotal/itemsByEnemy ja foram populados em _phase_and_reward
    # (display do bau). journeyCompletion.items fica vazio: no oficial os drops da fase
    # aparecem como itens de onda (itemsTotal), nao em completion.items (MEDIDO no 4-1).
    return {"characters": drop_chars, "pets": drop_pets, "items": [],
            "baseExp": base_exp, "vipExp": 0, "expDetails": exp_details}


def _reward_bank(journey_name, total_silver, base_exp, items, drop_chars, drop_pets, total_waves):
    """battle.rewardBank no shape OFICIAL (040). itemsTimeline = lista FLAT de itemIds (1 por
    unidade de amount) na ordem de exibicao — e o que DRIVA a animacao de reveal dos drops
    (ex.: sushi). Sem isso o cliente credita o item mas nao anima o ganho. MEDIDO no 040:
    waveSilverShares/waveItemShares por onda, creditedWaves vazio, completion sem expDetails."""
    timeline = []
    for it in (items or []):
        iid = str(it.get("itemId") or it.get("id") or "")
        amt = int(it.get("amount") or 0)
        if iid and amt > 0:
            timeline += [iid] * amt
    tw = max(1, int(total_waves or 1))
    if tw <= 1:
        wave_silver = [int(total_silver)]
        wave_items = [len(timeline)]
    else:
        # multi-wave: prata distribuida por onda (mesma regra do _wave_silver); itens exibidos
        # na ultima onda (igual ao fluxo wave0_items=[] p/ multi-wave).
        wave_silver = [_wave_silver(total_silver, w, tw) for w in range(tw)]
        wave_items = [0] * (tw - 1) + [len(timeline)]
    return {
        "journeyName": journey_name,
        "totalSilver": int(total_silver),
        "waveSilverShares": wave_silver,
        "itemsTimeline": timeline,
        "waveItemShares": wave_items,
        "creditedWaves": {},
        "completion": {"characters": drop_chars or [], "pets": drop_pets or [],
                       "baseExp": int(base_exp), "vipExp": 0, "vipSilverBonus": 0, "items": []},
    }


def _battle_obj(bid, body, status, phase, final, total_waves, cur_wave_index, next_phase, result, user,
                reward_bank=None):
    return {"battleId": bid, "ownerUserId": (user.get("userId", "") if user else ""),
            "battleType": body.get("battleType") or "JOURNEY", "targetId": body.get("targetId") or "",
            "status": status, "currentPhaseId": phase["battlePhaseId"], "nextPhaseId": next_phase,
            "result": (result if status == "CONCLUDED" else None), "replayVisibility": "PRIVATE",
            "createdAt": _now_iso(), "lastUpdatedAt": _now_iso(), "expiresAt": None,
            "opponentUserId": body.get("opponentUserId") or "", "serverId": body.get("serverId") or "S1",
            "reviveSilverCost": 0, "isElite": bool(body.get("isElite")), "totalWaves": total_waves,
            "currentWaveIndex": cur_wave_index,
            "rewardBank": reward_bank if reward_bank is not None else {"journeyName": body.get("journeyName")},
            "lockedTeamSnapshot": phase["initialSnapshot"], "currentSnapshot": final,
            "battleStats": phase["phaseStats"]}


def _battle_err(error, code=None):
    return {"success": False, "error": error, "code": code, "battle": None, "phase": None,
            "rankedReward": None, "journeyRewardWave": None, "journeyCompletion": None,
            "journeyStageRank": None, "journeyRewardsAccumulated": None, "energyBalance": None,
            "eliteAttemptsUsed": None, "towerOutcome": None}


def run_battle(body, user=None):
    btype = (body.get("battleType") or "JOURNEY")
    # Reino Fantasma (GHOST_KINGDOM_MISSION): modo sem NENHUMA batalha medida com sucesso.
    # A jornada "Reino Fantasma" nao esta no catalogo oficial -> retorna o erro OFICIAL
    # MEDIDO (parte5) em vez de fabricar uma batalha com dados inventados.
    if str(btype).upper() == "GHOST_KINGDOM_MISSION":
        jn = body.get("journeyName") or ""
        if jn not in _JO_BY_NAME:
            return _battle_err("Jornada não encontrada no catálogo.")
    is_journey = str(btype).upper() == "JOURNEY"
    target_id = body.get("targetId") or ""
    is_tutorial = str(target_id) == "Mission0"
    max_rounds = body.get("maxRounds")
    rng = random.Random()

    players = _mk_players(body.get("playerTeam"), body)
    # Servidor AUTORITATIVO: em jornada o roster de inimigos (personagens + slots/lineup)
    # vem SEMPRE do config oficial, nao do enemyTeam que o cliente manda. O cliente envia
    # um time reduzido/bagunçado; o oficial monta do config (captura do 1-2 mostra 5
    # inimigos nos slots 0,2,3,4,5). So usa o enemyTeam do cliente se o config nao
    # resolver a fase (ex.: batalha custom/nao-jornada).
    eraw = _resolve_enemies(target_id, body.get("difficulty"), body=body) if is_journey else []
    if not eraw:
        eraw = body.get("enemyTeam") or []
    # battleCardId no formato OFICIAL (snapshot 040): journey_<journeyName>_w<wave>_slot_<slot>.
    # As chaves de itemsByEnemy usam esse id; a animacao de reveal solta o drop de cada inimigo
    # casando a chave com o battleCardId. Com id generico (e1/e2) o cliente nao mapeia o drop.
    _jn = body.get("journeyName") or target_id or "journey"
    enemies = []
    for i, e in enumerate(eraw):
        e = dict(e)
        e["battleCardId"] = "journey_%s_w0_slot_%d" % (_jn, int(e.get("slot", i)))
        enemies.append(_mk_card(e, "ENEMY", i))

    journey = _find_journey(body) if is_journey else None
    total_waves = len(journey["stages"]) if (journey and journey.get("stages")) else int(body.get("totalWaves") or 1)

    # recompensa total da jornada rolada UMA vez (distribuida por onda; itens/cartas no fim)
    if journey:
        # MEDIDO (capture 4-1): totalSilver == baseExp == expReward (deterministico,
        # nao e range aleatorio). minSilverReward==maxSilverReward==expReward no config.
        base_exp = int(journey.get("expReward") or journey.get("minSilverReward") or 0)
        total_silver = base_exp
        items, drop_chars, drop_pets = _roll_reward_list(journey.get("rewards"), rng)
    else:
        total_silver, items = _stage_reward(target_id, enemies)
        base_exp, drop_chars, drop_pets = total_silver, [], []

    bid = str(uuid.uuid4())
    energy_balance = None
    if user is not None:
        user["energy"] = max(0, int(user.get("energy") or 0) - _energy_cost(target_id))
        energy_balance = int(user["energy"])

    # onda unica exibe todos os itens no bau; multi-wave exibe no fim (ultima onda)
    wave0_items = items if total_waves <= 1 else []
    phase, result, reward_wave, stage_rank, final = _phase_and_reward(
        players, enemies, body, 0, total_waves, is_tutorial, max_rounds, total_silver, user,
        wave_items=wave0_items)

    completion = None
    multi = is_journey and total_waves > 1 and result == "PLAYER_WIN"
    if multi:
        status, next_phase, cur_wave = "IN_PROGRESS", "phase_002", 1
        if user is not None:
            user["activeBattle"] = {"battleId": bid, "journeyName": body.get("journeyName"),
                                    "targetId": target_id, "totalWaves": total_waves, "currentWave": 1,
                                    "playerRaw": body.get("playerTeam") or [], "friendHelper": body.get("friendHelper"),
                                    "totalSilver": total_silver, "baseExp": base_exp,
                                    "items": items, "chars": drop_chars, "pets": drop_pets,
                                    "serverId": body.get("serverId")}
    else:
        status, next_phase, cur_wave = "CONCLUDED", None, 0
        if is_journey and result == "PLAYER_WIN":
            completion = _finalize_journey(user, base_exp, items, drop_chars, drop_pets, reward_wave)

    rbank = _reward_bank(body.get("journeyName"), total_silver, base_exp, items, drop_chars, drop_pets, total_waves)
    battle = _battle_obj(bid, body, status, phase, final, total_waves, cur_wave, next_phase, result, user,
                         reward_bank=rbank)
    return {"success": True, "error": None, "code": None, "battle": battle, "phase": phase,
            "rankedReward": None, "journeyRewardWave": reward_wave, "journeyCompletion": completion,
            "journeyStageRank": stage_rank, "journeyRewardsAccumulated": None,
            "energyBalance": energy_balance, "eliteAttemptsUsed": None, "towerOutcome": None}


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
        save(db)  # persiste nivel/exp/energia/silver/activeBattle
    return resp


@router.post("/{battle_id}/phases/resolve")   # ondas seguintes de jornada multi-wave
async def resolve(battle_id: str, request: Request):
    from main import load, save, find_user
    try:
        body = await request.json()
    except Exception:
        body = {}
    db = load()
    u = find_user(db, request)
    st = (u or {}).get("activeBattle") if u else None
    if not u or not st or st.get("battleId") != battle_id:
        return {"success": False, "error": "NO_ACTIVE_BATTLE", "code": None, "battle": None,
                "phase": None, "journeyRewardWave": None, "journeyCompletion": None,
                "journeyStageRank": None, "journeyRewardsAccumulated": None, "energyBalance": None,
                "eliteAttemptsUsed": None, "towerOutcome": None}
    wave = int(st.get("currentWave") or 1)
    total_waves = int(st.get("totalWaves") or 1)
    journey = _JO_BY_NAME.get(st.get("journeyName"))
    jbody = {"battleType": "JOURNEY", "journeyName": st.get("journeyName"), "targetId": st.get("targetId"),
             "currentWaveIndex": wave, "friendHelper": st.get("friendHelper"),
             "playerTeam": st.get("playerRaw"), "serverId": st.get("serverId")}
    players = _mk_players(st.get("playerRaw"), jbody)
    enemies_raw = _enemies_from_journey(journey, wave) if journey else []
    _jn = st.get("journeyName") or st.get("targetId") or "journey"
    enemies = []
    for i, e in enumerate(enemies_raw):
        e = dict(e)
        e["battleCardId"] = "journey_%s_w%d_slot_%d" % (_jn, wave, int(e.get("slot", i)))
        enemies.append(_mk_card(e, "ENEMY", i))

    final_wave = wave >= total_waves - 1
    phase, result, reward_wave, stage_rank, final = _phase_and_reward(
        players, enemies, jbody, wave, total_waves, False, body.get("maxRounds"),
        int(st.get("totalSilver") or 0), u,
        wave_items=(st.get("items") or []) if final_wave else [])

    completion = None
    if result != "PLAYER_WIN":
        status, next_phase, cur_wave = "CONCLUDED", None, wave
        u.pop("activeBattle", None)
    elif wave >= total_waves - 1:                       # ultima onda vencida
        status, next_phase, cur_wave = "CONCLUDED", None, wave
        completion = _finalize_journey(u, int(st.get("baseExp") or 0), st.get("items") or [],
                                       st.get("chars") or [], st.get("pets") or [], reward_wave)
        _mark_journey_beaten(u, st.get("journeyName"))
        u.pop("activeBattle", None)
    else:
        status, next_phase, cur_wave = "IN_PROGRESS", "phase_%03d" % (wave + 2), wave + 1
        st["currentWave"] = wave + 1

    rbank = _reward_bank(st.get("journeyName"), int(st.get("totalSilver") or 0), int(st.get("baseExp") or 0),
                         st.get("items") or [], st.get("chars") or [], st.get("pets") or [], total_waves)
    battle = _battle_obj(battle_id, jbody, status, phase, final, total_waves, cur_wave, next_phase, result, u,
                         reward_bank=rbank)
    save(db)
    return {"success": True, "error": None, "code": None, "battle": battle, "phase": phase,
            "rankedReward": None, "journeyRewardWave": reward_wave, "journeyCompletion": completion,
            "journeyStageRank": stage_rank, "journeyRewardsAccumulated": None,
            "energyBalance": int(u.get("energy") or 0), "eliteAttemptsUsed": None, "towerOutcome": None}


@router.post("/{battle_id}/phases/resolve-remaining")   # MEDIDO parte6: resolve TODAS as ondas restantes
async def resolve_remaining(battle_id: str, request: Request):
    """Resolve de uma vez todas as ondas que faltam da batalha (auto). MEDIDO parte6:
    body {maxRounds} -> {success, battle, resolvedPhases[], journeyRewardWaves[], journeyCompletion, journeyStageRank}."""
    from main import load, save, find_user
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user(db, request)
    st = (u or {}).get("activeBattle") if u else None
    if not u or not st or st.get("battleId") != battle_id:
        return {"success": False, "error": "NO_ACTIVE_BATTLE", "battle": None,
                "resolvedPhases": None, "journeyRewardWaves": None,
                "journeyCompletion": None, "journeyStageRank": None}
    journey = _JO_BY_NAME.get(st.get("journeyName"))
    total_waves = int(st.get("totalWaves") or 1)
    resolved_phases, reward_waves = [], []
    completion, stage_rank, final, phase = None, None, None, None
    status, next_phase, cur_wave, result = "IN_PROGRESS", None, int(st.get("currentWave") or 1), "PLAYER_WIN"
    for _ in range(total_waves + 1):
        wave = int(st.get("currentWave") or 1)
        jbody = {"battleType": "JOURNEY", "journeyName": st.get("journeyName"), "targetId": st.get("targetId"),
                 "currentWaveIndex": wave, "friendHelper": st.get("friendHelper"),
                 "playerTeam": st.get("playerRaw"), "serverId": st.get("serverId")}
        players = _mk_players(st.get("playerRaw"), jbody)
        enemies_raw = _enemies_from_journey(journey, wave) if journey else []
        _jn = st.get("journeyName") or st.get("targetId") or "journey"
        enemies = []
        for i, e in enumerate(enemies_raw):
            e = dict(e)
            e["battleCardId"] = "journey_%s_w%d_slot_%d" % (_jn, wave, int(e.get("slot", i)))
            enemies.append(_mk_card(e, "ENEMY", i))
        final_wave = wave >= total_waves - 1
        phase, result, reward_wave, sr, final = _phase_and_reward(
            players, enemies, jbody, wave, total_waves, False, body.get("maxRounds"),
            int(st.get("totalSilver") or 0), u,
            wave_items=(st.get("items") or []) if final_wave else [])
        resolved_phases.append(phase)
        if reward_wave:
            reward_waves.append(reward_wave)
        if sr:
            stage_rank = sr
        if result != "PLAYER_WIN":
            status, next_phase, cur_wave = "CONCLUDED", None, wave
            u.pop("activeBattle", None)
            break
        if final_wave:
            status, next_phase, cur_wave = "CONCLUDED", None, wave
            completion = _finalize_journey(u, int(st.get("baseExp") or 0), st.get("items") or [],
                                           st.get("chars") or [], st.get("pets") or [], reward_wave)
            _mark_journey_beaten(u, st.get("journeyName"))
            u.pop("activeBattle", None)
            break
        st["currentWave"] = wave + 1
    rbank = _reward_bank(st.get("journeyName"), int(st.get("totalSilver") or 0), int(st.get("baseExp") or 0),
                         st.get("items") or [], st.get("chars") or [], st.get("pets") or [], total_waves)
    battle = _battle_obj(battle_id, {"battleType": "JOURNEY", "journeyName": st.get("journeyName"),
                                     "targetId": st.get("targetId"), "playerTeam": st.get("playerRaw"),
                                     "serverId": st.get("serverId")},
                         status, phase, final, total_waves, cur_wave, next_phase, result, u, reward_bank=rbank)
    save(db)
    return {"success": True, "battle": battle, "resolvedPhases": resolved_phases,
            "journeyRewardWaves": reward_waves, "journeyCompletion": completion,
            "journeyStageRank": stage_rank}


@router.get("/active")
def active():
    return {"success": True, "error": None, "battle": None, "phase": None,
            "journeyRewardWave": None, "journeyRewardsAccumulated": None}


@router.get("/history")                    # GetBattleHistoryAsync (MEDIDO parte9: lista)
def battles_history(request: Request):
    from main import load, find_user
    u = find_user(load(), request)
    return {"success": True, "history": (u or {}).get("battleHistory", []) if u else []}
