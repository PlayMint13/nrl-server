# NRL — Playbook de Capturas (fechar B, C, D)

> Como capturar cada coisa que falta. Para **cada item**: o que falta → ação no jogo → endpoint/arquivo que preciso → o que o arquivo tem que conter.
> Formato de todo arquivo: `{path, status, request, response, query}`. Manda num zip; uso 100%.
> ⚠️ Combate: o que fecha a fórmula é o **log completo** da fase — sempre que pedir "com log", quero `response.phase.rounds[].actions[]` (com `damage`, `isCritical`, `isMiss`, `resultState.hp`) **e** `response.phase.initialSnapshot` (stats das cartas). Foi isso que fechou o duelo.

---

# 🟡 B — Aproximados (fecham com mais amostra)

### B1. Combate PvE (jornadas) — unificar com o medido
**Falta:** confirmar a constante de armadura em stats altos (meço K=1050 em nível baixo; o motor PvE usa K=5820 de outra base) + medir os 25 skills sem amostra.
**Ação no jogo:** com time **5★ nível ~110**, jogar várias batalhas de **campanha/jornada endgame** e, se der, **PvP**.
**Arquivos:**
- `battles/start` (POST) — a resposta inicial da batalha
- `battles/{battleId}/phases/resolve` (POST) — **cada onda** da batalha
**Tem que conter:** o `phase` completo com `actions[]` e `initialSnapshot` (como descrito acima). Quanto mais skills diferentes nas cartas, melhor. Mande 5–10 batalhas.

### B2. Cadência do especial no combate
**Falta:** quando exatamente cada carta solta o especial (fury por carta).
**Ação:** um **duelo 5v5** inteiro (5 rounds).
**Arquivos:** `duel5/match/{id}/sync` repetido durante cada round + os 5 `duel5/match/{id}/pick`.
**Tem que conter:** `energy`/`fury` das cartas em cada sync (pra ver o acúmulo) e o `phase` com actions.

### B3. Pets enchant/speed — distribuição
**Falta:** proporção exata sobe/mantém/cai.
**Ação:** encantar e dar speed-upgrade **~20–30 vezes cada** num pet.
**Arquivos:** `pets/user/enchant` (POST) e `pets/speed-upgrade` (POST), **todas as tentativas**.
**Tem que conter:** `previousBonus`/`newBonus`/`delta` (enchant) e `oldSpeedLevel`/`newSpeedLevel` (speed).

### B4. Survival — oponente por stage
**Falta:** poder real do bot por stage.
**Ação:** jogar survival do stage 1 pra frente.
**Arquivos:** `survival/state` + `survival/battle` (ou o que o survival chamar) por stage.
**Tem que conter:** `opponentPower` / stats do oponente por stage.

---

# 🔴 C — Bloqueado (precisa de captura de SUCESSO)

### C1. Promote de pet (reward)
**Falta:** o que o promote concede (hoje só tenho o gate talento ≥ 10).
**Ação:** pega um pet com **encantamento ≥ 10** (sobe no enchant até chegar) e **promove**.
**Arquivo:** `pets/promote` (POST, body `{petUID}`) — a resposta de **sucesso**.
**Tem que conter:** o antes/depois — `newLevel`, `maxLevel`, `star`, `speed`, `buff`, `custo`. Se der, manda também um `pets/user` logo depois pra ver o pet atualizado.

### C2. Reino Fantasma (batalha)
**Falta:** a jornada e o combate do modo (não existe no meu catálogo).
**Ação:** entrar no **Reino Fantasma** e jogar uma fase até o fim.
**Arquivos:**
- `journeys/raid` (POST, body com `panelId` ex. `daily-ghost-kingdom`) — sucesso
- `battles/start` (POST, `battleType: GHOST_KINGDOM_MISSION`) + `battles/{id}/phases/resolve`
- `store/GhostKingdomConfig/state` (GET) — a loja do modo (com itens/preços)
- `daily-limits/raid/{id}/phase/1/summary`
**Tem que conter:** inimigos (`initialSnapshot`), recompensas e o `phase` com log.

### C3. Altar de Bijuu da guilda (raid coletiva)
**Falta:** summon/attack/deposit (os probes deram FORBIDDEN porque a conta não era membro).
**Ação:** estar **membro de uma guilda** e: escolher altar → summon → atacar o Bijuu → depositar partes.
**Arquivos (com a conta membro):**
- `guilds/{id}/altars/{altarId}/summon` (POST)
- `guilds/{id}/altars/{altarId}/attack` (POST) — **várias**, pra ver o dano
- `guilds/{id}/altars/{altarId}/deposit` (POST)
- `guilds/{id}/altars/{altarId}/damage_ranking` (GET)
**Tem que conter:** dano por ataque, HP do altar antes/depois, reputação ganha, recompensa por posição.

### C4. Guerra de Guilda
**Falta:** tudo (só sirvo `guildWarRank` vazio).
**Ação:** participar de uma guerra de guilda.
**Arquivos:** **tudo** que o cliente chamar ao abrir e jogar a guerra (não sei os paths exatos — manda bruto). Provavelmente começa em `formation/ninja-war` e tem endpoints `guild...war...`.
**Tem que conter:** pareamento, defesa, resultado, recompensas.

### C5. Match real do Rankeado de Fim de Semana
**Falta:** o combate do match (estrutura já pronta).
**Ação:** **dentro da janela (Sex→Sáb)**, atacar um defensor real.
**Arquivos:** `weekend-ranked/match` (POST) — sucesso, + o estado antes/depois.
**Depende de:** B1 (fórmula nv110) pra o combate bater.

---

# ❓ D — Confirmar se existe + como capturar

> Me diz quais existem no 3.3.2. Pra qualquer um: **abra o modo no jogo e capture tudo que o cliente chamar** (bruto), que eu separo.

### D1. Arena (batalha)
**Confirmar:** tem batalha de arena de verdade (além de ranking/formação)?
**Ação:** jogar uma luta de arena.
**Arquivos:** `battles/start` (provável `battleType: ARENA` ou similar) + resolve, com `phase` log. Já tenho `formation/arena`, `ranking/*`.

### D2. Montaria
**Confirmar:** é separado dos pets ou é o mesmo sistema (speedLevel)?
**Ação:** abrir a tela de montaria e fazer upgrade/equip.
**Arquivos:** tudo que chamar (paths tipo `mount...` ou `montaria...`).

### D3. Ranqueada normal (dia de semana)
**Confirmar:** existe fora o de fim de semana?
**Ação:** abrir e jogar.
**Arquivos:** tudo que chamar (provável `ranked...` sem "weekend").

### D4. Torre Ninja acima do andar 1
**Falta:** fight/sweep/auto (hoje TOWER_LOCKED — precisa vencer a campanha 24-10).
**Ação:** com a torre liberada, subir andares.
**Arquivos:** `tower/fight` (POST), `tower/sweep`, `tower/auto`, `tower/chest` — sucesso, com `phase` log.

### D5. Dojô Supremo em série
**Falta:** series/start (hoje DOJO_LOCKED).
**Ação:** com o dojô liberado, jogar uma série.
**Arquivos:** `dojo/series/start` + os rounds/resultado.

### D6. Evento de Natal 2026
**Confirmar:** mecânica própria além do event-calendar?
**Ação:** abrir o evento e usar.
**Arquivos:** tudo que o evento chamar.

### D7. Qualquer outro modo do menu
Se tiver modo que não listei (Elite endgame, Bijuu solo, Reino, etc. com combate real), **captura bruto** e me manda.

---

## 🎯 Ordem que mais rende

1. **B1 (combate nv110)** — fecha unificação PvE **e** C5 (match rankeado).
2. **C1 (promote)** — rápido.
3. **C3 (altar, conta membro)** — fecha a raid de Bijuu.
4. **C2 (reino)**.
5. **D** — confirma o que existe, capturando bruto.

---

*KS NEXUS. Dúvida em qualquer item, me chama que eu explico o passo no jogo.*
