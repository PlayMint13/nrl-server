"""experience/process — processa o EXP ganho na batalha e sobe o nivel do jogador.

Endpoint MEDIDO no cliente (ExperienceApi.ProcessarAsync -> POST "experience/process"):
  request:  ProcessarExperienciaRequest { expGanha: int }
  response: ExperienceProcessResponse  { success, nivel, exp, nivelUp, maxLevel,
                                         rewards:{gold,silver,energy}, error }

Estava FALTANDO no servidor (caia no autostub) -> por isso o nivel nao subia na tela
de vitoria. A curva do jogador foi medida nas telas do jogo original:
  EXP para subir do nivel L para L+1 = 113 * L   (L1->2 = 113, L2->3 = 226)
  => total acumulado para ALCANCAR o nivel L = 113 * (L-1) * L / 2
APROXIMACAO: a curva vem de 2 pontos observados (niveis 1 e 2); o fator 113 e o padrao
linear podem nao valer em niveis altos. rewards (gold/silver/energy por level-up) nao
estao nos dados do cliente -> retornamos 0 ate medir os valores reais.
"""
from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/experience")

_EXP_FACTOR = 113  # req(L) = 113 * L


def _cumulative_to_reach(level):
    """EXP total necessario para alcancar `level` partindo do nivel 1."""
    return _EXP_FACTOR * (level - 1) * level // 2


def _level_from_total_exp(total):
    level = 1
    while total >= _cumulative_to_reach(level + 1) and level < 999:
        level += 1
    return level


@router.post("/process")  # ExperienceProcessResponse
async def process(request: Request):
    from main import load, save, find_user
    try:
        body = await request.json()
    except Exception:
        body = {}
    exp_ganha = int((body or {}).get("expGanha") or 0)
    db = load()
    u = find_user(db, request)
    if u is None:
        return {"success": False, "nivel": 1, "exp": 0, "nivelUp": False, "maxLevel": False,
                "rewards": {"gold": 0, "silver": 0, "energy": 0}, "error": "USER_NOT_FOUND"}
    old_level = int(u.get("nivel") or 1)
    u["exp"] = int(u.get("exp") or 0) + max(0, exp_ganha)
    new_level = _level_from_total_exp(u["exp"])
    u["nivel"] = new_level
    save(db)
    return {"success": True, "nivel": new_level, "exp": u["exp"],
            "nivelUp": new_level > old_level, "maxLevel": False,
            "rewards": {"gold": 0, "silver": 0, "energy": 0}, "error": None}
