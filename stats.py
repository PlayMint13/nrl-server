"""Calculo de atributos finais de personagem — REGRAS REAIS do servidor original.

FONTE (ground truth, capturado do servidor original): data/stat_rules.json
  Esse e o CharacterStatRules que o servidor original envia. O cliente usa ele via
  CharacterStatRules.TryCalculate (RVA 0x2782C3C). (A "conta fixa" do binario que eu
  tinha extraido antes era o FALLBACK, usado so quando o servidor NAO manda regras —
  nao e o caso do servidor original. Por isso os growth de agora, 0.0777/0.0755, sao
  diferentes do fallback 0.045/0.12.)

Formula (confirmada: levelFactor = nivel-1, do binario `sub w23, w21, #1`):
  stat_final = floor( base * (1 + growth[stat] * (nivel-1)) * mult )
  onde mult = hpMultiplier (p/ hp) ou multiplier (p/ attack/defense/armor/armorBreak),
  da linha de estrela correspondente em stars[].
  levelCap da estrela limita o nivel efetivo (6* -> 140).

base vem de stat_rules.characters[] (stats base VERDADEIROS, por birthStar).
growth vem de stat_rules.growth[] (por birthStar; hoje iguais entre si).
mult vem de stat_rules.stars[] (por valor de estrela: 2, 2.1, 3, ... 6).

AINDA NAO INCLUIDO (TODO): bonus de equipamento/pet/bijuu/suit e StatMultiplier (leader).
Chances (crit/evasao/precisao/durabilidade) nao estao no stat_rules — o servicer as manda
direto nos snapshots de batalha; aqui uso os defaults do cliente (crit 0.05, critMult 1.5).
"""
import json, math
from pathlib import Path

_RULES = json.load(open(Path(__file__).parent / "data" / "stat_rules.json", encoding="utf-8"))

# estrela (string e float) -> {multiplier, hpMultiplier, levelCap}
STARS = {}
for s in _RULES["stars"]:
    STARS[str(s["stars"])] = s
    STARS[str(float(s["stars"]))] = s

# birthStar -> {attack, hp, defense, armor, armorBreak}
GROWTH = {int(g["birthStar"]): g for g in _RULES["growth"]}
_GROWTH_DEFAULT = _RULES["growth"][0]

# id -> base real {birthStar, attack, hp, defense, armor, armorBreak}
BASE = {c["id"]: c for c in _RULES["characters"]}

STAR_SCALED = ("attack", "defense", "armor", "armorBreak")  # usam 'multiplier'; hp usa 'hpMultiplier'


def _star_row(star):
    if star is None:
        return STARS.get("2")
    k = str(star)
    if k in STARS:
        return STARS[k]
    try:
        f = float(str(star).replace("+", "."))
    except (TypeError, ValueError):
        return STARS.get("2")
    if str(f) in STARS:
        return STARS[str(f)]
    # mais proximo <= (conservador)
    best = None
    for s in _RULES["stars"]:
        if s["stars"] <= f + 1e-9 and (best is None or s["stars"] > best["stars"]):
            best = s
    return best or STARS.get("2")


def _lvl_factor(level, level_cap):
    try:
        lv = int(level)
    except (TypeError, ValueError):
        lv = 1
    if level_cap and level_cap > 0:
        lv = min(lv, int(level_cap))
    return max(0, lv - 1)


def has_base(char_id):
    return char_id in BASE


def compute_final(char_id, star, level, fallback_base=None):
    """Atributos finais no (estrela, nivel) pela regra real do servidor.

    char_id: id do personagem (string).
    star: valor de estrela ("2","5.1",...); None => 2*.
    level: nivel inteiro (>=1).
    fallback_base: dict de stats base p/ cartas que nao estao no stat_rules
        (as ~19 mais novas); se None e sem base, usa zeros. Marcado como nao-exato.
    Retorna (stats_dict, exato: bool).
    """
    row = _star_row(star)
    mult = float(row["multiplier"])
    hpmult = float(row["hpMultiplier"])
    lf = _lvl_factor(level, row.get("levelCap", 0))

    base = BASE.get(char_id)
    exato = base is not None
    if base is None:
        base = fallback_base or {}
    g = GROWTH.get(int(base.get("birthStar", 2)), _GROWTH_DEFAULT) if exato else _GROWTH_DEFAULT

    def val(stat, m):
        b = float(base.get(stat, 0) or 0)
        return int(math.floor(b * (1.0 + float(g[stat]) * lf) * m))

    out = {
        "attack": val("attack", mult),
        "defense": val("defense", mult),
        "armor": val("armor", mult),
        "armorBreak": val("armorBreak", mult),
        "hp": val("hp", hpmult),
        # chances/velocidade: defaults do cliente (nao estao no stat_rules)
        "speed": 10,
        "criticalChance": 0.05,
        "criticalMultiplier": 1.5,
        "criticalDamage": 1.5,
        "evasionChance": 0.0,
        "precisionChance": 1.0,
        "durabilityChance": 0.0,
        "cured": 0,
        "damageReduction": 0,
    }
    return out, exato


# chaves que o cliente espera em 'stats'/'finalStats' (CharacterStats)
STAT_KEYS = ("hp", "attack", "defense", "speed", "armor", "armorBreak",
             "criticalChance", "criticalDamage", "durabilityChance",
             "evasionChance", "precisionChance", "cured")


def as_character_stats(d):
    out = {k: d.get(k, 0) for k in STAT_KEYS}
    out["damageReduction"] = d.get("damageReduction", 0)
    return out
