"""Catálogos/configs GLOBAIS servidos VERBATIM das respostas oficiais capturadas
(pasta data/official/). São dados globais (não dependem de conta), então servir a
resposta real do servidor oficial é fiel. Endpoints confirmados no RELATORIO oficial.

NÃO colocar aqui respostas que dependem de conta (saldo, time, progresso) nem dinâmicas
(server/time) — essas têm handlers próprios.
"""
import json
from pathlib import Path
from fastapi import APIRouter

router = APIRouter()
DATA = Path(__file__).parent / "data" / "official"

# endpoint GET  ->  arquivo oficial (data/official/)
_ROUTES = {
    "/api/equipments": "equipments_catalog.json",                       # catálogo de equipamentos
    "/api/pets": "pets_catalogo_completo.json",                         # catálogo de pets
    "/api/leader-skill/catalog": "leader_skill_catalog.json",          # leader skills
    "/api/characters/stat-rules": "characters_stat_rules.json",        # regras de atributo por estrela
    "/api/characters/paths": "characters_paths.json",                  # caminho de obtenção
    "/api/characters/skill/requirements": "characters_skill_requirements.json",
    "/api/characters/likes/counts": "characters_likes_counts.json",    # curtidas por personagem
    "/api/store/trade/current": "store_trade_current.json",            # evento de troca atual
    "/api/items/catalog": "bag_items_catalog.json",                    # catálogo de itens (442)
    "/api/leadership/config": "leadership_config.json",                # cap de liderança por nível (capBase=80, capPerLevel=1) + custo por estrela
    # /api/rewards/seven-day/config: agora DINAMICO em rewards.py (currentDay/isCollectedToday por usuario)
    "/api/rewards/mensal-checkin/config": "rewards_mensal_checkin_config.json",  # check-in mensal
    "/api/rewards/survival/config": "rewards_survival_config.json",    # recompensas do survival
    "/api/runtime-config/client": "runtime_config_client.json",        # config de runtime do cliente (textos, flags)
}

# cache em memória (dados globais imutáveis)
_CACHE = {}


def _load(fname):
    if fname not in _CACHE:
        try:
            _CACHE[fname] = json.loads((DATA / fname).read_text(encoding="utf-8"))
        except Exception:
            _CACHE[fname] = {"success": True}
    return _CACHE[fname]


def _make_handler(fname):
    async def handler():
        return _load(fname)
    return handler


for _path, _file in _ROUTES.items():
    router.add_api_route(_path, _make_handler(_file), methods=["GET"])
