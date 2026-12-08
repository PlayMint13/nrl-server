"""Handler forjado de batalha (TENTATIVA / tutorial): monta um BattleDto de VITORIA
a partir dos times que o cliente envia em battles/start. NAO e um motor real — e um
replay minimo (1 fase, 1 rodada) onde os players matam os inimigos. Confianca baixa:
o cliente pode rejeitar o replay. Campos/valores derivados dos DTOs e literais medidos
(result=WIN, status=COMPLETED, lados PLAYER/ENEMY)."""
import uuid, time
from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/battles")


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())


def _player_state(c, idx):
    return {
        "battleCardId": f"p{idx}", "characterUid": c.get("characterUid") or f"p{idx}",
        "catalogId": c.get("catalogId") or "", "skinId": None, "slot": c.get("slot", idx),
        "hp": 100000.0, "maxHp": 100000.0, "chakra": 100.0, "speed": 100.0 + idx,
        "attack": 99999.0, "defense": 9999.0, "armor": 0.0, "armorBreak": 0.0,
        "criticalChance": 0.0, "criticalMultiplier": 1.5, "evasion": 0.0, "precision": 1.0,
        "durability": 0.0, "damageReduction": 0.0, "alive": True, "star": 1.0, "level": 1, "effects": []}


def _enemy_state(e, idx, alive):
    hp = float(e.get("maxHp") or e.get("hp") or 1000)
    return {
        "battleCardId": e.get("battleCardId") or f"e{idx}", "characterUid": "",
        "catalogId": e.get("catalogId") or "", "skinId": None, "slot": e.get("slot", idx),
        "hp": hp if alive else 0.0, "maxHp": hp, "chakra": float(e.get("chakra") or 0),
        "speed": float(e.get("speed") or 50), "attack": float(e.get("attack") or 0),
        "defense": float(e.get("defense") or 0), "armor": float(e.get("armor") or 0),
        "armorBreak": float(e.get("armorBreak") or 0), "criticalChance": float(e.get("criticalChance") or 0),
        "criticalMultiplier": float(e.get("criticalMultiplier") or 1.5), "evasion": float(e.get("evasion") or 0),
        "precision": float(e.get("precision") or 1), "durability": float(e.get("durability") or 0),
        "damageReduction": float(e.get("damageReduction") or 0), "alive": alive, "star": float(e.get("star") or 1),
        "level": 1, "effects": []}


def _snapshot(players, enemies, enemies_alive):
    return {
        "playerTeam": [_player_state(c, i) for i, c in enumerate(players)],
        "enemyTeam": [_enemy_state(e, i, enemies_alive) for i, e in enumerate(enemies)],
        "playerBijuu": None, "enemyBijuu": None}


def forge_win(body):
    players = body.get("playerTeam") or []
    enemies = body.get("enemyTeam") or []
    max_rounds = int(body.get("maxRounds") or 30)
    bid = str(uuid.uuid4())
    start = _snapshot(players, enemies, True)
    end = _snapshot(players, enemies, False)
    # 1 rodada: cada player bate num inimigo, matando
    actions = []
    for i, p in enumerate(players):
        tgt = enemies[i % len(enemies)] if enemies else None
        if not tgt:
            break
        dmg = float(tgt.get("maxHp") or tgt.get("hp") or 1000)
        actions.append({
            "order": i, "actionId": f"a{i}", "logType": "damage",
            "actorBattleCardId": f"p{i}", "actorSide": "PLAYER", "skillId": "", "skillType": "Normal",
            "targets": [{"targetBattleCardId": tgt.get("battleCardId") or f"e{i % len(enemies)}",
                         "targetSide": "ENEMY", "damage": dmg, "heal": 0.0, "healRolled": 0.0,
                         "isCritical": False, "isMiss": False, "appliedEffects": [],
                         "resultState": {"hp": 0.0, "chakra": 0.0, "alive": False, "effects": []},
                         "renown": 0}],
            "animationHints": {"impactLevel": "normal", "element": "", "vfxKey": "", "sfxKey": "",
                               "extraTurnDuration": 0.0},
            "bijuuFuryAfter": 0.0, "playerBijuuFuryAfter": 0.0, "enemyBijuuFuryAfter": 0.0,
            "isSpecial": False, "isConfused": False})
    rounds = [{"roundNumber": 1, "startSnapshot": start, "actions": actions, "endSnapshot": end}]
    stats = {"byBattleCard": [], "totals": {
        "damageDoneByPlayer": 0, "damageDoneByEnemy": 0, "healingDoneByPlayer": 0, "healingDoneByEnemy": 0,
        "buffsAppliedByPlayer": 0, "buffsAppliedByEnemy": 0, "debuffsAppliedByPlayer": 0, "debuffsAppliedByEnemy": 0}}
    phase_id = f"{bid}-ph1"
    phase = {"battlePhaseId": phase_id, "phaseNumber": 1, "status": "COMPLETED", "maxRounds": max_rounds,
             "initialSnapshot": start, "rounds": rounds, "finalSnapshot": end, "phaseStats": stats, "result": "WIN"}
    battle = {"battleId": bid, "ownerUserId": "", "battleType": body.get("battleType") or "JOURNEY",
              "targetId": body.get("targetId") or "", "status": "COMPLETED", "currentPhaseId": phase_id,
              "nextPhaseId": None, "result": "WIN", "replayVisibility": "PRIVATE", "createdAt": _now_iso(),
              "lastUpdatedAt": _now_iso(), "expiresAt": None, "opponentUserId": body.get("opponentUserId") or "",
              "serverId": body.get("serverId") or "local-1", "reviveSilverCost": 0, "isElite": bool(body.get("isElite")),
              "totalWaves": int(body.get("totalWaves") or 1), "currentWaveIndex": 0,
              "rewardBank": {"journeyName": body.get("journeyName")}, "lockedTeamSnapshot": start,
              "currentSnapshot": end, "battleStats": stats}
    return {"success": True, "error": None, "code": None, "battle": battle, "phase": phase,
            "rankedReward": None, "journeyRewardWave": None, "journeyCompletion": None,
            "journeyStageRank": None, "journeyRewardsAccumulated": None, "energyBalance": None,
            "eliteAttemptsUsed": None, "towerOutcome": None}


@router.post("/start")
async def start(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    return forge_win(body if isinstance(body, dict) else {})


@router.get("/active")
def active():
    # sem batalha ativa -> cliente comeca nova
    return {"success": True, "error": None, "battle": None, "phase": None,
            "journeyRewardWave": None, "journeyRewardsAccumulated": None}
