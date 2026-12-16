# NRLegends 3.3.2 — Combate: config do servidor e multiplicadores observados

Gerado em 16/12/2026. Jogo: **NRLegends 3.3.2** (versionCode 539, pacote `com.QuantumGames.NinjaServidorNaruto`).

## Resposta curta

**A config de combate do servidor não é pública.** As rotas de batalha da API (`/api/battles/*`) respondem **401 Unauthorized**, e as coleções de combate do Firestore (`battle_config`, `combat_config`, `skill_rules`, `damage_rules`) respondem **403**. O que é público é a config de progressão/modos (`game_configs`), o `stat-rules` e o catálogo de personagens — nenhum deles traz a fórmula de dano ou os multiplicadores por skill.

O que dá para afirmar com números, a partir de **8 replays públicos do FAQ** (RANK/PvP, nível 110, 5★, 319 golpes com atributo de Ataque e 235 curas brutas):

- **Básicas:** ~**0,73×** o Ataque por golpe (faixa das skills: 0,68×–0,76×).
- **Especiais de alvo único:** mediana **1,03×** (faixa 0,78×–1,69×).
- **Especiais em área:** mediana **1,06× por alvo** (0,82×–1,09×).
- **Curas:** `AllHeal` ~**0,50×**; `CureBasic` ~**0,89×**; `Cure` ~**1,10×**; `Tsunade_Byakugou` ~**1,27×** o Ataque por alvo.
- **Crítico:** **4,7%** observado (15/319), contra **5,0%** teóricos = Crítico 0,55 − Tenacidade 0,50. Dano crítico **×1,7**.
- **Defesa:** com Defesa 20–144 não houve efeito monotônico (correlação ≈ -0,06); o cap de 60% do FAQ é autoritativo, mas a curva exata é server-side.
- **Armadura:** em **312/319** golpes a Quebra já superava a Armadura; não foi possível medir a curva. A correlação de −0,10 é compatível com “quebra maior que armadura aumenta o dano”.

> Importante: o cliente **não calcula dano**. Ele apenas reproduz `damage`, `heal`, `isCritical` e `isMiss` enviados pelo servidor. As replays são a única evidência numérica pública do resultado do cálculo do servidor.

## 1. Onde procurei a config de combate (mesma fonte do `stat_rules.json`)

O `stat_rules.json` vem de `GET https://ninja-api.nrlegends.com/api/characters/stat-rules`. Procurei rotas equivalentes de combate/skills e as coleções do Firestore usadas pelo cliente.

> Todas as chamadas foram feitas com `User-Agent: UnityPlayer/6000.0.85f1 (UnityWebRequest/1.0, libcurl/8.10.1-DEV)` e os headers `x-client-platform: android` e `x-client-version: 3.3.2`. Sem esses headers a API responde **403 `CLIENT_NOT_ALLOWED`** até em `/health` — isso é gate de cliente, não permissão de combate.

| Rota / coleção | Status | Leitura |
|---|---:|---|
| `GET /api/health` | 200 | público |
| `GET /api/characters` | 200 | público |
| `GET /api/characters/stat-rules` | 200 | público — fonte do stat_rules.json |
| `GET /api/characters/6155` | 200 | público |
| `GET /api/server/list` | 200 | público |
| `GET /api/leader-skill/catalog` | 200 | público — passivas de líder |

| Rota de combate | Status |
|---|---:|
| `GET /api/battles/config` | 401 |
| `GET /api/battles/rules` | 401 |
| `GET /api/battles/skills` | 401 |
| `GET /api/battles/skill-config` | 401 |
| `GET /api/battles/skill-upgrade-config` | 401 |
| `GET /api/battles/damage` | 401 |
| `GET /api/battles/combat-config` | 401 |
| `GET /api/battles/skill-values` | 401 |
| `GET /api/battles/stats` | 401 |
| `GET /api/battles/formula` | 401 |
| `GET /api/battles/active` | 401 |
| `GET /api/battles/history` | 401 |
| `GET /api/runtime-config/client` | 401 |
| `GET /api/leadership/config` | 401 |
| `GET /api/journeys/config` | 401 |
| `GET /api/server/status` | 401 |
| `GET /api/server/time` | 401 |
| `GET /api/nickname/cost` | 401 |
| `GET /api/duel5/pool` | 401 |
| `GET /api/weekend-ranked/status` | 401 |
| `GET /api/skills` | 404 |
| `GET /api/skills/catalog` | 404 |
| `GET /api/skills/upgrade` | 404 |
| `GET /api/skills/config` | 404 |
| `GET /api/skills/rules` | 404 |
| `GET /api/skills/values` | 404 |
| `GET /api/characters/6155/skills` | 404 |
| `GET /api/characters/skill-values` | 404 |
| `GET /api/characters/skill-rules` | 404 |
| `GET /api/config` | 404 |
| `GET /api/config/versao` | 404 |
| `GET /api/data/character_kits_overrides.json` | 404 |
| `GET /api/game-configs` | 404 |
| `GET /api/versions` | 404 |

No Firestore do projeto `ninja-servidor-naruto`:

| Caminho | Status |
|---|---:|
| `listCollectionIds raiz` | 403 |
| `coleção config` | 403 |
| `config/versao` | 200 |
| `game_configs (46 docs)` | 200 |
| `battle_config` | 403 |
| `combat_config` | 403 |
| `battle_rules` | 403 |
| `skill_rules` | 403 |
| `damage_rules` | 403 |
| `game_configs/battle_rules` | 404 |
| `game_configs/combat` | 404 |
| `game_configs/damage` | 404 |
| `game_configs/skills` | 404 |
| `game_configs/skill_values` | 404 |

**Conclusão:** não existe config de combate pública. As rotas que calculam dano/skill são autenticadas (401) e as coleções de combate são negadas (403). O que existe publicamente é:

- `game_configs` (46 documentos): progressão, `skill_upgrade`, `skills_catalog`, `duel5`, `fronteira_config`, `bijuu_*`, `boss_global`, `weekend_ranked` etc.
- `config/versao`: versão mínima/manutenção.
- `characters/stat-rules`, `characters`, `characters/{id}` e `leader-skill/catalog` na API.

### 1.1 O que a config pública de skills realmente contém

- **`skill_upgrade`**: nível máximo 12, `basePoints` 175, `growthPerLevel` 0,04; bônus por nível de **0% (nv.1) a 44% (nv.12)**; chances de upgrade **60% (×1), 30% (×2) e 10% (×5)**; itens por skill. **Não** contém multiplicador de dano.
- **`skills_catalog`**: 7 passivas de líder (Armadura, Quebra, Vida, Precisão, Evasão, Crítico, Tenacidade), com valores 8/16/34/70 (ou 300/600/1200/2500 para Vida). **Não** contém dano de skill ativa.
- **`duel5`**: `rageRound` 10, `rageMultiplier` **1,5**, `maxRoundsPerFight` 30 — confirma a regra do FAQ de +50% na rodada 10 do Duelo de 5.

## 2. Regras oficiais (texto do FAQ, sem alteração)

> A defesa reduz o dano recebido até no máximo 60%. Quanto mais defesa, menor o ganho de cada ponto extra.

> O golpe crítico causa 1,7× o dano. A chance real é o Crítico de quem ataca menos a Tenacidade de quem recebe.

> A armadura do alvo menos a quebra do atacante é o que segura o dano. Quebra maior que a armadura AUMENTA o dano que o alvo recebe.

> Toda skill é um multiplicador do Ataque.

> Em PvP (Ranking, Arena, Dojo), a partir da rodada 15 todo golpe causa o dobro de dano; no Duelo de 5 começa na rodada 10 e o golpe sai 50% mais forte.

> O especial entra a cada 3 rodadas.

> Limite de 30 rodadas; se chegar lá, vence quem tiver maior % de vida total.

## 3. Fórmulas e constantes

### 3.1 Modelo provável

```text
dano = ATAQUE × M_skill × F_armadura(armadura − quebra) × F_defesa(defesa)
       × (1 + bônus) × variação

ef = armadura_do_alvo − quebra_do_atacante

F_armadura: se ef > 0:  1 − min(cap_armadura, ef/(ef + escala))
             se ef < 0:  quebra maior que armadura AUMENTA o dano
                         (o FAQ não publica a curva; hipótese: 1 + |ef|/escala)

F_defesa:   1 − min(0,60, def/(def + K))
            (o FAQ fixa o cap em 60%; K é server-side)

crítico:    chance = max(0, Crítico_do_atacante − Tenacidade_do_alvo)
            dano × 1,7

cura:       cura = ATAQUE × M_cura × (1 + Curado/100)
            × (1 + bônus_de_cura_recebida − redução_de_cura_recebida)
```

### 3.2 Constantes extraídas do cliente (IL2CPP)

| Config | Valores | Papel |
|---|---|---|
| `HitEvasionConfig` | min 0,05; max 0,70; scale **5820** | caps de evasão/acerto |
| `CriticalConfig` | baseCap 0,20; bonusCap 0,70; scale **5820** | caps de crítico |
| `ArmorConfig` | scale **5820**; minMultiplier 0,0; maxReduction **0,90** | cap de Armadura (90%) |

O `DefaultBattleBonusConfig..cctor` inicializa esses três blocos. **Atenção:** o cap de 0,90 é de **Armadura**; o FAQ fala de **60% para Defesa**. São camadas diferentes — não é uma contradição direta, mas também não confirma a curva de Defesa.

### 3.3 O que os dados dizem sobre Defesa e Armadura

- **Defesa observada:** 20 a 144. Correlação entre Defesa e dano residual (dentro da mesma skill/atacante): **-0,060** — praticamente nula.
- **Melhor ajuste** por MAD: **K = 600** (MAD 0,0787). Mas K=1000 (MAD 0,0810) e K=5820 (MAD 0,0827) ficam praticamente empatados. **Os dados não separam a curva.**
- **Armadura:** 312/319 golpes com Quebra ≥ Armadura; só **7** com Armadura não penetrada. Correlação residual **-0,102**.
- O ruído entre golpes idênticos é de **6–20%**, maior do que o efeito de Defesa nessa faixa. Para medir a curva seria preciso um experimento controlado (mesmo atacante, mesma skill, Defesa variando em saltos grandes).

## 4. Multiplicadores por skill (dano ÷ Ataque, crítico normalizado para 1,7×)

`n` = golpes observados. `mediana` = 50º percentil; `p25–p75` = faixa central. A coluna **corrigido** aplica a hipótese de Defesa com escala 5820 (correção < 2,5% nesta faixa); **não** é a config do servidor.

| Skill | Tipo | Alvo | n | Mediana | p25–p75 | Corrigido (hip.) |
|---|---|---|---:|---:|---:|---:|
| `Action_Folha` | Básica | SINGLE | 22 | **0,746×** | 0,647–0,773 | 0,749× |
| `Action_Water` | Básica | SINGLE | 22 | **0,749×** | 0,660–0,807 | 0,755× |
| `DashDirectStrike_` | Básica | SINGLE | 22 | **0,751×** | 0,675–0,796 | 0,757× |
| `Action_Hot` | Básica | SINGLE | 18 | **0,703×** | 0,685–0,750 | 0,706× |
| `Action_GaaraShuriken` | Básica | SINGLE | 14 | **0,680×** | 0,601–0,752 | 0,685× |
| `Action_Kunai` | Básica | SINGLE | 11 | **0,760×** | 0,617–0,850 | 0,775× |
| `Action_JirayaHeroi` | Especial | AOE | 33 | **1,093×** | 0,874–1,291 | 1,101× |
| `ActionData_Investigation` | Especial | SINGLE | 24 | **1,146×** | 0,973–1,289 | 1,154× |
| `Action_TemariSpecial` | Especial | AOE | 18 | **0,822×** | 0,733–0,957 | 0,831× |
| `ActionData_NarutoSennin` | Especial | AOE | 15 | **1,069×** | 0,993–1,107 | 1,073× |
| `Action_Hashirama` | Especial | SINGLE | 15 | **1,027×** | 0,937–1,115 | 1,031× |
| `Action_ItachiSusanooShuriken` | Especial | SINGLE | 15 | **0,777×** | 0,725–0,906 | 0,780× |
| `ActionData_ShinraTensei` | Especial | AOE | 14 | **0,817×** | 0,785–0,907 | 0,820× |
| `Action_Tigre` | Especial | SINGLE | 11 | **1,691×** | 1,566–1,727 | 1,697× |
| `ActionData_Kakashi` | Especial | SINGLE | 10 | **0,972×** | 0,929–1,144 | 0,977× |
| `ActionData_SusanooArrow` | Especial | SINGLE | 7 | **1,369×** | 1,262–1,505 | 1,381× |
| `Action_InoConfusion` | Especial | SINGLE | 5 | **1,012×** | 0,949–1,043 | 1,026× |
| `Action_ShisuiSpecial` | Especial | AOE | 5 | **1,055×** | 0,992–1,088 | 1,059× |
| `Action_Kushina` | Especial | SINGLE | 4 | **1,249×** | 1,139–1,365 | 1,259× |
| `ActionData_Konan` | Especial | SINGLE | 3 | **1,003×** | 0,939–1,110 | 1,013× |
| `(DOT/queimadura)` | Básica | DOT_TICK | 29 | **0,268×** | 0,234–0,308 | 0,272× |

Amostras pequenas (n=1), só para registro: `Action_ShisuiBasic` 0,770× e `New_MinatoActionData` 1,549×.

**Leitura:** as básicas convergem para ~0,73× (0,68–0,76×). As especiais ficam em ~1,03× no alvo único (0,78–1,69×) e ~1,06× por alvo em área (0,82–1,09×). A dispersão entre skills é real; a dispersão dentro da mesma skill (p25–p75) é o ruído de 6–20%.

## 5. Curas (cura bruta ÷ Ataque)

Usei `healRolled` (cura antes do teto de HP), não `heal` (cura efetiva). A coluna “efetiva” mostra o quanto entrou de fato, em média.

| Skill | Tipo | n | Mediana | p25–p75 | Efetiva (mediana) |
|---|---|---:|---:|---:|---:|
| `ActionData_AllHeal` | Especial | 114 | **0,498×** | 0,457–0,560 | 0,457× |
| `ActionData_CureBasic` | Básica | 51 | **0,887×** | 0,801–0,985 | 0,869× |
| `Tsunade_Byakugou_Action` | Especial | 28 | **1,272×** | 1,190–1,401 | 1,228× |
| `ActionData_Cure` | Básica | 13 | **1,104×** | 1,016–1,234 | 1,104× |
| `ActionData_AllHeal` | Básica | 11 | **0,485×** | 0,459–0,546 | 0,434× |
| `ActionData_Cure` | Especial | 7 | **1,198×** | 1,093–1,266 | 1,104× |

**Leitura:** `AllHeal` cura ~0,50× o Ataque por alvo; `CureBasic` ~0,89×; `Cure` ~1,10×; `Tsunade_Byakugou` ~1,27×. O `Curado` soma pontos percentuais diretos (o texto do cliente diz: “+10 Curado = +10% de cura recebida”).

## 6. Crítico, evasão e mitigação

- **Crítico:** 15 críticos em 319 golpes = **4,70%**. Todos os atacantes tinham Crítico 0,55 e todos os alvos Tenacidade 0,50 → esperado **5,00%**. Bate dentro do ruído; a fórmula `chance = Crítico − Tenacidade` é confirmada.
- **Dano crítico:** ×1,7, confirmado pelo FAQ e por `criticalMultiplier: 1.7` em todos os snapshots.
- **Evasão/Precisão:** 8 misses em 490 alvos = **1,63%**, com Evasão 0,10 e Precisão 0,10. A subtração simples daria 0%; a fórmula exata de acerto/evasão não é pública. Fica como ponto aberto.
- **Redução de dano (`damageReduction`):** 0 em todos os snapshots analisados; não há dados para medir essa camada.
- **PvP:** a partir da rodada 15 o dano dobra (Ranking/Arena/Dojo); no Duelo de 5, a partir da rodada 10 o golpe sai 50% mais forte (`duel5.rageMultiplier = 1,5`).

## 7. Atributos: nível e estrela (fonte pública `stat-rules`)

Crescimento por nível (fração da base por nível, conforme `characters/stat-rules`):

| Atributo | Crescimento por nível |
|---|---:|
| Ataque | +7,77% |
| HP | +7,55% |
| Defesa | +2,00% |
| Armadura | +5,00% |
| Quebra de Armadura | +5,00% |

Multiplicadores de estrela (Ataque/HP):

| Estrela | Multiplicador | HP |
|---|---:|---:|
| 2★ | 1,0000× | 1,0000× |
| 2.1★ | 1,0300× | 1,0300× |
| 3★ | 1,4193× | 1,3095× |
| 3.1★ | 1,4329× | 1,3221× |
| 4★ | 1,9745× | 1,6808× |
| 4.1★ | 2,0642× | 1,7572× |
| 4.2★ | 2,1540× | 1,8336× |
| 5★ | 2,9681× | 2,3311× |
| 5.1★ | 3,0868× | 2,4243× |
| 5.2★ | 3,2055× | 2,5176× |
| 5.3★ | 3,3243× | 2,6108× |
| 6★ | 3,4430× | 2,7041× |

> O FAQ diz “+12% de vida e +4,5% de ataque por nível”, mas a API pública usa **+7,55% HP** e **+7,77% Ataque** por nível. Os dois textos divergem; para cálculo, use a API (`stat-rules`), que é o valor numérico que o jogo consome.

## 8. Limitações

- A config exata de combate é server-side: /api/battles/* = 401 e Firestore battle_config/combat_config/skill_rules = 403.
- As replays públicas são RANK/PvP, nível 110, 5★; os multiplicadores observados podem incluir modificadores de PvP e não valem necessariamente para PvE.
- O cliente não calcula dano; ele apenas reproduz dano/cura/crítico/miss enviados pelo servidor.
- O tutorial usa PrologueKit com números fixos/roteirizados e não serve para calibrar a fórmula.
- A variação de 6–20% entre golpes idênticos limita a precisão a ±1 casa decimal.

## 9. Arquivos salvos em Downloads

| Arquivo | Conteúdo |
|---|---|
| `/storage/emulated/0/Download/NRLegends_relatorio_combate.md` | este relatório |
| `/storage/emulated/0/Download/NRLegends_combate.json` | regras, constantes, fórmulas, tabelas de skills/curas/crítico e análise de Defesa/Armadura |
| `/storage/emulated/0/Download/NRLegends_config_servidor.json` | dump da config pública: 46 documentos de `game_configs`, `config/versao`, `stat-rules`, catálogo de 207 personagens, catálogo de passivas e status de todas as rotas testadas |
| `/storage/emulated/0/Download/NRLegends_dados/` | dados brutos: `faq_default.json`, `replay_events.json`, `combat_analysis.json`, `stat_rules.json`, `characters.json`, `skill_upgrade.json`, `skills_catalog.json`, `duel5.json`, as 8 replays em `replays/` e os bundles brutos em `bundles/` |

## 10. Fontes

- 8 bundles públicos faq_replay_free_0..3 e faq_replay_top_0..3 (Addressables/CDN)
- FAQ do jogo (faq_default.json) e texto de ajuda de batalha extraído do global-metadata.dat
- Tipos e constantes do cliente IL2CPP (HitEvasionConfig, CriticalConfig, ArmorConfig, DefaultBattleBonusConfig)
- API pública: /api/characters/stat-rules, /api/characters, /api/leader-skill/catalog
- Firestore público: game_configs (46 docs) e config/versao
