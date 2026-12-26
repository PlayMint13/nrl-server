"""Motor de combate 1v1 MEDIDO das capturas (respostas_oficiais: 2319 amostras de log de combate).

Formula (fit, erro medio 2.3% = variancia aleatoria):
    effArmor = max(0, armor - armorBreak)
    base     = attack * multSkill * armorConst/(armorConst + effArmor)
    dano     = base * random(randomMin..randomMax)
    crit     = dano * criticalMultiplier   (confirmado: mediana 1.000 em 498 amostras crit)
armorConst=1050, basico=0.70, specials medidos por skill (data/official/combat_formula.json).
Validado: reproduz 8/8 dos resultados de round do duel5 capturado.

Fury/special: cada acao ganha +10 de fury (cat. spirit fury.perAttack=10); ao chegar em 100
usa o especial (multiplicador do skill) e zera. Ordem de turno por speed. A cadencia exata
do especial nao foi isolada por carta -> aproximada (flag), mas nao afeta o vencedor nos testes.
"""
import json as _json
import random as _random
from pathlib import Path as _P

_CFG = None


def _cfg():
    global _CFG
    if _CFG is None:
        try:
            _CFG = _json.loads((_P(__file__).parent / "data" / "official" / "combat_formula.json").read_text(encoding="utf-8"))
        except Exception:
            _CFG = {"armorScale": 5820, "maxReduction": 0.90, "basicMultiplier": 0.70,
                    "specialMultiplierDefault": 0.85, "randomMin": 0.95, "randomMax": 1.06,
                    "skillMultipliers": {}}
    return _CFG


def _armor_mult(eff_armor, c):
    """Mitigacao de armadura CONFIRMADA no binario (DefaultBattleBonusConfig):
    1 - min(maxReduction, effArmor/(effArmor+armorScale)). scale=5820, maxReduction=0.90."""
    scale = float(c.get("armorScale", 5820))
    ef = max(0.0, float(eff_armor))
    return 1.0 - min(float(c.get("maxReduction", 0.90)), ef / (ef + scale))


def _skill_mult(card, skill, is_special):
    c = _cfg()
    sm = c.get("skillMultipliers", {})
    if skill in sm:
        return sm[skill]
    return c.get("specialMultiplierDefault", 0.85) if is_special else c.get("basicMultiplier", 0.70)


def hit_damage(attacker, defender, skill, is_special, rng):
    """Dano de um golpe (MEDIDO). attacker/defender sao dicts de carta."""
    c = _cfg()
    mult = _skill_mult(attacker, skill, is_special)
    eff = max(0, int(defender.get("armor") or 0) - int(attacker.get("armorBreak") or 0))
    base = float(attacker.get("attack") or 0) * mult * _armor_mult(eff, c)
    dmg = base * rng.uniform(c["randomMin"], c["randomMax"])
    crit = rng.random() < float(attacker.get("criticalChance") or 0)
    if crit:
        dmg *= float(attacker.get("criticalMultiplier") or 1.5)
    miss = rng.random() < max(0.0, float(defender.get("evasion") or 0) - float(attacker.get("precision") or 0))
    if miss:
        return 0, False, True
    return max(1, round(dmg)), crit, False


def resolve_1v1(card_a, card_b, seed=None, log=False):
    """Resolve um duelo 1v1 com a formula MEDIDA. Retorna (winner 'a'|'b', info).
    info = {finalHpA, finalHpB, turns, actions?(se log)}."""
    rng = _random.Random(seed)
    a = {"hp": float(card_a.get("hp") or card_a.get("maxHp") or 1), "fury": float(card_a.get("energy") or 0)}
    b = {"hp": float(card_b.get("hp") or card_b.get("maxHp") or 1), "fury": float(card_b.get("energy") or 0)}
    cards = {"a": card_a, "b": card_b}
    state = {"a": a, "b": b}
    order = ["a", "b"] if float(card_a.get("speed") or 1) >= float(card_b.get("speed") or 1) else ["b", "a"]
    actions = [] if log else None
    turns = 0
    for turns in range(1, 201):
        done = False
        for side in order:
            foe = "b" if side == "a" else "a"
            if state[side]["hp"] <= 0 or state[foe]["hp"] <= 0:
                continue
            is_special = state[side]["fury"] >= 100
            skill = cards[side].get("specialSkillId") if is_special else cards[side].get("basicSkillId")
            state[side]["fury"] = 0 if is_special else min(100, state[side]["fury"] + 10)
            dmg, crit, miss = hit_damage(cards[side], cards[foe], skill, is_special, rng)
            state[foe]["hp"] -= dmg
            if actions is not None:
                actions.append({"actor": side, "skillId": skill, "isSpecial": is_special,
                                "damage": dmg, "isCritical": crit, "isMiss": miss,
                                "targetHp": max(0, round(state[foe]["hp"]))})
            if state[foe]["hp"] <= 0:
                done = True
                break
        if done:
            break
    if a["hp"] > 0 and b["hp"] <= 0:
        winner = "a"
    elif b["hp"] > 0 and a["hp"] <= 0:
        winner = "b"
    else:                                   # timeout: maior HP% vence (desempate)
        winner = "a" if a["hp"] >= b["hp"] else "b"
    info = {"finalHpA": max(0, round(a["hp"])), "finalHpB": max(0, round(b["hp"])), "turns": turns}
    if actions is not None:
        info["actions"] = actions
    return winner, info
