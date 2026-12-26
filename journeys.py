"""journeys/* (campanha/modo historia). journeys/config servido do campaignconfig real
extraido (data/journeys_config.json: 33 jornadas, 300 missoes). progress/ranking minimos.
Registrado ANTES do autostub."""
import json
from pathlib import Path
from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/journeys")
DATA = Path(__file__).parent / "data"


def _journeys():
    p = DATA / "journeys_config.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def _boss_enemies():
    p = DATA / "boss_enemies.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _claim_journeys():
    """Jornadas keyed pelo bossClaimName p/ o JourneyEnemyTeamBuilder.
    ConstruirAsync(claimName) -> EncontrarJornada casa Id/Name == claimName;
    cada wave vira um stage (JourneyStageDto) com Enemies (JourneyStageEnemyDto)."""
    out = []
    for claim, info in _boss_enemies().items():
        if claim.startswith("_"):
            continue
        name = info.get("name") or claim
        stages = []
        for wi, wave in enumerate(info.get("waves", []), start=1):
            stages.append({
                "id": f"{claim}#w{wi}", "name": name, "journeyName": claim,
                "difficulty": int(info.get("difficulty", 1)), "stageNumber": wi,
                "energyCost": 0, "rewards": [], "level": int(info.get("level", 1)),
                "powerModifier": float(info.get("powerModifier", 1.0)),
                "enemies": [
                    {"characterId": str(e["characterId"]),
                     "star": float(e.get("star", 1.0)), "slot": int(e.get("slot", i))}
                    for i, e in enumerate(wave)
                ],
            })
        out.append({
            "id": claim, "name": claim, "journeyName": claim, "groupId": "",
            "vipExclusive": False, "energyCost": 0, "maxDailyAttempts": 0,
            "expReward": 0, "minSilverReward": 0, "maxSilverReward": 0,
            "stages": stages, "rewards": [], "rewardsElite": []})
    return out


def _config_completo():
    p = DATA / "journeys_config_completo.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# O cliente desserializa enemies[].slot e stages[].level como System.Int32 NAO-nulavel:
# um unico slot/level null (ou ausente) quebra TODA a desserializacao de journeys/config,
# a home nao carrega e o jogo mostra "Nao foi possivel carregar os recursos necessarios".
# Garantimos ints validos, preenchendo slots faltantes com a formacao escalonada (boss->4).
_SLOT_FILL_ORDER = [4, 0, 2, 3, 5, 1]


def _fill_stage_slots(enemies):
    if not enemies:
        return
    if all(e.get("slot") is not None for e in enemies):
        for e in enemies:
            e["slot"] = int(e["slot"])
        return
    used = {int(e["slot"]) for e in enemies if e.get("slot") is not None}
    if not used:                                   # nenhum slot definido: formacao staggered
        from collections import Counter
        cnt = Counter(str(e.get("characterId")) for e in enemies)
        boss = sorted(range(len(enemies)),
                      key=lambda i: (cnt[str(enemies[i].get("characterId"))],
                                     -float(enemies[i].get("star") or 0), -i))[0]
        enemies[boss]["slot"] = 4
        used = {4}
        prio = [0, 2, 3, 5, 1]; pi = 0
        for e in enemies:
            if e.get("slot") is None:
                while pi < len(prio) and prio[pi] in used:
                    pi += 1
                e["slot"] = prio[pi] if pi < len(prio) else 6
                used.add(e["slot"]); pi += 1
    else:                                          # misto: preenche nulls com slots livres
        free = [s for s in _SLOT_FILL_ORDER if s not in used]; fi = 0
        for e in enemies:
            if e.get("slot") is None:
                e["slot"] = free[fi] if fi < len(free) else 6
                used.add(e["slot"]); fi += 1
    for i, e in enumerate(enemies):                # seguranca final: nunca None
        e["slot"] = int(e["slot"]) if e.get("slot") is not None else i


def _sanitize_config(cc):
    for j in cc.get("journeys", []) or []:
        stages = j.get("stages", []) or []
        jlvl = next((s.get("level") for s in stages if s.get("level") is not None), 1)
        for s in stages:
            s["level"] = int(s["level"]) if s.get("level") is not None else int(jlvl)
            _fill_stage_slots(s.get("enemies") or [])
    return cc


@router.get("/config")                 # JourneyConfigResponse
def config():
    # config OFICIAL completo (341 jornadas com expReward/silver reais + stages/enemies).
    # Shape medido na captura; antes eu servia 33 jornadas com expReward=0 e campos inventados.
    cc = _config_completo()
    if cc and cc.get("journeys"):
        return _sanitize_config(cc)
    return {"success": True, "journeys": _journeys() + _claim_journeys(), "error": None}


def _progress_payload(u):
    """JourneyProgressResponse a partir do progresso salvo na conta."""
    jp = (u or {}).get("journeyProgress") or {}
    return {"success": True, "error": None,
            "progress": jp.get("progress", {}), "stageRanks": jp.get("stageRanks", {})}


@router.get("/progress")               # JourneyProgressResponse
def progress(request: Request):
    from main import load, find_user
    db = load()
    u = find_user(db, request)
    if u is None:
        return {"success": True, "error": None, "progress": {}, "stageRanks": {}}
    return _progress_payload(u)


@router.post("/progress")              # ReportJourneyProgressRequest -> JourneyProgressResponse
async def report_progress(request: Request):
    from main import load, save, find_user
    try:
        body = await request.json()
    except Exception:
        body = {}
    boss_id = str((body or {}).get("bossId") or "")
    difficulty = int((body or {}).get("difficulty") or 1)
    db = load()
    u = find_user(db, request)
    if u is None or not boss_id:
        return {"success": True, "error": None, "progress": {}, "stageRanks": {}}
    jp = u.setdefault("journeyProgress", {})
    prog = jp.setdefault("progress", {})
    ranks = jp.setdefault("stageRanks", {})
    # maxDifficulty = maior dificuldade limpa nesse boss
    entry = prog.setdefault(boss_id, {"maxDifficulty": 0, "rewards": {}})
    entry["maxDifficulty"] = max(int(entry.get("maxDifficulty", 0)), difficulty)
    # rank por (boss, dificuldade); o POST nao traz rank -> grava "S" (aproximado,
    # mesma ressalva do rank na batalha); mantem o melhor rank ja gravado.
    boss_ranks = ranks.setdefault(boss_id, {})
    prev = boss_ranks.get(str(difficulty))
    if not prev or _rank_order("S") >= _rank_order(prev.get("rank", "D")):
        boss_ranks[str(difficulty)] = {"rank": "S", "rounds": int(prev.get("rounds", 0)) if prev else 0}
    save(db)
    return _progress_payload(u)


_RANK_ORDER = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}


def _rank_order(r):
    return _RANK_ORDER.get(str(r).upper(), 0)


@router.get("/ranking")                # JourneyRankingResponse
def ranking(request: Request):
    return {"success": True, "error": None, "rankings": [], "myRank": None}


# ---- journeys/raid (sweep: Reino Fantasma e jornadas) MEDIDO parte9 ----
# BossData_CureEasy -> item 12 x130 (MEDIDO). Exige vencer a jornada em batalha antes.
# Outras jornadas: concede item 12 com amount sinalizado (so CureEasy foi capturado).
_RAID_REWARDS = {"BossData_CureEasy": [{"itemId": "12", "amount": 130}]}


@router.post("/raid")                       # RaidJourneyAsync {journeyName, panelId, txnId}
async def journeys_raid(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    jn = body.get("journeyName")
    panel = body.get("panelId")
    details = []
    if not isinstance(jn, str) or not jn:
        details.append({"code": "invalid_type", "expected": "string", "received": "undefined",
                        "path": ["journeyName"], "message": "Required"})
    if panel in (None, ""):
        details.append({"code": "custom", "message": "panelId inválido.", "path": ["panelId"]})
    if details:
        return {"success": False, "error": "Validation failed", "details": details}
    db = load()
    from main import find_user
    u = find_user(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    # a jornada "Reino Fantasma" (label) nao e o nome de catalogo; o cliente manda BossData_Cure*
    import battles
    if jn not in battles._JO_BY_NAME:
        return {"success": False, "error": "Jornada não encontrada no catálogo."}
    if jn not in (u.get("beatenJourneys") or []):
        return {"success": False, "error": "Raid bloqueado: vença esta jornada em batalha primeiro."}
    reward = _RAID_REWARDS.get(jn)
    flagged = reward is None
    if flagged:
        reward = [{"itemId": "12", "amount": 130}]       # sinalizado: so CureEasy medido
    bag = u.setdefault("bag", {})
    out = []
    for r in reward:
        bag[str(r["itemId"])] = int(bag.get(str(r["itemId"]), 0)) + int(r["amount"])
        out.append({"type": "item", "itemId": str(r["itemId"]), "amount": int(r["amount"])})
    save(db)
    res = {"success": True, "rewards": out, "exp": 0, "baseExp": 0, "vipExp": 0, "energyCharged": 0}
    if flagged:
        res["_note"] = "reward do raid so medido p/ BossData_CureEasy (item12x130); demais jornadas usam esse valor, sinalizado"
    return res
