"""Calculo de atributos finais de personagem — a "conta fixa" do cliente.

PROVENIENCIA (tudo medido, nada inventado):
  Formula e constantes extraidas de libil2cpp.so, metodo
  Personagem.CalcularAtributosPersonagens() @ RVA 0x288005C.
  O metodo chama CharacterStatRules.TryCalculate (RVA 0x2782C3C) primeiro; quando as
  regras do servidor estao vazias (caso do nosso servidor E do servidor original — nao
  existe cache de stat-rules no device), TryCalculate retorna false e roda o calculo
  INLINE abaixo. Logo, esta conta == o que o jogo mostra.

  levelFactor = (nivel - 1)            [binario: sub w23, w21, #1; scvtf]
  stat_mult   = base * (1 + growth*levelFactor) * multEstrela   depois floor()

  growth por stat (floats lidos de .rodata do binario):
    attack     0.045   @0xea16e8 lane0   (campo Ataque     +0xB4)
    defense    0.02    @0xea16e8 lane1   (campo Defesa     +0xB8)
    armor      0.05    @0xea0160         (campo Armor      +0xE4)
    armorBreak 0.05    @0xea0160         (campo ArmorBreak +0xE0)
    hp         0.12    @0xea0018         (campo HpMax      +0xC0)

  Stats de chance (SEM multEstrela, somados com teto) — do mesmo bloco inline:
    critChance = base + clamp(0.02*levelFactor, 0, 0.5)   @0xea0368 / teto @0xea0300... (teto aprox)
    durability = base + clamp(0.02*levelFactor, 0, 0.1)   (teto aprox, do binario)
    evasion/precision = base + termo pequeno              (aprox; nao critico p/ combate)
    critMult, speed, cured = base direto (crescem via pet/equip, nao por nivel)

  Depois o jogo soma bonus de equipamento/pet/bijuu/suit e aplica StatMultiplier
  (leader skill). Isso NAO esta aqui ainda — ver compute_full() (TODO equip/pet/suit).

NAO CALIBRADO — multiplicador de estrela (multEstrela):
  O binario le esse mult de um campo armazenado por estado-de-estrela
  ([stats+0x18]+0x30, via metodo 0x264faa4), NAO de uma formula. O unico ponto conhecido
  e 5.1* -> 1.30, e esse 1.30 vem do TEXTO do FAQ do jogo ("+30%"), nao de captura do
  servidor. A tabela real por estrela ainda nao foi medida. STAR_MULT abaixo marca o que
  e conhecido vs assumido. Receita pra cravar: capturar uma resposta de GetAttributes do
  servidor real (ou ler o campo [stats+0x18]+0x30 no ReClass p/ um personagem de cada
  estrela) e preencher STAR_MULT.
"""
import math

# growth por nivel — MEDIDO do binario (ground truth)
GROWTH = {"attack": 0.045, "defense": 0.02, "armor": 0.05, "armorBreak": 0.05, "hp": 0.12}
STAR_SCALED = ("attack", "defense", "armor", "armorBreak", "hp")

# Multiplicador de estrela por valor de estrela (string como vem no catalogo: "2","5.1",...).
# status: "faq"   = 5.1 do texto do FAQ (nao medido do servidor)
#         "assum" = assumido por interpolacao do FAQ ("ate +50% de 2* a 6*") — NAO CALIBRADO
STAR_MULT = {
    "2":   1.00,   # assum (ancora inferior: base ~ 2*)
    "2.1": 1.00,   # assum
    "3":   1.10,   # assum
    "3.1": 1.10,   # assum
    "4":   1.18,   # assum
    "4.1": 1.18,   # assum
    "4.2": 1.18,   # assum
    "5":   1.25,   # assum
    "5.1": 1.30,   # faq  (unico valor conhecido)
    "5.2": 1.32,   # assum
    "5.3": 1.34,   # assum
    "6":   1.50,   # assum (ancora superior: FAQ "+50%")
}
STAR_MULT_CALIBRATED = False  # vira True quando preenchido com captura/ReClass do servidor real


def _star_key(star):
    """Normaliza o valor de estrela para a chave de STAR_MULT."""
    if star is None:
        return "2"
    s = str(star).strip()
    if s in STAR_MULT:
        return s
    try:
        f = float(s)
    except ValueError:
        return "2"
    # casa exata por valor; senao o mais proximo <= (conservador)
    best = "2"
    bestv = -1.0
    for k in STAR_MULT:
        kv = float(k)
        if kv <= f + 1e-6 and kv > bestv:
            bestv, best = kv, k
    return best


def star_mult(star):
    return STAR_MULT.get(_star_key(star), 1.0)


def _lvl_factor(level):
    try:
        lv = int(level)
    except (TypeError, ValueError):
        lv = 1
    return max(0, lv - 1)


def compute_base_stats(base, star, level):
    """Atributos finais SEM equip/pet/suit/leader — so a conta fixa base do personagem.

    base  = dict de stats do catalogo (characters_catalog.json -> entry['stats'])
    star  = valor de estrela (string/num; ex "5.1"); None => usa como 2*
    level = nivel inteiro (>=1)
    Retorna dict com as mesmas chaves do catalogo + damageReduction.
    """
    base = base or {}
    lf = _lvl_factor(level)
    sm = star_mult(star)
    out = {}

    # --- stats multiplicados pela estrela (floor) ---
    for k in STAR_SCALED:
        b = float(base.get(k, 0) or 0)
        out[k] = int(math.floor(b * (1.0 + GROWTH[k] * lf) * sm))

    # --- stats de chance (sem estrela, com teto; aproximado do binario) ---
    crit = float(base.get("criticalChance", 0) or 0)
    out["criticalChance"] = crit + min(max(0.02 * lf, 0.0), 0.5)
    dur = float(base.get("durabilityChance", 0) or 0)
    out["durabilityChance"] = dur + min(max(0.02 * lf, 0.0), 0.1)
    out["evasionChance"] = float(base.get("evasionChance", 0) or 0)
    out["precisionChance"] = float(base.get("precisionChance", 0) or 0)

    # --- diretos (crescem via pet/equip, nao por nivel) ---
    out["criticalDamage"] = float(base.get("criticalDamage", 1.7) or 1.7)
    out["speed"] = float(base.get("speed", 1) or 1)
    out["cured"] = float(base.get("cured", 0) or 0)
    out["damageReduction"] = 0
    return out


# chaves que o cliente espera em 'stats'/'finalStats' (CharacterStats)
STAT_KEYS = ("hp", "attack", "defense", "speed", "armor", "armorBreak",
             "criticalChance", "criticalDamage", "durabilityChance",
             "evasionChance", "precisionChance", "cured")


def as_character_stats(d):
    """Projeta o dict de compute_base_stats no shape CharacterStats do cliente."""
    out = {k: d.get(k, 0) for k in STAT_KEYS}
    out["damageReduction"] = d.get("damageReduction", 0)
    return out
