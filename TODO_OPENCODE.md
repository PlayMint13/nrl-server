# TODO — o que falta religar (para o OpenCode)

Gerado 2026-12-21 por KS NEXUS. Escopo: tirar os `*_NOT_MEASURED` dos módulos novos, medindo
de artefato (não inventar). Hoje fechei o sistema de **equipamento** inteiro por este método;
use-o como modelo.

## Regra de ouro (não negociável)
Nada de offset/custo/curva/tabela/shape inventado. Cada valor dependente de build vem **medido**
de: (a) binário `libil2cpp.so`, (b) bundle Addressable, ou (c) captura ao vivo. Mantenha
`*_NOT_MEASURED` até ter o dado. "Desconhecido" ≠ zero real.

## Estado atual
PRONTO e medido: `journeys`/formações, `battles` (split de recompensa), `shop` (pack4),
`equipment` (runas, xp, upgrade-star — curva e silver medidos do binário hoje), `formation`,
`survival` (15 etapas; só a geração de oponente é bot determinístico), `bag` (shapes+venda),
`profile`, `store` (shapes; só refresh pendente), `events`/`atlas`/`vip` (shapes; configs pendentes).

PENDENTE: as tabelas/fórmulas/custos listados abaixo.

## As 3 fontes e como medir cada uma

### Fonte A — tabela/fórmula ESTÁTICA no binário (o caso do equipamento hoje)
Quando a regra é uma classe `static`/`*Rules`/`*Calculator` ou um array `static readonly`.
Receita (a mesma que usei hoje):
1. Achar a classe/método no dump: `grep -nE "class XxxRules|CustoXxx|GetXxx" /tmp/nrl_r2/out/dump.cs`.
2. Pegar o RVA do método (linha `// RVA: 0x...`). Métodos genéricos têm 2 RVAs (use o `object,object`).
3. Desmontar: `python3 scripts/disasm_r2.py 0x<RVA>` (helper em `/home/claude/apk_work/scripts/`;
   CODE_VA/CODE_OFF já setados; delta RVA→offset = 0x4000).
4. Ler constantes `double`/`float` do `.rodata`: VA = page(adrp) + offset(ldr); mapear VA→file
   offset pelos segmentos PT_LOAD do ELF e `struct.unpack('<d'/'<f')`.
5. **Validar** o resultado contra uma captura real antes de gravar. Ex. hoje: a curva bateu em
   L20=7392/L30=13150/L40=20740 e o silver em star3=7000/3+1=10000.

Exemplo real (equipamento, já no `equipment.py`):
- Curva: `ExpSystem<>.GetExpForLevelUlong` @0x4005314 → `round(300·1.028^(k-1)·M(k))`.
- Silver: `StarUtils.cctor` @0x268b180 monta `itemStars[]`/`characterStars[]` (struct
  `StarRequirements` de 24 bytes: silverPrice @0xC, powerBonus @0x10, maxLevel @0x4).

### Fonte B — ScriptableObject em bundle Addressable REMOTO (como os boss bundles)
Quando a classe é `: ScriptableObject` e é carregada por `LoadAsync`/Addressables (o `aa/` do APK
só tem `catalog.bin`; os bundles vêm do CDN/R2). Parsear com UnityPy + TypeTreeGenerator('6000.0.85f1')
carregando `libil2cpp.so` + `global-metadata.dat` de `/home/claude/apk_work/extract/` (mesmo
pipeline dos 350 boss bundles). Primeiro achar o endereço/URL no `catalog.bin` ou na string do LoadAsync.

### Fonte C — calculado no SERVIDOR OFICIAL (só captura resolve)
PvP, matchmaking, ranking, recompensas sorteadas, preços que o cliente não exibe offline. Não
está no cliente. Pedir ao dono uma captura do fluxo real (request+response) e medir dali.

---

## Pendências por sistema (alvo no dump.cs + primeiro passo)

### runes.py  (`/api/runes/*`)
- **RUNE_UPGRADE_TABLE_NOT_MEASURED** — custo/resultado de subir runa. Fonte A/B. Procurar
  `grep -nE "class Rune.*Upgrade|RuneUpgrade|class Rune.*Rules" dump.cs`. Se estático, disasm.
- **RUNE_CONVERT_TABLE_NOT_MEASURED** — regra de conversão entre runas. Mesmo caminho.
- **RUNE_RECOMMENDATIONS_NOT_MEASURED** — Fonte C (servidor calcula). Capturar `/api/runes/recommendations`.

### pets.py  (`/api/pets/*`)  — alvos nomeados no header
- **DECOMPOSE_FORMULA_NOT_MEASURED** → classe `DecomporPetRewardCalculator` (static, dump linha ~57375).
  Fonte A: disasm os métodos dessa classe.
- **ENCHANT_TABLE_NOT_MEASURED** → `PetEnchantData` (dump ~142825) + `PetBossDifficultyConfig` (~105165).
  Fonte B provável (ScriptableObject). Parsear o bundle de pets/enchant.
- **INHERIT_TABLE_NOT_MEASURED**, **PROMOTE_TABLE_NOT_MEASURED**, **SPEED_CURVE_NOT_MEASURED** —
  procurar `Pet.*Inherit`/`Pet.*Promote`/`Pet.*Speed` no dump; A se estático, senão B.

### bag.py  (`/api/bag/*`)
- **BAG_EXPANSION_COST_NOT_MEASURED** → classe `BagExpandManager` (static, dump ~89076). Fonte A:
  disasm. (maxSlots=98 já medido na conta capturada.)

### store.py  (`/api/store/*`)
- **STORE_REFRESH_NOT_MEASURED** → `StoreRefreshFlow` (static ~98768) + `StoreConfig : ScriptableObject`
  (~7905) / `StoreConfigRegistry` (~7957). Disasm StoreRefreshFlow; se ler do StoreConfig, Fonte B.

### tower.py  (`/api/tower/*`)  — hoje state.enabled=false, tudo stub
- floors / attempt-cost / chest / sweep / auto-fight / ranking / replays. Procurar `Tower.*Config`/
  `Tower.*Rules` no dump (não achei classe óbvia → provável Fonte C: ranking/replays são servidor).
  Começar capturando `/api/tower/state` e `/floors` numa conta que tenha a torre liberada.

### dojo.py  (`/api/dojo/*`)  — formações OK; resto stub
- ranking / rewards / series → Fonte C (matchmaking e ranking no servidor). Capturar uma série real.

### duel5.py  (`/api/duel5/*`)  — PvP, tudo stub
- pool / session / match / round → Fonte C. Capturar uma partida 5v5 completa (todas as chamadas).

### vip.py  (`/api/vip`)
- **VIP_REWARDS_NOT_MEASURED** → procurar `Vip.*Config`/`Vip.*Rewards` no dump; se ScriptableObject,
  Fonte B; se vier da API, capturar `/api/vip` numa conta VIP.

### atlas.py  (`/api/atlas/*`)
- **ATLAS_REWARDS_CONFIG_NOT_MEASURED** → `AtlasRewardsConfigResponse` é DTO de resposta (dump ~193034)
  → Fonte C. Capturar o endpoint de config do atlas.

### events.py  (`/api/event-calendar`, energy)
- **EVENT_CALENDAR_NOT_MEASURED** → Fonte C (calendário vem do servidor). Capturar.
- **ENERGY_PURCHASE_NOT_MEASURED** → custo de comprar energia. Procurar `Energy.*Config` no dump;
  se o cliente exibe o custo, é A/B; senão capturar.

### survival.py  (quase pronto)
- **opponentPower** (fórmula) e **renewalsPerDay** (limite) não medidos. Se existir
  `data/official/survival_settings.json {"renewalsPerDay":N}` já é usado. Medir a fórmula de poder
  procurando `Survival.*Power`/`OpponentPower` no dump (Fonte A), ou capturar.

---

## Prioridade sugerida
1. **Fonte A rápida (binário, sem depender do dono):** bag expansion, pets decompose, store refresh,
   runes upgrade/convert, energy purchase. Mesma técnica do equipamento — dá pra fechar sozinho.
2. **Fonte B (bundle):** pets enchant/inherit/promote, store config. Precisa achar o bundle no CDN.
3. **Fonte C (captura do dono):** duel5, dojo, tower, atlas, vip, event-calendar, runes
   recommendations. Montar uma lista única de capturas pra pedir de uma vez.

## Ferramentas no repo/ambiente
- `scripts/disasm_r2.py` — desmontador ARM64 (Capstone) com anotação de strings/chamadas.
- Dump: `/tmp/nrl_r2/out/` (dump.cs, script.json, stringliteral.json). SO: `/tmp/nrl_r2/libil2cpp.so`.
- Metadata/so p/ UnityPy: `/home/claude/apk_work/extract/` (arm64-v8a/libil2cpp.so, global-metadata.dat).
- Catálogos oficiais: `server/data/` e `server/data/official/`.
