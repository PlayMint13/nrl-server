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


@router.get("/config")                 # JourneyConfigResponse
def config():
    return {"success": True, "journeys": _journeys(), "error": None}


@router.get("/progress")               # JourneyProgressResponse
def progress(request: Request):
    # sem progresso ainda: tudo liberado a partir do inicio; dicts vazios
    return {"success": True, "error": None, "progress": {}, "stageRanks": {}}


@router.get("/ranking")                # JourneyRankingResponse
def ranking(request: Request):
    return {"success": True, "error": None, "rankings": [], "myRank": None}
