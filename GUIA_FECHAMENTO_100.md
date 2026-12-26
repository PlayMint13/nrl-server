# NRL Server — Guia Total pra Fechar 100%

> Estado do servidor privado de **Ninja Return Legends** (3.3.2, IL2CPP) vs. o jogo oficial.
> Legenda: ✅ MEDIDO/pronto · 🟡 funciona com parte aproximada/sinalizada · 🔴 bloqueado (falta captura) · ❓ nunca capturado
> Atualizado após **evidências do binário (APK)**: fórmula de armadura CONFIRMADA (scale 5820, maxReduction 0.90). Último commit: `3ead7a9`.

---

## ✅ A. Sistemas fechados (medidos + funcionando)

| Sistema | Observação |
|---|---|
| **Mochila** | Expansão, vender→prata |
| **Personagens — decompose** | **100% fechado**: `clone = base(estrela) + sub-estrela (só de 4★ pra cima)`. Bases 2→0,3→1,4→2,5→15,6→160. Validado 12/12 em parte6 (2.1→0) |
| **Personagens — exp/estrela/skill** | Curva ExpSystem, custo de estrela, skill/train |
| **Spirits (inclui Bijuu)** | search, claim-scroll, level-up, war-scream **generate+confirm**, decompose, absorb |
| **Runas** | upgrade, convert (4^nível), recommendations |
| **Pets** | decompose, fronteira (+reset), enchant/speed (escadas medidas), inherit |
| **VIP / Atlas / Dojô (info)** | níveis, thresholds, rewards |
| **Torre Ninja** | state/floors/ranking; fight/sweep/auto = TOWER_LOCKED/AUTO_VIP_REQUIRED (**confirmado parte6**: conta não venceu 24-10) |
| **Social** | friends/lottery, leader/use, referrals, grow-fund |
| **Recompensas** | daily (chest/exp/checkin/bag/silver), seven-day, mensal, milestones, quest, level-rush |
| **Home** | unlocks, fragments/synthesize, leader-skill, event-calendar, energy |
| **Guilda/Aldeia** | ciclo completo (criar/doar/elevar/facilities/emblems/lab/eventos/ranking/membros) |
| **Rankeado Fim de Semana** | status/pool/defense/ranking, janela, tiers, attempts, rewards |
| **Duelo 5v5 (PvP)** | challenge→match→pick/ready/sync, melhor-de-5, **combate com fórmula medida** |
| **Combate (duelo)** | `dano = attack × multSkill × 1050/(1050+effArmor) × random`; crit = ×criticalMultiplier. Validado 8/8 |
| **Loja / Gacha** | store trade, pack4, **banner 10-pull** (1×5★ garantido + 9×4★, pity, flags) MEDIDO parte6 |
| **Batalha (jornada)** | start + phases/resolve + **resolve-remaining** (auto, todas as ondas) |
| **Diversos** | daily-limits panel/raid, heartbeat, rank-rewards, **position-rewards** (ranqueada semanal), **promo codes** (FELIZNATAL), battle-profile |

---

## 🟡 B. Funciona, mas com parte aproximada

| Item | Aproximado | Nota parte6 |
|---|---|---|
| **Combate PvE (jornadas)** | Motor do battles.py (K=5820, tabela mista) **não unificado** com o `combat.py` do duelo (K=1050) | **RESOLVIDO o porquê**: parte6 (nv110) prova que o combate **escala com nível de skill** — especiais maxados dão multiplicador ~**2×** (Jugo 0.99→2.02, Shikamaru 1.00→2.00). Não é um K único; depende do nível do skill, que **não aparece nos logs**. Por isso não dá pra unificar sem inventar |
| **Cadência do especial (duelo)** | Fury +10/ação, especial aos 100 | Não afeta o vencedor |
| **Pets enchant/speed — distribuição** | sobe~60/mantém~30/cai~10 | — |
| **Banner — taxa de featured** | ~0.35 (3/10 dos 5★ medidos) | 10-pull e 5★ garantido são medidos; só a taxa featured é aprox |
| **Survival — oponente bot** | faixa de poder aprox | — |

---

## 🔴 C. Bloqueado — precisa de captura de SUCESSO

| Sistema | Estado | Captura necessária |
|---|---|---|
| ~~Promote de pet~~ ✅ | **FECHADO (parte7)** via MountPromoteConfig | — |
| ~~Reino Fantasma~~ ✅ | **FECHADO (parte9)**: batalha roda com BossData_Cure* (6 dificuldades); journeys/raid sweep (item12×130 medido) | — |
| ~~Guerra de Guilda~~ ✅ | **FECHADO (parte9)**: registration/config/membros/ranking/rewards medidos; map/attacks = NOT_MATCHED (cross-server) | batalha pareada (cross-server, não reproduzível solo) |
| **Altar — dano exato por golpe** 🟡 | Fluxo deposit→summon→attack + regras (renown 1000/parte, teto 25%, renown/hit 6-10) MEDIDOS; dano exato sinalizado | 1 ataque com altar completo (nunca completado nas capturas) |
| ~~Match Rankeado FDS~~ ✅ | **FECHADO (parte10)**: battle+pontos+tier medidos (win+25/loss-10 piso0); resultado por poder (combate exato server-side) | — |
| ~~Unificação combate PvE~~ ✅ | **BINÁRIO**: armadura confirmada (scale 5820, maxReduction 0.90); combat.py e battles.py unificados na mesma mitigação. O binário confirma que o cliente NÃO calcula dano (servidor calcula) → multSkill empírico fica aproximado por natureza | — |

---

## ❓ D. Confirmados em parte6

| Modo | Resposta |
|---|---|
| **Torre acima do 1** | Existe; **gated** por vencer campanha 24-10 (TOWER_LOCKED). Auto = VIP4 + andar 30 |
| **Dojô Supremo série** | Existe; **gated** por vencer 11-10 (DOJO_LOCKED). formations (3 times) medido |
| **Ranqueada dia de semana** | É o **position-rewards** (reset sexta 23:59 BRT) — já medido |
| **Evento de Natal 2026** | É `store/trade-event:natal-2026` (loja; refresh manual desabilitado). event-calendar christmas já medido |
| **Montaria** | Ainda sem captura separada — confirmar se é sistema próprio ou é o speedLevel dos pets |
| **Arena (batalha)** | Ainda sem captura de batalha (só ranking/formação) |

---

## 🎯 O que ainda rende captura

1. **Promote de pet** bem-sucedido (reward) — rápido.
2. **Altar de Bijuu** com conta membro (raid).
3. **Reino Fantasma** batalha.
4. **Montaria / Arena** — confirmar e capturar bruto se existir.

> O combate PvE **não** é mais questão de captura nv110 (parte6 já tem) — é falta do nível de skill nos logs. Provável fechamento só pelo **binário IL2CPP** (config de skill power por nível).

---

*KS NEXUS. Atualizo a cada zip. Processei parte2–6 a 100%.*
