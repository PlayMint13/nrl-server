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
    # 3.3.2: o sistema "Spirits" e o antigo "Bijuu" renomeado. O catalogo real
    # capturado (bijuus_catalog.json) ja esta no shape exato de SpiritCatalogEntry
    # (id, name, mainAttribute, baseStar, levelMax, path, stats{...}, fury{...},
    #  attackSkillId, absorbAtk). O cliente REJEITA catalogo vazio
    # ("[SpiritsCatalog] Falha ao carregar catalogo: resposta vazia"), entao
    # servimos o catalogo real nao-vazio. Preferencia: spirits_catalog.json, senao bijuus.
    for fname in ("spirits_catalog.json", "bijuus_catalog.json"):
        p = DATA / fname
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, list):
            return d
        if isinstance(d, dict):
            for k in ("spirits", "bijuus", "data", "catalog", "entries"):
                if isinstance(d.get(k), list):
                    return d[k]
    return []


@router.get("/api/spirits")
def spirits_catalog():
    # ARRAY PURO — o cliente faz GetAllAsync() -> List<SpiritCatalogEntry>
    return _load_catalog()


@router.get("/api/spirits/user")
def spirits_user():
    # UserSpiritsResponse — conta nova nao tem spirits
    return {"success": True, "spirits": []}
