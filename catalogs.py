"""Catalogos com >=1 entrada valida (nao-vazios). O cliente faz loop de 'Falha ao
carregar dados' quando um catalogo (GetCatalogAsync) vem vazio; aqui garantimos 1
entrada default pra cada. Dados sao PLACEHOLDER (nao reais). characters NAO entra
aqui (tem catalogo real em characters.py). Registrado ANTES do autostub."""
import re
from fastapi import APIRouter
from autostub import default_for, CAT

router = APIRouter(prefix="/api")
_LIST = re.compile(r'^(List|IList|IEnumerable)<(.+)>$')


def _entry(dto):
    e = default_for(dto)
    if isinstance(e, dict):
        if "id" in e and not e.get("id"):
            e["id"] = "1"
        if "name" in e and not e.get("name"):
            e["name"] = "Default"
    return e


def nonempty(return_type):
    """Monta uma resposta de catalogo com 1 entrada: bare List<X> -> [X];
    objeto com campo List<Y> -> objeto com esse campo = [Y]."""
    inner = re.sub(r'^Task<(.*)>$', r'\1', (return_type or "").strip())
    m = _LIST.match(inner)
    if m:
        return [_entry(m.group(2))]
    obj = default_for(inner)
    if isinstance(obj, dict):
        base = inner.split("<")[0].split(".")[-1]
        for (ftype, fname, _f) in CAT.get(base, {}).get("fields", []):
            lm = _LIST.match((ftype or "").strip())
            if lm:
                obj[fname] = [_entry(lm.group(2))]
        obj.setdefault("success", True)
        obj.setdefault("error", None)
    return obj


# path exato -> tipo de retorno (do route_map). characters fica de fora (real).
_CATALOGS = {
    "/pets": "Task<List<PetCatalogEntry>>",
    "/equipments": "Task<List<EquipmentCatalogEntry>>",
    "/bijuus": "Task<List<BijuuCatalogEntry>>",
    "/bag/items-catalog": "Task<GetItemsCatalogResponse>",
    "/milestones/catalog": "Task<GetMilestonesCatalogResponse>",
    "/leader-skill/catalog": "Task<LeaderSkillCatalogResponse>",
}


def _make(rt):
    def handler():
        return nonempty(rt)
    return handler


for _path, _rt in _CATALOGS.items():
    router.add_api_route(_path, _make(_rt), methods=["GET"])
