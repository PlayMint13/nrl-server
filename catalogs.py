"""Catalogos com >=1 entrada (nao-vazios). O cliente faz loop de 'Falha ao carregar
dados' quando um catalogo (GetCatalogAsync) vem vazio; aqui garantimos conteudo.

Para cada catalogo: se existir data/<arquivo>.json com entradas REAIS, serve ele;
senao serve 1 entrada 'Default' placeholder (so pra destravar). Assim, conforme dados
reais sao extraidos e salvos em data/, entram automaticamente.

characters NAO entra aqui (catalogo real em characters.py). Registrado ANTES do autostub."""
import re, json
from pathlib import Path
from fastapi import APIRouter
from autostub import default_for, CAT

router = APIRouter(prefix="/api")
DATA = Path(__file__).parent / "data"
_LIST = re.compile(r'^(List|IList|IEnumerable)<(.+)>$')


def _entry(dto):
    e = default_for(dto)
    if isinstance(e, dict):
        if "id" in e and not e.get("id"):
            e["id"] = "1"
        if "name" in e and not e.get("name"):
            e["name"] = "Default"
    return e


def _load(datafile):
    """Carrega lista de entradas reais do arquivo, ou None se nao existir/vazio."""
    if not datafile:
        return None
    p = DATA / datafile
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text())
    except Exception:
        return None
    return d if isinstance(d, list) and d else None


def build(return_type, entry_type, datafile, list_field):
    """Lista (real ou [placeholder]) embrulhada no formato de retorno certo."""
    entries = _load(datafile) or [_entry(entry_type)]
    inner = re.sub(r'^Task<(.*)>$', r'\1', (return_type or "").strip())
    if _LIST.match(inner):                      # retorno é List<X> puro
        return entries
    obj = default_for(inner)                    # retorno é objeto com campo de lista
    if isinstance(obj, dict):
        if list_field:
            obj[list_field] = entries
        obj.setdefault("success", True)
        obj.setdefault("error", None)
    return obj


# path exato -> (return_type, entry_type, data_file, campo_lista_se_objeto)
_CATALOGS = {
    "/pets":                ("Task<List<PetCatalogEntry>>",        "PetCatalogEntry",        "pets_catalog.json",        None),
    "/equipments":          ("Task<List<EquipmentCatalogEntry>>",  "EquipmentCatalogEntry",  "equipments_catalog.json",  None),
    "/bijuus":              ("Task<List<BijuuCatalogEntry>>",      "BijuuCatalogEntry",      "bijuus_catalog.json",      None),
    "/bag/items-catalog":   ("Task<GetItemsCatalogResponse>",      "CatalogItemDto",         "items_catalog.json",       "items"),
    "/milestones/catalog":  ("Task<GetMilestonesCatalogResponse>", "MilestoneEntry",         "milestones_catalog.json",  "milestones"),
    "/leader-skill/catalog":("Task<LeaderSkillCatalogResponse>",   "LeaderSkillCatalogEntry","leaderskill_catalog.json", "skills"),
}


def _make(rt, et, df, lf):
    def handler():
        return build(rt, et, df, lf)
    return handler


for _path, (_rt, _et, _df, _lf) in _CATALOGS.items():
    router.add_api_route(_path, _make(_rt, _et, _df, _lf), methods=["GET"])
