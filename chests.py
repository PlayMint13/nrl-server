"""ChestApi.GetPreviewAsync(chestId) -> GET /api/chests/{chestId} -> ChestPreviewResponse.
Previews OFICIAIS (conteudo do bau: minDrops/maxDrops + rewards com peso) servidos verbatim
da captura (data/chests/<id>.json). Dado GLOBAL (igual p/ todos). A ABERTURA do bau (POST
ChestApi.Open) nao esta aqui — depende de estado por conta e nao foi confirmada."""
import json
from pathlib import Path
from fastapi import APIRouter

router = APIRouter()
DATA = Path(__file__).parent / "data" / "chests"
_CACHE = {}


@router.get("/api/chests/{chest_id}")      # ChestPreviewResponse
def chest_preview(chest_id: str):
    if chest_id not in _CACHE:
        p = DATA / f"{chest_id}.json"
        try:
            _CACHE[chest_id] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
        except Exception:
            _CACHE[chest_id] = None
    data = _CACHE.get(chest_id)
    if data is None:
        return {"success": False, "chest": None, "error": "CHEST_NOT_FOUND"}
    return data
