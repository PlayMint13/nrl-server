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


@router.get("/config")                 # JourneyConfigResponse
def config():
    # config OFICIAL completo (341 jornadas com expReward/silver reais + stages/enemies).
    # Shape medido na captura; antes eu servia 33 jornadas com expReward=0 e campos inventados.
    cc = _config_completo()
    if cc and cc.get("journeys"):
        return cc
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
