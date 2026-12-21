"""ChestApi (3.3.2, shapes medidos no metadata):
  GET  /api/chests/{chestId}  -> ChestPreviewResponse (preview oficial verbatim de data/chests/)
  POST /api/chests/open       -> OpenChestResponse {success, data:[{itemId,quantity}], error, details}
       body: {chestId:string, amount:int}

ABERTURA (OpenChestResponse.data = OpenChestRewardItem[] {itemId, quantity}):
  - Consome `amount` unidades do proprio bau (itemId == chestId) da bolsa.
  - Cada bau aberto sorteia entre minDrops..maxDrops drops; cada drop sorteia uma
    entrada de `rewards` proporcional a `weight` e uma quantidade em
    [minAmount, maxAmount]. Todos esses numeros sao OFICIAIS (data/chests/*.json).
  NAO MEDIDO: se os drops de um mesmo bau sao sem reposicao (entradas nao repetem)
    nem se a quantidade e uniforme no intervalo. Aqui: sorteio independente com
    reposicao e quantidade uniforme -> marcado como ASSUMIDO.
"""
import json
import random
from pathlib import Path
from fastapi import APIRouter, Request
from common import find_user_loose, bag_count, bag_take, bag_add

router = APIRouter()
DATA = Path(__file__).parent / "data" / "chests"
_CACHE = {}


def _load_chest(chest_id):
    if chest_id not in _CACHE:
        p = DATA / f"{chest_id}.json"
        try:
            _CACHE[chest_id] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
        except Exception:
            _CACHE[chest_id] = None
    return _CACHE.get(chest_id)


@router.get("/api/chests/{chest_id}")      # ChestPreviewResponse
def chest_preview(chest_id: str):
    data = _load_chest(chest_id)
    if data is None:
        return {"success": False, "chest": None, "error": "CHEST_NOT_FOUND"}
    return data


def _draw_chest(chest, rng):
    """Sorteia o conteudo de UM bau usando os pesos/faixas oficiais do preview."""
    rewards = chest.get("rewards") or []
    if not rewards:
        return []
    min_d = int(chest.get("minDrops") or 1)
    max_d = max(min_d, int(chest.get("maxDrops") or min_d))
    drops = rng.randint(min_d, max_d)
    weights = [max(0, int(r.get("weight") or 0)) for r in rewards]
    if sum(weights) <= 0:
        weights = [1] * len(rewards)
    out = []
    for _ in range(drops):
        r = rng.choices(rewards, weights=weights, k=1)[0]
        lo = int(r.get("minAmount") or 1)
        hi = max(lo, int(r.get("maxAmount") or lo))
        qty = rng.randint(lo, hi)
        out.append((str(r.get("itemId")), qty))
    return out


def _open_fail(err):
    return {"success": False, "data": [], "error": err, "details": None}


@router.post("/api/chests/open")           # OpenChestResponse
async def chest_open(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    chest_id = str(body.get("chestId") or "")
    try:
        amount = int(body.get("amount") or 1)
    except Exception:
        amount = 0
    if not chest_id:
        return _open_fail("VALIDATION_ERROR")
    if amount < 1:
        return _open_fail("VALIDATION_ERROR")
    preview = _load_chest(chest_id)
    if preview is None or not preview.get("chest"):
        return _open_fail("CHEST_NOT_FOUND")
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _open_fail("USER_NOT_FOUND")
    if bag_count(u, chest_id) < amount:
        return _open_fail("INSUFFICIENT_ITEM")
    chest = preview["chest"]
    rng = random.Random()
    totals = {}
    for _ in range(amount):
        for iid, qty in _draw_chest(chest, rng):
            totals[iid] = totals.get(iid, 0) + qty
    # consome os baus e credita os drops
    bag_take(u, chest_id, amount)
    for iid, qty in totals.items():
        bag_add(u, iid, qty)
    save(db)
    data = [{"itemId": iid, "quantity": qty} for iid, qty in totals.items()]
    return {"success": True, "data": data, "error": None, "details": None}
