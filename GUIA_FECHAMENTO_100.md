# NRL Server — Guia Total pra Fechar 100%

> Estado do servidor privado de **Ninja Return Legends** (3.3.2, IL2CPP) vs. o jogo oficial.
> Legenda: ✅ MEDIDO/pronto · 🟡 funciona com parte aproximada/sinalizada · 🔴 bloqueado (falta captura) · ❓ nunca capturado (confirmar se existe)
> Último commit de referência: `80ad162` (combate do duelo medido).

---

## ✅ A. Sistemas fechados (medidos + funcionando)

| Sistema | Observação |
|---|---|
| **Mochila** | Expansão (custo [20,30,50,70,90,120] gold, 10 free/dia), vender→prata |
| **Personagens — decompose** | **100% fechado**: `clone = base(estrela) + sub-estrela`. Bases 2→0,3→1,4→2,5→15,6→160; +1 por sub-estrela |
| **Personagens — exp/estrela/skill** | Curva ExpSystem (base 300, ×1.028), custo de estrela por tier, skill/train medido |
| **Spirits (inclui Bijuu)** | search, claim-scroll, level-up, war-scream, decompose, **absorb** (gate RECEIVER_NOT_MAX). Catálogo idêntico ao oficial (10 bijuus) |
| **Runas** | upgrade (4→1), convert (custo 4^nível), recommendations |
| **Pets** | decompose (item10, floor(nv/1.7)+3), fronteira (+reset), **enchant/speed** (escadas medidas), inherit (500k prata) |
| **VIP** | 12 níveis, overview, claim diário |
| **Atlas** | 7 thresholds, progress/sync/claim |
| **Torre Ninja** | state/floors/ranking (andar 1; acima = 🔴) |
| **Dojô** | rewards/info (13 tiers), ranking |
| **Social** | friends/lottery, leader/use, referrals, grow-fund, community-rewards |
| **Recompensas** | daily-chest/exp/checkin/bag/silver, milestones, seven-day |
| **Home** | unlocks, fragments/synthesize, leader-skill, event-calendar, energy/purchase |
| **Guilda/Aldeia** | ciclo completo: criar/entrar/sair/doar/elevar/facilities/emblems/lab/eventos/ranking/membros |
| **Rankeado de Fim de Semana** | status/pool/defense/ranking, janela Sex→Dom, tiers, attempts, rewards |
| **Duelo 5v5 (PvP)** | challenge→match→pick/ready/sync, melhor-de-5, **combate com fórmula medida** |
| **Combate (fórmula)** | `dano = attack × multSkill × 1050/(1050+effArmor) × random(0.95–1.06)`; crit = ×criticalMultiplier. Validado 8/8 |
| **Diversos** | daily-limits panel/raid, heartbeat (Firestore), rank-rewards, battle-profile |

---

## 🟡 B. Funciona, mas com parte aproximada (sinalizada no código)

| Item | O que está aproximado | O que fecharia |
|---|---|---|
| **Combate do duelo — cadência do especial** | Fury +10/ação, especial aos 100 (não isolei por carta) | Não afeta o vencedor nos testes; captura de energia/fury por carta |
| **Combate PvE (jornadas)** | Motor do `battles.py` usa calibração de outra base (PvP 5★ nv110, K=5820), **não unificado** com o `combat.py` medido (K=1050) | Capturas de combate **nv110** (ver C) pra medir qual K vale em cada regime + os 25 skills que faltam |
| **Pets enchant/speed — distribuição** | Sobe~60% / mantém~30% / cai~10% (20 amostras) | Mais amostras de enchant/speed |
| **Survival — oponente bot** | Faixa de poder aproximada | Capturas de survival por stage |

---

## 🔴 C. Bloqueado — precisa de captura de SUCESSO específica

| Sistema | Estado atual | Captura necessária |
|---|---|---|
| **Promote de pet** | Gate medido (talento ≥ 10 → TALENT_TOO_LOW). Reward = `PROMOTE_REWARD_NOT_MEASURED` | 1 promote **bem-sucedido** (pet com encantamento ≥10): antes/depois (star, nível, buff, custo) |
| **Reino Fantasma (batalha)** | Retorna o erro oficial "Jornada não encontrada" | 1 `battles/start` (GHOST_KINGDOM_MISSION) + fases com sucesso (inimigos, recompensas) + `journeys/raid` com panelId válido |
| **Altar de Bijuu da guilda (raid coletiva)** | `RAID_SERVER_SIDE`. Probes deram FORBIDDEN (conta não era membro) | summon + attack + deposit **com a conta membro da guilda**: dano por golpe, reputação, recompensa por posição |
| **Guerra de Guilda** | `guildWarRank` servido vazio | Captura de uma guerra (cross-guild) |
| **Match real do Rankeado de Fim de Semana** | Estrutura pronta; sem defensores reais no solo | Precisa 2+ jogadores reais + fórmula de combate nv110 |
| **Unificação combate PvE** | 12 skills medidos (já na tabela); faltam 25 | Logs de combate **nv110** (PvP/endgame) pros 25 skills restantes + confirmar o K em stats altos |

---

## ❓ D. Nunca capturado — confirmar se existe no 3.3.2

Me diz quais desses existem que eu monto a lista de captura exata:

- **Arena** (batalha real, não só ranking/formação)
- **Montaria** (sistema separado dos pets?)
- **Ranqueada normal** (dia de semana, fora o de fim de semana)
- **Torre Ninja** acima do andar 1 (hoje TOWER_LOCKED)
- **Dojô Supremo** em série (hoje DOJO_LOCKED)
- **Evento sazonal ativo** agora (Natal 2026) — mecânica própria?
- Qualquer modo do menu que eu não listei acima

---

## 🎯 Prioridade sugerida (destrava mais com menos captura)

1. **Combate nv110** (1-2 replays de PvP/endgame com log de dano) → destrava a unificação PvE **e** o match real do rankeado de uma vez.
2. **1 promote de pet** bem-sucedido → rápido, fecha o reward.
3. **1 ataque de altar** com a conta membro da guilda → fecha a raid de Bijuu coletiva.
4. **1 batalha de Reino Fantasma** com sucesso.
5. Confirmar os itens da seção **D**.

---

## 📦 Como capturar (lembrete)

- Mesmo formato dos zips `official-api-captures`: cada endpoint = `{path, status, request, response, query}`.
- Pro combate: preciso do **log completo** (`phase.rounds[].actions[]` com `damage`, `isCritical`, `resultState.hp` + `initialSnapshot`). É o que tinha nos `respostas_oficiais` e que fechou a fórmula do duelo.
- Manda tudo num zip; eu uso 100% (processo todos os endpoints, não só os decisivos).

---

*Gerado por KS NEXUS. Atualizo este guia a cada zip novo.*
