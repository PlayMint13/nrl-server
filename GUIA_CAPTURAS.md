# NRL — Playbook de Capturas (pós-parte6, detalhado)

> O que eu preciso pra fechar cada item que falta. Formato de todo arquivo: `{path, status, request, response, query}`.
> ⚠️ **Combate**: quando eu pedir "com log", preciso de `response.phase` (ou `resolvedPhases[]`) COMPLETO:
> `rounds[].actions[]` (cada golpe: `skillId`, `actorBattleCardId`, `targets[].damage`, `isCritical`, `isMiss`, `resultState.hp`) **+** `initialSnapshot` (stats das cartas) **+** `finalSnapshot`.
> Manda tudo num zip; uso 100%.

---

## 1. Promote de pet (reward) — 🔴 ALTA / rápido

**Falta:** o que o promote CONCEDE. Já tenho o gate (talento ≥ 10 → `TALENT_TOO_LOW`).

**Ação no jogo:**
1. Pega um pet e **encanta até o bônus chegar a ≥ 10** (escada 4.8 → 10 → 15.2…).
2. **Promove** esse pet.

**Arquivos (nesta ordem):**
- `GET /api/pets/user` — **antes** do promote (estado do pet)
- `POST /api/pets/promote` — body `{"petUID":"<uid>"}` — a resposta de **sucesso**
- `GET /api/pets/user` — **depois** (pet atualizado)

**A resposta de sucesso tem que mostrar:** `newLevel`/`maxLevel`, `star`, `speed`, `buff`/atributo concedido, e o **custo** (item/qtd ou prata/gold consumidos). Faz 2–3 promotes se der, pra ver se o reward varia por nível/estrela.

---

## 2. Altar de Bijuu da guilda (raid coletiva) — 🔴

**Falta:** o combate da raid. Os probes antigos deram `FORBIDDEN` porque a conta **não era membro** da guilda.

**Pré-requisito:** a conta que captura precisa estar **dentro de uma guilda** que tenha altar ativo.

**Ação no jogo:** abrir o altar → escolher/invocar o Bijuu → **atacar várias vezes** → **depositar** partes.

**Arquivos (com a conta membro):**
- `GET /api/guilds/{guildId}/altars` e `GET /api/guilds/{guildId}/altars/options` — estado real (membro)
- `POST /api/guilds/{guildId}/altars/{altarId}/summon`
- `POST /api/guilds/{guildId}/altars/{altarId}/attack` — **5–10 ataques** (preciso ver HP do altar antes/depois e o dano por ataque)
- `POST /api/guilds/{guildId}/altars/{altarId}/deposit` — body com as partes/itemId/qtd
- `GET /api/guilds/{guildId}/altars/{altarId}/damage_ranking`

**Tem que mostrar:** HP do altar antes/depois de cada ataque, **reputação/renome ganho**, e a **recompensa por posição** no ranking de dano.

---

## 3. Reino Fantasma (batalha) — 🔴

**Falta:** a jornada e o combate (não existe no meu catálogo).

**Ação no jogo:** entrar no **Reino Fantasma**, abrir a loja do modo, e **jogar uma fase até o fim**.

**Arquivos:**
- `POST /api/journeys/raid` — body com o `panelId` (ex. `daily-ghost-kingdom`) — sucesso
- `POST /api/battles/start` — body `{"battleType":"GHOST_KINGDOM_MISSION","journeyName":"...","targetId":"...","playerTeam":[...]}`
- `POST /api/battles/battle_{id}/phases/resolve-remaining` — **com log** (ou `phases/resolve` onda a onda)
- `GET /api/battles/battle_{id}`
- `GET /api/store/GhostKingdomConfig/state` — a loja do modo (itens + preços)
- `GET /api/daily-limits/raid/{raidId}/phase/1/summary`

**Tem que mostrar:** inimigos (`initialSnapshot`), fases, e as **recompensas** da conclusão.

---

## 4. Guerra de Guilda — 🔴

**Falta:** tudo (sirvo `guildWarRank` vazio). Não sei os paths exatos.

**Ação no jogo:** participar de uma guerra de guilda do começo ao fim.

**Arquivos:** **capture bruto** (tudo que o cliente chamar). Prováveis: `formation/ninja-war` (montar defesa), e endpoints com `guild` + `war` (pareamento, ataque, resultado, recompensa).

**Tem que mostrar:** como pareia, defesa, resultado da batalha, recompensas.

---

## 5. Match real do Rankeado de Fim de Semana — 🔴

**Falta:** o combate do match (estrutura já pronta).

**Ação no jogo:** **dentro da janela (Sex 03:00 → Dom 03:00 UTC)**, montar defesa e **atacar um defensor real**.

**Arquivos:**
- `GET /api/weekend-ranked/status` e `/defense` e `/ranking` (dentro da janela)
- `POST /api/weekend-ranked/match` — body `{"txnId":"..."}` — a resposta de **sucesso** (com o combate)

**Observação:** o combate do match usa a mesma base do duelo; se vier **com log**, melhor.

---

## 6. Montaria — ❓ confirmar + capturar bruto

**Falta:** confirmar se é sistema próprio ou é o `speedLevel` dos pets.

**Ação no jogo:** abrir a tela de montaria e fazer upgrade/equip/evolução.

**Arquivos:** **capture bruto** — paths tipo `mount...` / `montaria...` / `pets/...`. Me manda tudo que aparecer.

---

## 7. Arena (batalha) — ❓ confirmar + capturar bruto

**Falta:** a batalha de arena (só tenho ranking/formação).

**Ação no jogo:** jogar uma luta de arena.

**Arquivos:**
- `POST /api/battles/start` — provável `battleType:"ARENA"` (ou similar) — **com log**
- `POST /api/battles/battle_{id}/phases/resolve-remaining`
- e **capture bruto** o resto que a arena chamar.

---

## ❌ Fora do escopo de captura

**Unificar o combate PvE** NÃO fecha por captura. parte6 (nv110) provou que o dano **escala com o nível do skill** (especiais maxados ~2×), e esse nível **não vem nos logs**. Só fecha pelo **binário IL2CPP** (config de skill power por nível) — eu faço sem conta, se quiser.

---

## 🎯 Ordem que mais rende

1. **Promote** (#1) — rápido, 1 pet.
2. **Altar de Bijuu** (#2) — precisa só estar em guilda.
3. **Reino Fantasma** (#3).
4. **Montaria / Arena** (#6, #7) — confirmar bruto.
5. Guerra de guilda (#4) e Match rankeado (#5) — dependem de mais gente/janela.

---

*KS NEXUS. Atualizado pós-parte6. Dúvida em qualquer passo no jogo, me chama.*
