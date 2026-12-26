# NRL Server — Checklist de Teste In-Game

> Ordem recomendada de teste no cliente real, com o que observar em cada sistema.
> Marque ✅ se passou, ❌ se deu erro. Em erro: me manda o print + (se der) a resposta crua do endpoint.
> Antes de começar: **Manual Deploy** da última versão no Render e logar numa conta de teste.

---

## Bloco 0 — Base (login e estado)
- [ ] **Login / entrar na conta** — carrega sem travar; nível, gold, prata, energia aparecem certos.
- [ ] **Mochila** — itens listados; abrir baús funciona; vender item → prata entra.
- [ ] **Unlocks** — os sistemas liberados aparecem no menu conforme o nível.

## Bloco 1 — Personagens
- [ ] **Subir EXP** de um personagem → nível sobe pela curva; custo de prata bate.
- [ ] **Upgrade de estrela** → consome os itens/prata certos; estrela sobe.
- [ ] **Treinar skill** → pontos sobem, chance aplicada.
- [ ] **Decompose** (um personagem, estrela ≥4) → recebe clones (item 50) = base + sub-estrela.
- [ ] **Decompose em lote** → total dos clones bate; equipado bloqueia (ITEM_EQUIPPED).

## Bloco 2 — Spirits / Bijuu
- [ ] **Pesquisar spirit** (1000 prata) → recebe 1 item do pool.
- [ ] **Subir nível** do spirit → consome Pedra de Alma pela curva.
- [ ] **War-scream** (generate → confirm) → atributo aplicado.
- [ ] **Absorb** → exige receiver no nível máximo (RECEIVER_NOT_MAX se não).
- [ ] **Reivindicar pergaminho** (3 partes) → recebe o item certo.

## Bloco 3 — Pets
- [ ] **Decompose pet** → item 10 = floor(nível/1.7)+3.
- [ ] **Encantar** → bônus anda ±1 degrau (4.8/10/15.2…).
- [ ] **Speed-upgrade** → velocidade anda ±1 degrau (3.2/11.1/19…).
- [ ] **Promover** (pet 5★, talento ≥10) → sobe nível de promote, concede buff; consome item 998.
- [ ] **Fronteira das Bestas** — start/avançar estágio/checkpoints/reset.

## Bloco 4 — Runas / Home
- [ ] **Upgrade runa** (4→1) e **converter** (custo 4^nível).
- [ ] **Sintetizar fragmento** → vira personagem na estrela certa.
- [ ] **Leader-skill learn**, **energia comprar** (+120, custo escalando).
- [ ] **Event-calendar** (Natal) — status/claim.

## Bloco 5 — Recompensas
- [ ] **Daily**: baú, exp, check-in, bag, prata (com crítico).
- [ ] **Milestones / seven-day / mensal**.
- [ ] **Código promo** `FELIZNATAL` → item 13 ×2 (1x por conta).
- [ ] **Level-rush** (se o evento estiver ligado no config).
- [ ] **Rank-rewards / position-rewards** — recompensa por posição.

## Bloco 6 — Loja / Gacha
- [ ] **Loja normal** — comprar item, preço/estoque corretos.
- [ ] **Banner 10-pull** (token ou gold) → **10 personagens, 1× 5★ garantido**, flag de featured, pity atualiza.
- [ ] **Pack 4★** — abre o pacote certo.

## Bloco 7 — VIP / Atlas / Torre / Dojô
- [ ] **VIP** — overview calcula nível; claim diário dá energia + baú.
- [ ] **Atlas** — progresso sincroniza; claim libera recompensas dos thresholds.
- [ ] **Torre** — state/andares/ranking. (fight/sweep só liberam vencendo campanha 24-10.)
- [ ] **Dojô** — rewards/info/ranking/formações (série só libera vencendo 11-10.)

## Bloco 8 — Social
- [ ] **Amigos** — lista, pedidos, aliados, enviar/aceitar.
- [ ] **Loteria de amigos** (100 pts/giro), **leader/use** (10 pts, cap 200/dia).
- [ ] **Referrals** — resgatar código + marcos (3/5/10).
- [ ] **Grow-fund / community-rewards**.

## Bloco 9 — Batalha / Jornada
- [ ] **Campanha** — começar batalha, resolver onda a onda (`resolve`).
- [ ] **Resolver tudo** (`resolve-remaining`) — auto até o fim, recompensas acumuladas.
- [ ] **Reino Fantasma** — entrar (BossData_Cure*), bater a fase; **raid/sweep** depois de vencer (item 12).
- [ ] **Elite** — joga via jornada da campanha.
- [ ] **Survival** — estágios, oponente por stage.

## Bloco 10 — Guilda (testar como membro/líder)
- [ ] **Criar guilda** (1M prata ou 1k gold) / **entrar** (pedido) / **aprovar** / **sair** (cooldown 24h).
- [ ] **Doar** — prata (÷100 → fortuna) e **gold (1:1 → fortuna)**.
- [ ] **Elevar guilda** e **facilities** (custo fortuna).
- [ ] **Emblemas** (equipar), **Lab** (comprar buff — gated por renome).
- [ ] **Altar de Bijuu**: depositar as **5 partes certas** → **invocar** (Bijuu 1M HP) → **atacar** (cooldown 5min) → **damage-ranking**.
- [ ] **Guerra**: registrar time 10-15 → **mapa** (oponente/alvos) → **atacar alvo** → estrelas + recompensa (item 3130).

## Bloco 11 — PvP
- [ ] **Duelo 5v5** — desafiar → aceitar → escolher cartas por round → melhor-de-5 resolve.
- [ ] **Rankeado Fim de Semana** (dentro da janela Sex→Dom) — montar defesa → **atacar** → pontos (win +25 / loss -10) → tier atualiza.

---

## O que observar de modo geral (onde costuma dar bug)
1. **Shape da resposta**: a tela carrega os dados ou fica vazia/erro? Campo faltando = shape errada → me manda a resposta crua.
2. **Moedas/itens**: o custo debitou certo? A recompensa entrou na mochila?
3. **Gates/erros**: quando NÃO pode fazer algo, a mensagem de erro aparece certa (ex. TALENT_TOO_LOW, ATTACK_COOLDOWN)?
4. **Combate**: o resultado (vitória/derrota) e as recompensas vêm; os **números exatos de dano** são aproximados (esperado, servidor oficial calcula diferente).

## Como me reportar um erro
- Sistema + o que você fez + o que esperava vs o que aconteceu.
- Se der, a **resposta crua do endpoint** (dá pra ver no mitmproxy/console).
- Print da tela ajuda.

---

*KS NEXUS. Qualquer ❌, me manda que eu corrijo a shape/fluxo na hora.*
