# spirits.py — sistema "Spirits" (novo no cliente 3.3.2; antes era "Bijuu").
# Shapes MEDIDOS do binario 3.3.2 (libil2cpp.so, Il2CppDumper):
#   SpiritApi.GetAllAsync()        GET  /api/spirits        -> List<SpiritCatalogEntry>  (ARRAY PURO, sem envelope)
#   SpiritApi.GetUserSpiritsAsync()GET  /api/spirits/user   -> UserSpiritsResponse { success:bool, spirits:[UserSpiritEntry] }
#
# SpiritCatalogEntry { id:str, name:str, mainAttribute:str, baseStar:int, levelMax:int,
#                      stats:SpiritCatalogStats, fury:SpiritCatalogFury,
#                      attackSkillId:str, absorbAtk:int, path:str }
# SpiritCatalogStats { baseAttack, armorBreak, defenseBase, armorBase, hpBase,
#                      criticoBase, durabilityBase, precisionBase, missBase }  (todos int)
# SpiritCatalogFury  { max, initial, perAttack }  (floats)
# UserSpiritEntry    { uid, id, nivel, exp, isEquiped, isLocked,
#                      warScream:[], warScreamProposal:[], absorbedSpirits:[] }
#
# IMPORTANTE: nao inventamos catalogo de spirits. Se existir data/spirits_catalog.json
# (capturado do servidor real), ele e servido como esta; senao, catalogo VAZIO [].
# Conta nova nao possui spirits -> /api/spirits/user retorna lista vazia (valor REAL).
import json
from pathlib import Path
from fastapi import APIRouter

router = APIRouter()
DATA = Path(__file__).parent / "data"


def _load_catalog():
    p = DATA / "spirits_catalog.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            # aceita tanto um array puro quanto {"spirits":[...]} ou {"data":[...]}
            if isinstance(d, list):
                return d
            if isinstance(d, dict):
                for k in ("spirits", "data", "catalog", "entries"):
                    if isinstance(d.get(k), list):
                        return d[k]
            return []
        except Exception:
            return []
    return []


@router.get("/api/spirits")
def spirits_catalog():
    # ARRAY PURO — o cliente faz GetAllAsync() -> List<SpiritCatalogEntry>
    return _load_catalog()


@router.get("/api/spirits/user")
def spirits_user():
    # UserSpiritsResponse — conta nova nao tem spirits
    return {"success": True, "spirits": []}
