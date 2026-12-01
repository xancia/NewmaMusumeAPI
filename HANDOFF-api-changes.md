# Handoff: NewmaMusumeAPI changes (2026-12-01)

**Audience:** whoever updates `umaguide_clone` to consume the new `latest-data` JSON.
**Status:** all changes are uncommitted on `main` in `NewmaMusumeAPI`. Global `latest-data/` has been regenerated with `python export_data.py`; `latest-data-jp/` has **not**.

There are two API changes:

1. **Evolution skill links (new fields):** skills and characters now say which evo skill belongs to which card and which skill it evolves from. Nothing breaks if you ignore them.
2. **Effect type names (changed values):** `effects[].type` no longer emits `TypeN` placeholders. ⚠️ **This breaks frontend string matching** unless two maps are re-keyed first (see [§2.2](#22-frontend-impact-must-fix-before-copying-the-new-data-in)).

---

## Do this before copying the new data into the frontend

| # | What | Where | Why |
|---|---|---|---|
| 1 | Re-key the effect type maps from `TypeN` to the new API names, and keep the `TypeN` keys too | `docs/.vitepress/theme/utils/dataService.ts:478` (`effectTypeMap`), `scripts/export_global_data.py:49` (`_SKILL_EFFECT_TYPE_MAP`) | About 20 checks match on the labels these maps produce. Without this, they all silently stop matching. |
| 2 | Re-key the labels in the evolved-skills guide | `docs/.vitepress/theme/components/EvolvedSkillsGuide.vue:116-131` (`effectTypeLabels`) | Same rename. Cosmetic only: the raw names show through. |
| 3 | Add `"Gate"` to the deck-skills category filter | `docs/.vitepress/theme/composables/useDeckSkills.ts:84` (`categoryOptions`) | 5 skills moved from `Debuff` to `Gate` and would otherwise match no category filter. |
| 4 | *(Optional)* Derive evo pairings from the API instead of the GameTora scrape | `scripts/build-evolved-skills.py` | The API data is now authoritative and matches the scrape 100%. See [§1.3](#13-validation). |

---

## 1. Evolution skill links (new fields)

Evolution skills use 9-digit IDs (e.g. `100101111`). Before this change, nothing in the API tied them to a card or to the skill they evolve from.

### 1.1 `TerumiSimpleSkillData`: 3 new fields

These are set **only** on evolution skills. Every other skill has `null`.

| Field | Type | Meaning | Example (Gluttonous Ruler) |
|---|---|---|---|
| `evolvedFromSkillId` | `int \| null` | The skill it evolves from | `201351` (Gourmand) |
| `evolutionCardId` | `int \| null` | Card that owns this evolution. Matches `TerumiCharacterData.cardId`. | `100101` (Special Week [Special Dreamer]) |
| `evolutionNeedRank` | `int \| null` | Potential level that unlocks it (`3` or `5`) | `3` |

There is no reverse field (base skill → evolutions), because one base skill can evolve into different skills on different cards. To build it, filter the skills where `evolvedFromSkillId === baseId`.

### 1.2 `TerumiCharacterData`: 1 new field

```json
"evolutionSkills": [
  { "skillId": 100101111, "baseSkillId": 201351, "needRank": 3 },
  { "skillId": 100101211, "baseSkillId": 200511, "needRank": 5 }
]
```

- The field is always present. It's an empty array for cards with no evolutions (currently none: all 118 cards have exactly 2).
- Entries are sorted by `needRank`.
- `baseSkillId` is nullable in the type, but it's never null in the current data.
- Evolution skill IDs are **not** added to the existing `skillIds` string or to `potentialSkills`.
- `GET /api/TerumiCharacterData/{charaId}` returns the field too.

### 1.3 Validation

- **How the link is derived:** `skill_upgrade_description` gives evo skill → card + rank, but it has no base-skill column. The base is that card's potential skill at the same rank (`available_skill_set.need_rank`). `skill_data.group_id` does **not** link base and evolved skills.
- Every one of the 236 Global evo skills matches exactly one base skill.
- **Compared against `umaguide_clone`'s GameTora-scraped data:**
  - `EvolvedSkillsGuideData.json`: 232/232 entries agree (same base skill, same `charaId`).
  - `JP/EvolvedSkillsGuideDataJP.json`: all 236 entries that overlap with Global agree.
  - Zero disagreements.
- **4 evo skills are in the API but not yet in the Global guide.** They come from the 2 new cards:

  | Evo skill | ← Base skill | Card | Rank |
  |---|---|---|---|
  | 105701111 Soaring Steps | 202521 Beautiful Form | 105701 Mr. C.B. [Clear Bliss] | 3 |
  | 105701211 Spring from the Earth | 200641 Encroaching Shadow | 105701 Mr. C.B. [Clear Bliss] | 5 |
  | 106601111 1000% Output! | 202391 Givin' It 1000% | 106601 Twin Turbo [Turbo Engine! Full Throttle!] | 3 |
  | 106601211 Turbo's Leadin' the Charge! | 200531 Taking the Lead | 106601 Twin Turbo [Turbo Engine! Full Throttle!] | 5 |

### 1.4 What the API still doesn't provide

- **Evolution unlock conditions.** `skill_upgrade_condition` only has opaque `timing_type`/`count_type` codes. Keep using the scraped conditions in the guide data.
- **SP cost for evo skills.** It's still `needSkillPoint: 0`. `build-evolved-skills.py` already inherits the base skill's cost, and `evolvedFromSkillId` now makes that lookup direct.

---

## 2. Effect type names (changed values)

`effects[].type` / `effects2[].type` used to be `TypeN` with an empty `displayText` for 13 ability types. Every type in the current Global data now has a name and a display text. **No `value` changed.**

### 2.1 Rename table

| ability_type | Old `type` | **New `type`** | New `displayText` example | Frontend label today (`dataService.ts`) |
|---|---|---|---|---|
| 6 | `Type6` | `Runaway` | `Runaway` | Runaway |
| 8 | `Type8` | `Field of View` | `Field of View +15` / `-10` | Increase FOV |
| 10 | `Type10` | `Start Reaction Time` | `Start Reaction Time ×0.4` | Improve Start Reaction Time |
| 13 | `Type13` | `Rushed Duration` | `Rushed Duration +5` | Increase Rush Time |
| 14 | `Type14` | `Fixed Start Reaction Time` | `Start Reaction Time set to 0.085s` | Increase Start Delay |
| 21 | `Type21` | `Current Speed` | `Current Speed -0.05` | Decrease Current Speed |
| 22 | `Type22` | `Current Speed Surge` | `Current Speed Surge +0.35` | Increase Current Speed |
| 28 | `Type28` | `Lane Change Speed` | `Lane Change Speed +0.035` | Increase Lane Movement Speed |
| 29 | `Type29` | `Rushed Chance` | `Rushed Chance -3` | Increased Rush Chance |
| 32 | `Type32` | `All Stats Up` | `All Stats +10` | All Stats Increase |
| 35 | `Type35` | `Avoid Being Surrounded` | `Avoid Being Surrounded` | Change Lane |
| 37 | `Type37` | `Activate Rare Skills` | `Activate 2 Rare Skills` | Use Random Gold Skills |
| 501–503 | `Type501`–`Type503` | `Racing Carnival Bonus` | `Racing Carnival Bonus` | `Type501`–`Type503` (passed through) |

These names are **unchanged**: `Speed Stat`, `Stamina Stat`, `Power Stat`, `Guts Stat`, `Intelligence Stat`, `Stamina Recovery`, `Target Speed`, `Acceleration`.

A few value notes:

- **Type 10** is a *multiplier* on start delay: `0.4` = faster start, `1.5` = slower (Gatekept).
- **Type 14** *sets* start delay in seconds (natural range is 0–0.1).
- **Types 13 and 29** have no unit in the display text, because the unit (seconds vs %) wasn't confirmed.
- **Type 35's** value (`0.5`) has unknown semantics, so its display text omits it.
- **Racing Carnival** values are placeholders (`1`). The real percentages are filled into the skill description at runtime.

**Sign fix:** negative values used to display as `Speed +-40` / `Stamina Recovery +-0.01` (95 effects). They now display as `Speed -40`. This affects the unchanged types above too, since `dataService.ts` passes their `displayText` through.

Any future unknown type still comes through as `TypeN` with `displayText: ""`.

### 2.2 Frontend impact (must fix before copying the new data in)

The frontend never uses the API's `type` directly. It maps `TypeN` → its own label, then matches on that label. With the new data, the `TypeN` lookups miss, effects keep the API names, and every check below silently stops matching:

- **`utils/skillUtils.ts:2145-2213`:** `Increase FOV`, `Increase Lane Movement Speed`, `Decrease Current Speed`, `Increase Current Speed`, `Increase Rush Time`, `Change Lane`, `Improve Start Reaction Time`, `Increase Start Delay`, `Runaway`, `Use Random Gold Skills`, `Increased Rush Chance`, `All Stats Increase`
- **`utils/skillMappings.ts:107, 130, 184, 191`:** debuff effect types, FOV, lane movement
- **`components/SkillList.vue:336`, `components/SkillZonePicker.vue:257`:** lane-movement check
- **`composables/useDeckSkills.ts:103`:** without the `Increase Lane Movement Speed` match, **every `Lane Effect` skill is shown as `Current Speed`**
- **`scripts/export_global_data.py:49-71`:** SQLite export labels and `_NO_VALUE_TYPES`

**Least-change fix:** add the new API names as extra keys next to the existing `TypeN` keys in both maps. Every downstream check and display text then stays exactly as it is today, because `normalizeEffect` rebuilds `displayText` from the mapped label. Keep the `TypeN` keys, since JP data still needs them ([§4](#4-jp-types-that-are-still-unmapped)).

```ts
// docs/.vitepress/theme/utils/dataService.ts — add to effectTypeMap
"Field of View": "Increase FOV",
"Start Reaction Time": "Improve Start Reaction Time",
"Rushed Duration": "Increase Rush Time",
"Fixed Start Reaction Time": "Increase Start Delay",
"Current Speed": "Decrease Current Speed",
"Current Speed Surge": "Increase Current Speed",
"Lane Change Speed": "Increase Lane Movement Speed",
"Rushed Chance": "Increased Rush Chance",
"All Stats Up": "All Stats Increase",
"Avoid Being Surrounded": "Change Lane",
"Activate Rare Skills": "Use Random Gold Skills",
// "Runaway" already matches. "Racing Carnival Bonus" can pass through or get its own label.
```

Add the same entries to `_SKILL_EFFECT_TYPE_MAP` in `scripts/export_global_data.py`.

If you'd rather adopt the API wording site-wide, drop the map entries and update the string checks listed above instead. The wording isn't the same: `Change Lane` vs `Avoid Being Surrounded`, `Use Random Gold Skills` vs `Activate Rare Skills`, and so on.

**`components/EvolvedSkillsGuide.vue:116-131`:** `effectTypeLabels` is keyed by `Type8/10/21/22/28/32` and reads the *raw* API types stored in `EvolvedSkillsGuideData.json`. After `build-evolved-skills.py` is re-run, re-key those entries to `Field of View`, `Start Reaction Time`, `Current Speed`, `Current Speed Surge`, `Lane Change Speed` and `All Stats Up`.

Note that its `Type8` label is `"Decrease FoV"`, but type 8 can be positive (Clairvoyance `+15`). `dataService.ts` calls the same type `"Increase FOV"`.

---

## 3. `skillCategory` changes

The type-10 category logic assumed a negative value meant a faster start. In fact the value is a multiplier, so every start skill was labeled `Debuff`. That's now fixed.

| skillId | Skill | Old | New |
|---|---|---|---|
| 200431 | Concentration | Debuff | **Gate** |
| 200432 | Focus | Debuff | **Gate** |
| 100201111 | Fully Focused | Debuff | **Gate** |
| 102602211 | Perfect Boost | Debuff | **Gate** |
| 103102111 | Perfect ♪ Order Up! | Debuff | **Gate** |
| 1000011 | Carnival Bonus | Category101 | **Special** |

Gatekept (200433, ×1.5) correctly stays `Debuff`.

`Gate` is effectively a **new category value**: no skill had it before, and the frontend never references it. `useDeckSkills.ts:84` `categoryOptions` needs a `{ value: "Gate", label: "..." }` entry, or these skills can't be filtered by category. `SkillList.vue`'s debuff filter uses tag `406` and negative values, not `skillCategory`, so it isn't affected.

---

## 4. JP: types that are still unmapped

The API's mapping covers every type in the **Global** master.mdb. The JP export (`latest-data-jp/`, not regenerated here) also has these types, which will still come through as `TypeN`:

`Type38`, `Type41`, `Type42`, `Type48`, `Type49`, `Type50`

The frontend already labels 38/41/42/48/49 by their `TypeN` keys, so keep those keys. `Type50` has no frontend label. When the JP database is next exported (`python export_data.py --jp`), the types listed in §2.1 will switch to the new names there too, and the re-keyed maps will handle them.

---

## 5. Data refresh in `latest-data/` (from the game update, not the code)

The export used the **2026-12-01 Global master.mdb**, so the diff also contains a game data update:

- `TerumiSimpleSkillData.json`: 754 → 1007 skills (+236 evo, +17 regular). 49 existing skills gained new support-card hints (`supportCardIds`).
- `TerumiCharacterData.json`: 116 → 118 cards. New: **105701 Mr. C.B. [Clear Bliss]** and **106601 Twin Turbo [Turbo Engine! Full Throttle!]**.
- `TerumiSupportCardData`, `TerumiRaceData`, `TerumiCasualUmaData` and `TerumiFactorData` also changed from the game update.

`export_data.py` itself didn't need any change.

---

## Files changed (NewmaMusumeAPI)

| File | Change |
|---|---|
| `UmaMusumeAPI/Models/Views/TerumiSimpleSkillData.cs` | +`EvolvedFromSkillId`, `EvolutionCardId`, `EvolutionNeedRank` |
| `UmaMusumeAPI/Models/Views/TerumiCharacterData.cs` | +`TerumiEvolutionSkill` class, +`EvolutionSkills` list |
| `UmaMusumeAPI/Controllers/Views/TerumiSimpleSkillDataController.cs` | Evo join (`EvolutionJoin`) on both list and by-ID queries. Effect type mapping rewritten (all types named, signed display, invariant-culture numbers). Type 10 and Carnival category fixes. |
| `UmaMusumeAPI/Controllers/Views/TerumiCharacterDataController.cs` | `EvolutionSkills` subquery and parser on both queries |
| `README.md` | New "Effect Types" and "Evolution Skills" sections |
| `latest-data/*.json` | Regenerated |

## Verification done

- `dotnet build`: 0 errors.
- Called `/api/TerumiSimpleSkillData`, `/TerumiSimpleSkillData/{id}`, `/TerumiCharacterData` and `/TerumiCharacterData/1001` against the running DB.
- Every skill ID appears once (1007 unique, so the evo join causes no duplicates).
- Skill data and character data agree on all 236 evo skills.
- Each `baseSkillId` is in that card's `potentialSkills` at the same `needRank`.
- Effects export:
  - 0 `TypeN` types and 0 empty `displayText` remain.
  - 0 `+-` strings remain.
  - 0 `value` changes compared with the export before the rename.
- Frontend data was **not** modified. Nothing in `umaguide_clone` has been changed or tested.
