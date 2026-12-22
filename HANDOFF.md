# HANDOFF — nrl-server (Ninja Return Legends, servidor privado)

Atualizado 2026-12-22.

## ANIMAÇÃO DO SUSHI (reveal da carta) — RESOLVIDO E VERIFICADO NO JOGO (2026-12-22, commit 3a81d2a)
A "animação do sushi" que faltava NÃO é o item sushi (301): é a **carta do personagem Sushi (6157, 5★)**
revelada na cena cliente `[UI]NewCardGot` (passo de tutorial `newbie.card_revealed`, `TutorialCardReveal`
cardId 6157 — medido no APK v3.3.2, pacote RE do usuário). Essa carta vem de um **drop de personagem da
batalha 1-2 "Iniciando com tudo"** via `journeyCompletion.characters` (MEDIDO: oficial conta6 046 concede
um personagem na 1-2). Meu config não concedia personagem nenhum ali → sem carta pra revelar → sem animação.
FIX: adicionado `{"charactersId":"6157","amount":1,"chance":1}` aos rewards de **`BossData_Anbu[2-1]`** em
**`data/journeys_official.json`** (a batalha do sushi resolve pra esse `name`). `_roll_reward_list` separa o
drop de personagem; `_finalize_journey` concede via `charlib.grant`; o cliente revela no NewCardGot.
ARMADILHA IMPORTANTE: a batalha carrega rewards de **`journeys_official.json`** (via `_JO_BY_NAME`/
`_JO_BY_MISSION`, battles.py:62), NÃO de `journeys_config.json` (battles.py:48, só stages/inimigos) nem de
`journeys_config_completo.json` (não é carregado). Editar os dois últimos não tem efeito nos rewards.
NOTA: `animationHints` do servidor é `null` e está CORRETO — o README do RE confirma grep=0 nas capturas
oficiais; o reveal é 100% client-side, o backend só precisa conceder o personagem + emitir o skillId certo.

## TUTORIAL — 3 BUGS RESOLVIDOS E VERIFICADOS NO JOGO (2026-12-22)

Fluxo do tutorial (sorteio → arrastar carta → batalha com sushi → evoluir → claim 7 dias) testado
de ponta a ponta na build real. Os três sintomas finais foram corrigidos:

### 1. Claim de 7 dias dava "Não foi possível coletar" (itens iam pra mochila, personagem não) — commit `35f57dd`
CAUSA (cravada no logcat `[ApiClient]`): `Error converting value {null} to type 'System.Single'` em
`rewards[0].starOverride`. O campo `StarOverride` (e `maxStarsOverride`/`minSpeed`/`maxSpeed`) no
`RewardItemDto` é `float` NÃO-anulável no cliente; mandar `null` quebra a desserialização do
`ClaimRewardResponse` INTEIRO, mesmo com HTTP 200. O oficial 060 OMITE esses campos.
FIX: `common.reward_entry` agora só envia campos com valor (descarta todo `None`); nunca manda null
em value-type. Isto é a classe de bug recorrente (null em value-type) — vale pra qualquer resposta.

### 2. Dava pra coletar os 7 dias de uma vez (coleta infinita) — commit `1b32c76`
FIX: `rewards.seven_day_claim` agora gated por 1 coleta por dia real (grava `sevenDay.lastClaimDate`,
coleta o próximo dia sequencial; `ALREADY_CLAIMED_TODAY`/`ALL_CLAIMED`). GET `/api/rewards/seven-day/config`
virou DINÂMICO em `rewards.py` (currentDay = dias coletados, isCollectedToday) — removido do `static_official`.

### 3. O "arrastar a carta" do tutorial era pulado — commit `8b3b04e`
DragHint (passo 43 de `newbie.first_time`): arrasta `formation.slot_last_gained` → fila de TRÁS.
CAUSA: `characters.set_starter` punha os 3 iniciais nos slots 0,1,2 (fila da frente cheia) → a carta do
sorteio caía atrás e não havia o que arrastar. FIX: iniciais nos slots **0,1,4** (MEDIDO no oficial 027),
deixando o slot 2 da frente livre; a carta do sorteio entra na frente e o drag-pra-trás ativa.
OBS: só vale pra CONTA NOVA (set_starter roda no onboarding).

Antes destes, nesta mesma rodada: patch 3.3.2 do OpenCode aplicado (commit `7715c66`:
CharacterStateResponse completo, exp cumulativo+migração, exp/add FOOD/CHARACTER, team/slots, unlocks,
ranking/power) + fix KS no `_attributes` (equipamento: só bônus aditivos inteiros, decimais=0, medido 002).

## Contexto
- Jogo: **Ninja Return Legends** (NRL), pkg `com.QuantumGames.NinjaServidorNaruto`, Unity 6000.0.85f1 IL2CPP, **v3.3.2** (Android, device `nrl_r2.apk`, metadata SHA `2c1bd9c...`, TutorialManager TypeDefIndex **3693**).
  NÃO usar `game.apk` antigo (metadata 87a0563, TypeDefIndex 3586) — RVAs não batem com o device.
- Server: **FastAPI** em Render.com (serviço `nrl-server`, https://nrl-server.onrender.com, repo `PlayMint13/nrl-server`). **AUTO-DEPLOY DESLIGADO** → clicar **Manual Deploy** no Render após push.
- CDN: Cloudflare R2 (bucket `nrl-cdn`, chaves em env vars do Render — NUNCA no repo/chat).
- API oficial do jogo: `https://ninja-api.nrlegends.com/api/`.

## Fluxo de deploy
1. Editar em `server/` (este diretório).
2. `cp` o arquivo pro clone git, commit como `ks@nexus.local`/`KS NEXUS`, `git -c push.negotiate=true push origin main`.
3. Clicar **Manual Deploy** no Render.

## Debug endpoints (server ao vivo)
- `POST /api/_debug/reset?t=ks_nexus_reset_8f3a` — limpa users/sessions em memória (sem restart).
- `GET /api/_debug/battles`, `/recent`, `/bad`.
- `GET /api/_debug/resolve?target=X` — mostra roster+slots que o server resolve pra um targetId.
- Middleware de audit trunca `b` da resposta em 260 chars (2200 em paths de battle/journey/stage).

## QUIRK do ambiente de teste
O workspace tem `fastapi 0.165.2 / starlette 1.7.0` (versões quebradas) onde `include_router` monta como sub-app e `main.app.routes[].path` NÃO expõe sub-rotas. `import main` mostra 0 rotas de router mesmo com o server deployado funcionando. Verificar registro por `len(module.router.routes)` + curl ao vivo, NÃO por `main.app.routes`.
- Neste ambiente (Termux/Debian) **não há fastapi instalado**. Os handlers novos foram testados com um stub de fastapi em `/tmp/opencode/stub/` + harness `/tmp/opencode/harness.py` (**109 checks, 0 falhas**): importa `main`, roda todos os handlers novos com DB temporário (`/tmp/opencode/test_db.json`) e confere dono de cada rota (ordem de include).
- Rodar: `cd /tmp/opencode && python3 harness.py`.

## Regra de ouro (preferência do dono)
**Nada de dado de jogo inventado.** Offsets/custos/shapes/fórmulas são medidos de artefato/runtime ou marcados como desconhecidos com receita pra achar. "unknown" distinguível de zero real. Quando faltar dado, pedir ao dono.

## EQUIPAMENTO DEFAULT EM TODA CONCESSÃO (2026-12-22, captura NinjaReturnLegends_tutorial_capture)
Medido no summon oficial (015) e no claim (060): TODO personagem concedido vem com **3 equipamentos**.
Shape da entrada `characters[]` (claim E summon): `{character:{bloqueado, equipedSlot:-1, equipmentUID0/1/2,
estrelas:"<str>", exp, id:"<str>", petUid:"", uid}, equipments:[{exp, id:"<str>", star:"<str>", ownerUID, uid}×3]}`.
Ordem MEDIDA: **UID0=weapon, UID1=armor, UID2=bandana**. O equipamento default é **por personagem**, do
`characters_catalog[id].equipment` (`{armorId, weaponId, bandanaId}`); star = baseStar do equip no catálogo
(ex.: 6035 → weapon 4 / armor 2 / bandana 14, todos star "2"). `characters.grant()` agora anexa isso em toda
concessão e guarda em `user["equipments"]`; `characters.official_char_entry(user, ch)` monta o shape acima e é
usado por `rewards.py` (claim) e `shop.py` (summon). Removido o hardcode `_PULL_EQUIP=1/2/9` (só valia p/ 6046).
CONSEQUÊNCIA: corrige o claim de 7 dias (personagem com `equipments:[]`/`equipmentUID:null` NÃO desserializava)
E o passo DragHint do tutorial — o `DragHint` (passo 43 de `newbie.first_time`) arrasta de `formation.slot_last_gained`;
sem a carta bem-formada no banco o cliente não resolve `slot_last_gained` e o passo é pulado. Claim também passou a
listar TODOS os personagens concedidos (060 = 4× 6035 = 4 entradas), não só o último.
DADO DO TUTORIAL: `DragHint` não tem skip nem timeout (bloqueia até `formation.slot_swapped`). Prêmio da jornada
(animação do sushi) vem em `battles/start` → `journeyRewardWave.itemsTotal` (verificado: [2-1] já inclui 301×2).

## ARMADILHAS DE DESSERIALIZAÇÃO DO CLIENTE (4 bugs resolvidos 2026-12-21)
O cliente usa Newtonsoft com modelos TIPADOS e NÃO-nuláveis. Um único campo `null` onde o
cliente espera um value-type (int/float), ou um objeto no shape ERRADO, quebra a desserialização
da resposta INTEIRA — e o jogo mostra uma mensagem genérica ("Não foi possível carregar os
recursos necessários", "Erro ao evoluir personagem") que **não aponta** o campo. Regra geral:
servir **exatamente** o shape/tipo medido; preferir **omitir** um campo ou devolver objeto `null`
a mandar `"campo": null` num int/float ou um objeto no shape errado. Diagnóstico: `adb logcat`
filtrando `Falha ao desserializar` / `[ApiClient]` mostra o campo e o path exatos.

Casos medidos nesta sessão:
1. **História não abria** (`journeys/config`): `enemies[].slot` vinha `null` (int não-nulável) →
   crash em `journeys[6].stages[0].enemies[0].slot`. Fix: `journeys.py::_sanitize_config` garante
   `slot`/`level` int (preenche slot faltante com formação escalonada). O OFICIAL **omite** o campo
   slot quando null (não manda null); nós preenchemos — ambos funcionam.
2. **Segunda batalha errada/difícil**: o rebuild `3b34511` (reconstrução dos boss bundles) alterou
   **51 jornadas**, incl. `[2-1]` virou 4 waves e perdeu o 6014. Fix: restaurada a config OFICIAL
   (`/tmp/oficiais6/.../journeys_config_completo.json`) em `journeys_config_completo.json` E
   `journeys_official.json`. NÃO reconstruir jornadas dos bundles de novo — usar a captura oficial.
3. **"Não ganhei sushi" no tutorial**: o sushi (item 301) NÃO é drop de batalha — vem do **claim
   de 7 dias** (Dia 1 = 6035 + 300×20 + **301×20**). Medido em `NRLegends_tutorial_completo.zip`
   (conta6, `060_POST_rewards_seven-day_claim`). O servidor concede certo; era confusão de origem.
4. **"Erro ao evoluir personagem"** (`characters/exp/add` e `characters/star/upgrade`): devolviam o
   campo `character` via `_user_character` (shape ACHATADO: `estrelas`/`stats`) mas o tipo esperado
   é **`CharacterStateResponse`** (aninhado: `stars{}`/`team{}`/`flags{}`/`attributes{base,equipment,
   suit,affinity}`). Fix provisório: `character: null` (level-up/upgrade já persistem; cliente
   re-busca via `team/all`). PENDENTE: construir o `CharacterStateResponse` real medido (ver
   `equipment.py::_char_state`, que já faz isso) para a tela atualizar na hora.

Por que o Dec20 "funcionava" nesses casos: endpoints hoje implementados (chests/open, exp/add,
star/upgrade) NÃO existiam no Dec20 → caíam no **autostub permissivo** (`{success:true}` /
`character:null`) e o cliente seguia. Os módulos novos do OpenCode são mais ESTRITOS. Ao religar
um endpoint novo, garantir que o shape bate 100% com o DTO do cliente, senão regride.

## Casing dos DTOs (MEDIDO no metadata 3.3.2)
Newtonsoft serializa pelo nome declarado: **auto-property** (`<X>k__BackingField`) → **PascalCase**; **campo público** → nome declarado (quase sempre camelCase). Consequências:
- **PascalCase**: `Game.API.Rewards.*` (RewardsStatusResponse, ClaimRewardResponse, RewardItemDto, SevenDay/Mensal/Survival configs...), `Game.API.Profile.*` (todos), `Atlas*`, `EventCalendar*`.
- **camelCase**: Spirits, Pets, Bag (exceto `Quantidade`), Runes, Store, Tower, VIP (status/overview/claim), Survival, Formation, Dojo, Duel5, Energy, Chests, Characters.
- `BagItemDto`: `{id, Quantidade, isRune, runeData{name,attributeType,expValue,silverValue,type}, isFood, foodData{name,expValue}}`.
- `StoreInventoryResponse`: `{itemId, Quantidade, deliveredTo}`.

## Estado atual por sistema

### Formações de jornada — PRONTO (verificado ao vivo)
- Grid de 6 slots (frente 0,1,2 / trás 3,4,5), boss no slot 4. 3 inimigos = {0,2,4}; 5 = {0,2,3,4,5}. Fill de não-boss: `_POS_PRIORITY = [0,2,3,5,1]`.
- `journeys_official.json` + `journeys_config_completo.json` reconstruídos de 350 boss bundles. 341 jornadas, 4689 slots oficiais.
- Split de recompensa (`_reward_split` em battles.py): silverByEnemy (peso boss=2), itemsByEnemy (special→último, rare→boss, common→frente). Validado vs capturas reais.

### Loja pack4 — PRONTO (deployado, testado)
- `shop.py`: `GET /shop/pack4/state`, `POST purchase/random-4star`. Custo pack4 **280** (medido), banner **4000** (medido).
- ASSUMIDO (1 amostra): composição 8×4★+1×3★, equip default no pull.

### Equipamentos/runas — COMPLETO (medido do binário), falta verificar no jogo (commit 723b924)
Arquivo: `equipment.py`. Regras MEDIDAS das capturas em `/tmp/eqcap/`:
- `GET /users/me/equipments/{uid}` → UserEquipmentResponse.
- `POST /equipments/runes/equip|unequip` → soca/devolve 1 runa da bolsa. Rune entry `{slot,runeId,name,attribute,amount}`.
- `POST /equipments/runes/unlock-slot` → **consome 1× item 25 (Picareta de Diamante)** por slot.
- `POST /equipments/runes/auto-equip|unequip-all` → BulkRuneResponse.
- `POST /users/me/equipments/{uid}/xp` → request `amount` (NÃO `amountExp`); **1 silver por 1 exp**; sobe nível pela curva; `exp` zera no level-up.
- `POST /users/me/equipments/{uid}/upgrade-star` → consome o `requires` do tier **ATUAL** + silver; response `{newStar,consumed,silverSpent,currentSilver,character}`.
- `_char_state(user, ch)` monta CharacterStateResponse: `attributes.base` de `final_stats`, `attributes.equipment` somando equipados; `stars.powerBonus`/`silverPriceForNextEvolution`/`maxLevelForStar` do `_CHAR_STARS` medido.
- **Lacunas FECHADAS (medidas do binário `nrl_r2` libil2cpp.so, validadas por captura):**
  - Curva de nível: `ExpSystem<>.GetExpForLevelUlong` @0x4005314 → `ExpForLevel(k)=round(300·1.028^(k-1)·M(k))`, `M(k)=1.0` (k<100) / `1.05+(k-100)·0.3/29` (100≤k<130) / `1.05+(k-130)/60` (k≥130); `TotalExp(n)=Σ ExpForLevel(1..n-1)`. Bate L20=7392/L30=13150/L40=20740. Em `_equip_exp_for_level`/`_equip_total_exp_for_level`/`_equipment_level_for_exp`.
  - Silver upgrade-star (TABELA COMPLETA): `StarUtils.cctor` @0x268b180, array `itemStars[]` (struct `StarRequirements` 24B: silverPrice@0xC). `_UPGRADE_STAR_SILVER = {2:1000, 2+1:3000, 3:7000, 3+1:10000, 4:15000, 4+1:17000, 4+2:20000, 5:25000, 5+1:30000, 5+2:35000, 5+3:50000}`. star3=7000/3+1=10000 confirmados por captura.
  - `_EQUIP_MAXLEVEL` (nível máx por estrela) e `_CHAR_STARS` (powerBonus+silver de evolução de personagem) do mesmo cctor (`characterStars[]`).
- **Como foi medido** (modelo para os demais sistemas): ver `TODO_OPENCODE.md` → "Fonte A".

### NOVO na sessão 2026-12-21 (3.3.2, shapes do metadata + dados oficiais)

Ordem de include em `main.py` (first-match do FastAPI): `characters` → `spirits` → **`pets`, `bag`, `formation`, `survival`, `store`, `runes`, `atlas`, `tower`, `vip`, `profile`, `events`, `dojo`, `duel5`** → `home` → ... → `static_official` → `autostub` (último). `pets`/`bag` antes de `home` (home tinha stubs `/api/pets/user` e `/api/bag`); `store` antes de `static_official` (trade/current verbatim). 0 conflitos verificados pelo harness.

- **`chests.py`** — `GET /api/chests/{id}` devolve preview oficial de `data/chests/*.json`; `POST /api/chests/open {chestId,amount,txnId}` consome o baú da bolsa e sorteia `minDrops..maxDrops`, peso `weight`, `minAmount..maxAmount` (tudo oficial). ASSUMIDO: sorteio com reposição e quantidade uniforme no intervalo (não medido).
- **`rewards.py`** — `GET /api/rewards/status` (PascalCase; secoes sem config ficam zeradas), `POST seven-day/claim`, `mensal-checkin/claim` (31 dias, 1/dia UTC), `survival/claim` + `claim-all` usando `rewards_survival_config.json`. Fuso/data de corte ASSUMIDO UTC.
- **`formation.py`** — `GET/POST /api/formation` (`teams:{key:[uid]}`, `leaders:{key:uid}`), `GET/POST /api/formation/arena` e `/ninja-war` (`{slots,leaderUid}`). Chaves do enum `FormationContext`: Standard, Survival, GhostKingdom, JourneyFriend, Dojo, RankingDefense, WeekendRanked. Valida uids possuídos; persiste em `user["formations"]`, `["arenaDefense"]`, `["ninjaWarFormation"]`.
- **`survival.py`** — `GET /api/survival/state` (15 etapas de `rewards_survival_config`), `POST team`, `battle-end` (grava HP ratios/etapa), `reroll-opponent`, `renew`, `auto/fight` (motor `battles.simulate` etapa a etapa, para na 1ª derrota). Oponentes = BOT determinístico por `userId|data|etapa` a partir de `characters_catalog` (NÃO é dado oficial; `opponentPower=0` porque fórmula não medida). `renovacoesRestantes` = 0 até existir `data/official/survival_settings.json {"renewalsPerDay": N}`.
- **`spirits.py`** — catálogo (`GET /api/spirits` array puro de `data/bijuus_catalog.json`), `user`, `grant`, `equip`, `lock`, `absorb` (atk = `catalog.absorbAtk` medido), `war-scream/confirm`. **`POST /api/spirits/decompose-batch` MEDIDO** (ver fórmulas abaixo): credita Energia (item 80 → saldo `user["energy"]`); rejeita bloqueado/equipado. NÃO MEDIDO: `level-up` (curva; item 36 Pedra de Alma = 500 Exp), `search`, `claim-scroll`, `war-scream/generate`.
- **`pets.py`** — `GET/POST /api/pets/user` (SavePet usa `stats.initialSpeedBonus` como speedBase), `equip`/`unequip` (1 pet por personagem via `character.petUid`), `GET /api/pets/user/characters/{cid}`, `lock`, `nickname` (sem cobrança — custo não medido), `consume-boss-token` (consome 1× item 11 Token Besta). NÃO MEDIDO: `enchant`, `inherit`, `speed-upgrade`, `promote`, `decompose-batch`.
- **`bag.py`** — `GET /api/bag`, `GET /api/bag/items?ids=a,b`, `POST /api/bag/sell` (silver = `silverValue` do catálogo, transação tudo-ou-nada, moeda 310/311/80 não vendável), `POST /api/bag/expand-slots` (erro `BAG_EXPANSION_COST_NOT_MEASURED`), `POST /api/bag/add-items`. `maxSlots = 98 + bagSlots` (98 medido em conta1_bag). Moedas (80/310/311) vivem no saldo do user, não na bolsa.
- **`runes.py`** — `GET /api/runes` (`{runes:[{itemId,quantity}]}`), `GET /api/runes/{id}`, `GET /api/runes/recommendations` (erro), `POST /api/runes/recommendations/like` (toggle local; likes global não reproduzido), `POST /api/runes/upgrade` e `/convert` (erros `*_NOT_MEASURED`, shape exato).
- **`store.py`** — `GET /api/store/trade/current` (evento oficial `data/official/store_trade_current.json` + uso da conta), `GET /api/store/{storeId}/state`, `POST /api/store/purchase {storeId,itemId,quantity,txnId}` (debita `costs` em gold/silver/energy ou item da bolsa; `limit` → `LIMIT_REACHED`; `itemType=="character"` → `characters.grant`; senão bag; devolve inventory/limitState/newBalances), `POST /api/store/{storeId}/refresh` (erro). `txnId` idempotency NÃO implementada. Campos ausentes no state capturado (`refreshCost`, discounts, guildShopLevel, contributionBalance) saem 0.
- **`atlas.py`** (PascalCase) — `GET /api/atlas/progress`, `POST /api/atlas/sync` (persiste `discovered`/`discoveredBeasts`; `maxUniqueOwned` fica 0), `rewards-config` e `claim` → erros explícitos.
- **`tower.py`** — `GET /api/tower/state` desativada (`enabled:false`, shape completo de NinjaTowerStateResponse), `floors`, `sweep`, `auto/fight`, `attempts/purchase`, `chests/open`, `ranking`, `floors/{floor}/replays` → erros `TOWER_*_NOT_MEASURED` com shape exato.
- **`vip.py`** — `GET /api/user/vip`, `GET /api/user/vip/{userId}`, `GET /api/vip` (enabled=false, levels=[]), `POST /api/vip/claim` (erro). Sem tabela VIP nos artefatos.
- **`profile.py`** (PascalCase) — `GET code` (persistido `user["playerCode"]`, formato NRL+SHA1, assumido), `GET nick`, `GET growth`, `GET badges`, `GET/POST skins`, `GET/POST customization` (equipar item não possuído → erro; só limpar), `POST title`, `POST challenges`, `POST guild-war`, `GET/POST birthday` (1..12 / 1..31), `POST showcase` (valida personagens/pets), `GET/POST home-pets`, `POST home-pets/selected`. Catálogos de skins/badges/customização/títulos não medidos → listas vazias.
- **`events.py`** — `GET /api/event-calendar/status` inativo (PascalCase), `POST event-calendar/claim` e `POST /api/energy/purchase` → erros explícitos (EnergyPurchaseResponse camelCase, `previousEnergy` string).
- **`dojo.py`** — `GET/POST /api/dojo/formations` (persistência validada em `user["dojoFormations"]`, `{key:{slots,leaderUid}}`), `GET /api/dojo/formations/{userId}` (público a partir do estado local), `ranking/top20`, `ranking/window`, `rewards/info`, `series/start`, `series/{id}`, `/claim`, `/forfeit`, `/next` → `DOJO_*_NOT_MEASURED`.
- **`duel5.py`** — `pool`, `pool/claim`, `session/start`, `session/{id}/round`, `/forfeit`, `match/{id}/ready|pick|sync|forfeit` → `DUEL5_*_NOT_MEASURED` com shape exato (verbos do Duel5MatchApi aceitam GET e POST).
- **`characters.py`** — `POST /api/characters/star/upgrade` agora cobre os DOIS modos de `data/star_requirements.json`: `items` (silver+itens) e `sacrifice` (body `{characterUid, sacrifices:[uid...]}`; requisito `{star,qty}` ou `{characterId,qty}`, item extra do tier ex. 4+2→5 pede char 6121 + item 51; valida qtd exata, não-self, não-bloqueado; remove sacrificados, devolve runas dos equipamentos à bolsa, limpa formações/arena/ninja-war). `POST /api/characters/decompose-batch` devolve `CHARACTER_DECOMPOSE_REWARD_NOT_MEASURED` (tabela de quantidade/recompensa não alcançável no binário).

### FÓRMULAS MEDIDAS NO BINÁRIO (kuna, 3.3.2)
- **Decompor espírito** (`DecomporSpiritRewardCalculator.CalcularQuantidade @0x2687558`):
  `qty = floor(max(nivel-1, 0) / 5) + bonus`, onde `bonus = [4,6,9]` para `baseStar` 3/4/5 (tabela @0xf06718) e `1` caso contrário. Recompensa = **Energia (item 80)**, string do cliente "Decomposição de espírito sucedida, obteve energia x{0}.".
- **Decompor pet** (`DecomporPetRewardCalculator`): `qty = floor(pet_field_0x38 / 1.7f) + 3` (float 1.7 @0xebbe8c). Semântica do campo 0x38 e **item** de recompensa (via `sub_403c6c0`, cache dat_56cc2c0+0xb8) não resolvidos → endpoint ainda retorna `DECOMPOSE_FORMULA_NOT_MEASURED`.
- **Decompor personagem**: sem calculadora de recompensa localizável (tabela em dat_56c2ad8 + thresholds via `sub_268b0ec`; `sub_268b9b0` lê estrela via `sub_28cde34` *(float*)(field_0x20)). Quantidade E recompensa desconhecidas.

### Erros explícitos usados (convenção)
`*_NOT_MEASURED` no campo `error`/`Error` com o shape exato do DTO (nunca default silencioso). Códigos: `BAG_EXPANSION_COST_NOT_MEASURED`, `RUNE_UPGRADE_TABLE_NOT_MEASURED`, `RUNE_CONVERT_TABLE_NOT_MEASURED`, `RUNE_RECOMMENDATIONS_NOT_MEASURED`, `STORE_REFRESH_NOT_MEASURED`, `ATLAS_REWARDS_CONFIG_NOT_MEASURED`, `ATLAS_REWARDS_NOT_MEASURED`, `TOWER_*_NOT_MEASURED`, `VIP_REWARDS_NOT_MEASURED`, `EVENT_CALENDAR_NOT_MEASURED`, `ENERGY_PURCHASE_NOT_MEASURED`, `DOJO_*_NOT_MEASURED`, `DUEL5_*_NOT_MEASURED`, `LEVEL_CURVE_NOT_MEASURED`, `SEARCH_TABLE_NOT_MEASURED`, `SCROLL_TABLE_NOT_MEASURED`, `WAR_SCREAM_GEN_NOT_MEASURED`, `ENCHANT_TABLE_NOT_MEASURED`, `INHERIT_TABLE_NOT_MEASURED`, `SPEED_CURVE_NOT_MEASURED`, `PROMOTE_TABLE_NOT_MEASURED`, `CHARACTER_DECOMPOSE_REWARD_NOT_MEASURED`, `DECOMPOSE_FORMULA_NOT_MEASURED` (pets).

### FALTA MEDIR — com receita
Fonte: `/tmp/opencode/nrl/lib/arm64-v8a/libil2cpp.so` + `assets/bin/Data/Managed/Metadata/global-metadata.dat` (dump completo em `/tmp/opencode/il2cpp_complete.json`, DTOs em `/tmp/opencode/typedump.json`).
- **kuna**: `/home/mathu/.local/bin/kuna decompile-all <so> --rva 0xADDR --json --omit aliases,ranges,line_mappings,variables,types --max-fn-seconds 90` (~7 s/fn). ELF PIE base 0; file offset = vaddr nas leituras testadas. `kuna xrefs` é lento (~2 min) e voltou 0 para calculadoras — evitar.
- **Custo/curva**: rune upgrade/convert; bag expand-slots; energy purchase (custo/quantidade); VIP nível/recompensas; tower andares/recompensas/custos; atlas rewards config; pet enchant/inherit/speed-upgrade/promote e item+offset do decompose; spirit level-up (curva), search, claim-scroll, war-scream; character decompose (tabela @dat_56c2ad8).
- **Configs de calendário/eventos**: daily chest/selection/bags/silver/exp/quadro-checkin/quests/daily-recharge; event-calendar; títulos/skins/badges/customização.
- **Dojo/Duel5**: pareamento, ranking, posições/medalhas, séries (3 jogos), pool/recompensas Duel5, timeouts. Sem dados de servidor oficial capturados.
- **Melhor caminho**: capturar respostas reais da API oficial (`https://ninja-api.nrlegends.com/api/...`) com uma conta de teste em cada tela, ou decompilar a calculadora/asset correspondente no cliente. Até lá os endpoints respondem `*_NOT_MEASURED` com shape exato.

## Arquivos-chave
- `main.py` — app, load/save, auth (uid de JWT Firebase sem validar assinatura), R2, `/_debug/*`, ordem de include.
- `common.py` — CURRENCY_ITEM {310:gold,311:silver,80:energy}, find_user_loose, bag_*, claim_response/reward_entry (PascalCase).
- `battles.py` — resolução de inimigos, formação, split de recompensa, `simulate`.
- `characters.py` — `find_entry`, `char_star`, `final_stats`, exp, star/requirements (items + sacrifice), sell, lock, decompose (erro).
- `equipment.py`, `shop.py`, `tutorial.py`, `home.py`, `journeys.py`, `chests.py`, `rewards.py`, `spirits.py`, `pets.py`, `bag.py`, `runes.py`, `store.py`, `atlas.py`, `tower.py`, `vip.py`, `profile.py`, `events.py`, `formation.py`, `survival.py`, `dojo.py`, `duel5.py`, `autostub.py` (catch-all, ÚLTIMO).
- `data/` — catálogos/configs oficiais (`data/official/`, `data/chests/`, `data/star_requirements.json`, `data/characters_catalog.json`, `data/bijuus_catalog.json`). `route_map.json` (3.2.5, 417 rotas) / `route_types.json` — mapa antigo; 3.3.2 tem rotas novas fora dele.
- Teste local: `/tmp/opencode/harness.py` + `/tmp/opencode/stub/fastapi/` (fora do pacote do servidor).
