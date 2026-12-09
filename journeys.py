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


@router.get("/config")                 # JourneyConfigResponse
def config():
    # UI usa as jornadas-capitulo (journeys_config); o builder de inimigos
    # acha as jornadas-claim (boss_enemies) pelo mesmo endpoint, por Id/Name.
    return {"success": True, "journeys": _journeys() + _claim_journeys(), "error": None}


@router.get("/progress")               # JourneyProgressResponse
def progress(request: Request):
    # sem progresso ainda: tudo liberado a partir do inicio; dicts vazios
    return {"success": True, "error": None, "progress": {}, "stageRanks": {}}


@router.get("/ranking")                # JourneyRankingResponse
def ranking(request: Request):
    return {"success": True, "error": None, "rankings": [], "myRank": None}
