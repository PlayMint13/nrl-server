"""TESTE de hipotese: catalogos de pets/equip/itens com 1 entrada valida (nao vazia).
Se o loop de 'Falha ao carregar dados' parar, confirma que catalogo vazio era a causa.
Registrado ANTES do autostub pra ter precedencia. Dados sao placeholder (nao reais)."""
from fastapi import APIRouter
from autostub import default_for

router = APIRouter(prefix="/api")


def _entry(dto, **over):
    e = default_for(dto)
    if not isinstance(e, dict):
        e = {}
    e.update(over)
    return e


@router.get("/pets")                 # PetApi.GetCatalogAsync -> List<PetCatalogEntry>
def pets_catalog():
    return [_entry("PetCatalogEntry", id="1", name="TestPet", type="NORMAL", baseStar=1.0,
                   description="", path="")]


@router.get("/equipments")           # EquipmentApi.GetCatalogAsync -> List<EquipmentCatalogEntry>
def equipments_catalog():
    return [_entry("EquipmentCatalogEntry", id="1", name="TestEquip", type="WEAPON", baseStar=1.0)]


@router.get("/bag/items-catalog")    # ItemsCatalogApi.GetCatalogAsync -> GetItemsCatalogResponse
def items_catalog():
    return {"success": True, "items": [_entry("CatalogItemDto", id="1", name="TestItem")], "error": None}
