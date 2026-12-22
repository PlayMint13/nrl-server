# nrl-server — patch 3.3.2 (22/12/2026)

Base: captura oficial do tutorial 3.3.2 (`NinjaReturnLegends_tutorial_capture.zip`),
`typedump.json` / `il2cpp_complete.json` do 3.3.2 e disasm do `libil2cpp.so`
(sha256 `485551bf...14e8f`). Nada inventado: valores abaixo têm endereço ou captura.

## Arquivos alterados (5)

### `equipment.py`
- `_CHAR_STARS`: tabela completa `StarUtils.characterStars` (.cctor @0x268b180) com
  `(maxLevel, powerBonus, silverPriceForNextEvolution)` por tier; 6★ = 40000.
  `_EQUIP_MAXLEVEL` passa a derivar da mesma tabela.
- `_tier_key`: agora aceita qualquer fração (`4.2 -> "4+2"`), antes só tratava `+1`;
  duplicata no fim do arquivo removida.
- `_star_value`, `_sell_value` (`CalcularValorVenda` @0x28cfbdc:
  `nivel*300 + values.silver + floor(powerBonus*250.0)`), `_to_attr_set`,
  `_add_attr_sets` (conversão para `CharacterAttributeSetResponse` tipo 63).
- `_char_state` reescrito para o `CharacterStateResponse` 3.3.2 completo (tipo 58):
  `uid,id,name,level,totalExp,expCurrentLevel,expToNextLevel,maxLevelForStar,
  stars{value,visual,powerBonus,silverPriceForNextEvolution},team{equipedSlot},
  flags{isLocked,isReadyToEvolve},attributes{base,equipment,runes,pet,guildLab,final},
  progression{combatPower,sellValue,weightByStar},equipment[],pet`.
  - `exp`/`totalExp` = exp TOTAL CUMULATIVO (`Personagem..ctor(dto)` @0x28cf344 chama
    `ExpSystem.SetExp` @0x4004ef4).
  - `expCurrentLevel = totalExp - total(nível)`, `expToNextLevel` = curva do
    equipamento (0 no cap do tier).
  - `stars.visual` = tier visual (`"4+2"`); `value` = float.
  - `attributes.final` = base + equipment + runes + pet + guildLab; `damageReduction`
    e `cured` = 0.0 (Nullable não-nulo); `runes` soma `_RUNES` mapeada
    (`Armor→armor`, `Critico→criticalChance`, `Tenacidade→durability`,
    `Evasao→evasion`, `Hp→hp`, `Precisao→precision`, `Penetracao→armorBreak`).
  - `progression.sellValue` medido; `combatPower`/`weightByStar` = 0 (sem fórmula).
  - `team.equipedSlot` = slot real ou null (Nullable<int>).
  - `equipment`: lista `CharacterEquipmentResponse` dos 3 equipamentos equipados.
  - Removidos `skillLevels`, `suit`, `affinity` (não existem no DTO 3.3.2).
- `_char_state_min` removido (não era usado).
- `_equip_dto`: `star` normalizado para tier visual (o cliente passa `star` por
  `StarVisualConverter.FromVisual` @0x26ecbe4 em `CriarPersonagemFromApi` @0x2b93340).

### `characters.py`
- `grant`: novo personagem nasce com `expCum: True` (marcador de exp cumulativo).
- `official_char_entry`: `character.estrelas` e `equipments[].star` em formato visual
  (`_tier_key`); `exp` cumulativo.
- `_tier_key`: aceita string visual (`"4+2"`) sem quebrar.
- `_user_character(ch, user)`: devolve `equipments` = `UserEquipmentResponse` dos
  equipamentos de `ch["equip"]` (via `equipment._equip_dto`), `progression.sellValue`
  medido, `character.estrelas` visual, `character.exp` cumulativo; `baseStar` int.
  `team_all` passa `u` para `_user_character`.
- `_char_exp_to_next`: agora usa a curva medida (`equipment._equip_exp_for_level`).
- `_sacrifice_exp`: `Personagem.get_ExpConsumiveis` @0x28ce338
  (`int(values.exp * (1 + 0.1*(nivel-1)) * powerBonus)`).
- `exp_add` reescrito:
  - ramifica por `items[].type` (`CharacterExpItemType`: `FOOD` | `CHARACTER`);
  - `CHARACTER`: `itemId` = UID de personagem sacrificado; valida existência, não ser
    o alvo, não bloqueado, sem UID duplicado; remove via `_remove_sacrificed`
    (equipamentos removidos, runas devolvidas, formação limpa);
  - `FOOD`: `expValue` da bag; bag só é consumida depois de validar todos os itens;
  - `ch["exp"]` = exp total cumulativo, teto no `maxLevelForStar` do tier, nível via
    `_equipment_level_for_exp(total, max_level)`;
  - custo 100 prata/nível (limitado ao prata disponível);
  - `expAdded` = exp efetivamente aplicado (clampado no cap);
  - `removedEquipmentIds` / `returnedRunes` reais;
  - `character` = `CharacterStateResponse` completo (não mais `null`);
  - erros: `USER_NOT_FOUND`, `CHARACTER_NOT_FOUND`, `INVALID_SACRIFICE`,
    `CHARACTER_LOCKED`.
- `star_upgrade`: devolve `character` = `CharacterStateResponse` completo.
- `base_info`: `estrelas` visual e `exp` cumulativo.
- `sell`: remove equipamentos/runas via `_remove_sacrificed` e preenche
  `removedEquipmentIds`/`returnedRunes` (antes descartava equipamentos).

### `home.py`
- `_team_char_entry(ch, user)`: `estrelas` = tier visual (obrigatório:
  `StarVisualConverter.FromVisual`), `exp` cumulativo, `equipments` =
  `TeamEquipmentEntry` montados de `ch["equip"]` + `user["equipments"]` (com runas
  `TeamRuneEntry`), `star` do equipamento em formato visual, `petUID` do char.
- `team_get`: passa `u` para `_team_char_entry`; `spirit: None` mantido (TeamResponse
  3.3.2 tem `spirit: TeamSpiritEntry`).
- `POST /api/team/slots`: agora lê `{slots:[{uid,equipedSlot}]}`, persiste no
  personagem (limpa slots anteriores, valida posse), devolve
  `SaveSlotsResponse {success,error,used,cap:5,level:1}` (antes era stub zerado).
- `GET /api/unlocks`: `SystemUnlocksResponse {success:true,error:null,systems:{}}`
  (antes caía no autostub).
- `POST /api/ranking/power`: `UpdatePowerResponse {success,error,power}` ecoando o
  `power` do request (antes caía no autostub e respondia `{"success":true}`).

### `main.py`
- `_migrate_character_exp(db)` + chamada em `load()`: migração 1x para contas antigas,
  `ch["exp"] = total(nível) + exp_antigo` (teto no maxLevel do tier) e `ch["expCum"]=True`;
  idempotente. Persiste via `_db_to_origin` só quando mudou algo.

### `stats.py`
- `_star_row`: aceita estrela em formato visual (`"4+2"` → `4.2`).

## Validação local (harness com stub FastAPI + replay da sequência oficial)
- `harness_work.py`: 109 checks, 0 falhas (suíte antiga inteira).
- `test_new.py`: 113 checks, 0 falhas — shapes exatos dos DTOs 3.3.2 (comparados com
  `typedump.json`), migração de exp, exp/add FOOD e CHARACTER, star/upgrade, sell,
  runas, team/slots, unlocks, ranking/power.
- `test_replay.py`: 55 checks, 0 falhas, 5 execuções seguidas — replay da captura
  oficial: `user/create deferStarter` → `user/starter 6012` → 9 convs →
  `battles/start Mission0 diff1` → `journeys/progress` → `random-4star` →
  `atlas/sync` → `characters/team/save` → `team/slots` → `battles/start diff2` →
  `journeys/progress` → `characters/exp/add` CHARACTER → `rewards/seven-day/claim` →
  `atlas/sync` → `nickname/change` → `tutorial/flags firstTime` → `user/state` → `team`.

## NÃO MEDIDO (mantido explícito, sem inventar)
- `progression.combatPower` e `weightByStar`: 0 (sem fórmula/uso medido;
  `SetServerPower` @0x28cfb64 exige >= 1, então 0 = unset).
- Runas de chance: `amount/100` (conversão %→fração não medida; comentado no código).
- `CharacterEquipmentResponse.slot` (0/1/2 = weapon/armor/bandana) e `rarity`
  (tier visual): inferidos, cliente não lê `state.equipment` no fluxo medido.
- `POST /api/ranking/power`: shape do servidor oficial não capturado; ecoa `power`.
- `UserEquipmentResponse.attributes` inclui chave extra `cured` (inofensiva).
- `runes/unlock-slot` devolve `character` extra; `AddEquipmentExpResponse` devolve
  `ownerUID` extra (campos ausentes nos DTOs 3.3.2, ignorados pelo cliente).
- `AddCharacterExpResponse.newLevel`/`newExp`: calculados, mas o cliente lê
  `expAdded`, `character`, `silverSpent`, `currentSilver`, `error`,
  `removedEquipmentIds`, `returnedRunes` (`<ExecutarEvolucao>d__63.MoveNext` @0x299896c).
- `sell`/`sell/preview`: crédito de prata continua `values.silver` do catálogo
  (fluxo de venda não capturado).

## Aplicar
1. Backup do `db.json` do deploy (a migração de exp roda 1x no primeiro `load()`).
2. Descompactar este ZIP sobre o repo `nrl-server/` (os 5 `.py` substituem os atuais).
3. Deploy manual no Render (auto-deploy desligado).

Arquivos extras neste ZIP:
- `patch-3.3.2.diff` — diff unificado contra `nrl-server-backup-20261222_0220.zip`.
- `PATCH_NOTES_3.3.2.md` — este arquivo.
