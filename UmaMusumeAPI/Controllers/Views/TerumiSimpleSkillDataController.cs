using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;
using MySqlConnector;
using UmaMusumeAPI.Context;
using UmaMusumeAPI.Models.Views;

namespace UmaMusumeAPI.Controllers.Views
{
    [Route("api/[controller]")]
    [ApiController]
    public class TerumiSimpleSkillDataController : ControllerBase
    {
        private const int MaxAbilityEffectSlotsPerCondition = 3;

        // Evolution skills: skill_upgrade_description links an evolved skill to the card
        // that owns it and the potential level (rank) that unlocks it. The skill it evolves
        // from is that card's potential skill unlocked at the same rank. Grouped by skill_id
        // so a skill can never be duplicated in the result set.
        private const string EvolutionJoin =
            @"LEFT JOIN (
                        SELECT
                            sud.skill_id,
                            MIN(sud.card_id) as card_id,
                            MIN(sud.`rank`) as need_rank,
                            MIN(ass.skill_id) as base_skill_id
                        FROM skill_upgrade_description sud
                        INNER JOIN card_data c ON c.id = sud.card_id
                        LEFT JOIN available_skill_set ass
                            ON ass.available_skill_set_id = c.available_skill_set_id
                            AND ass.need_rank = sud.`rank`
                        GROUP BY sud.skill_id
                    ) evo ON evo.skill_id = s.id";

        private readonly string _connectionString;

        public TerumiSimpleSkillDataController(UmaMusumeDbContext context)
        {
            _connectionString = context.Database.GetConnectionString();
        }

        // GET: api/TerumiSimpleSkillData
        [HttpGet]
        public async Task<
            ActionResult<IEnumerable<TerumiSimpleSkillData>>
        > GetTerumiSimpleSkillData()
        {
            var skills = new List<TerumiSimpleSkillData>();

            using (var connection = new MySqlConnection(_connectionString))
            {
                await connection.OpenAsync();

                var query =
                    @"
                    SELECT 
                        s.id as skillId,
                        s.rarity,
                        s.grade_value as gradeValue,
                        s.skill_category as skillCategory,
                        s.tag_id as tagId,
                        s.condition_1 as activationCondition,
                        s.precondition_1 as precondition,
                        s.ability_type_1_1,
                        s.float_ability_value_1_1,
                        s.ability_type_1_2,
                        s.float_ability_value_1_2,
                        s.ability_type_1_3,
                        s.float_ability_value_1_3,
                        s.float_ability_time_1 as duration,
                        s.float_cooldown_time_1 as cooldownTime,
                        s.condition_2 as activationCondition2,
                        s.precondition_2 as precondition2,
                        s.ability_type_2_1,
                        s.float_ability_value_2_1,
                        s.ability_type_2_2,
                        s.float_ability_value_2_2,
                        s.ability_type_2_3,
                        s.float_ability_value_2_3,
                        s.float_ability_time_2 as duration2,
                        s.float_cooldown_time_2 as cooldownTime2,
                        s.icon_id as iconId,
                        s.activate_lot as activateLot,
                        smsnp.need_skill_point as needSkillPoint,
                        t_name.text as skillName,
                        t_desc.text as skillDesc,
                        (SELECT GROUP_CONCAT(DISTINCT support_card_id ORDER BY support_card_id SEPARATOR ',')
                         FROM single_mode_hint_gain
                         WHERE hint_gain_type = 0 AND hint_value_1 = s.id) as supportCardIds,
                        evo.base_skill_id as evolvedFromSkillId,
                        evo.card_id as evolutionCardId,
                        evo.need_rank as evolutionNeedRank
                    FROM skill_data s
                    LEFT JOIN text_data t_name ON t_name.category = 47 AND t_name.index = s.id
                    LEFT JOIN text_data t_desc ON t_desc.category = 48 AND t_desc.index = s.id
                    LEFT JOIN single_mode_skill_need_point smsnp ON smsnp.id = s.id
                    " + EvolutionJoin;

                using (var command = new MySqlCommand(query, connection))
                using (var reader = await command.ExecuteReaderAsync())
                {
                    while (await reader.ReadAsync())
                    {
                        // Read ability info first to determine category
                        var dbSkillCategory = reader.GetInt32("skillCategory");
                        var abilityType1 = reader.GetInt32("ability_type_1_1");
                        var abilityValue1 = reader.IsDBNull(
                            reader.GetOrdinal("float_ability_value_1_1")
                        )
                            ? 0
                            : reader.GetInt32("float_ability_value_1_1");

                        var skill = new TerumiSimpleSkillData
                        {
                            SkillId = reader.GetInt32("skillId"),
                            Rarity = reader.GetInt32("rarity"),
                            GradeValue = reader.GetInt32("gradeValue"),
                            SkillCategory = DetermineSkillCategory(
                                dbSkillCategory,
                                abilityType1,
                                abilityValue1
                            ),
                            TagId = reader.IsDBNull(reader.GetOrdinal("tagId"))
                                ? ""
                                : reader.GetString("tagId"),
                            ActivationCondition = reader.IsDBNull(
                                reader.GetOrdinal("activationCondition")
                            )
                                ? ""
                                : reader.GetString("activationCondition"),
                            Precondition = reader.IsDBNull(reader.GetOrdinal("precondition"))
                                ? ""
                                : reader.GetString("precondition"),
                            ActivationCondition2 = reader.IsDBNull(
                                reader.GetOrdinal("activationCondition2")
                            )
                                ? ""
                                : reader.GetString("activationCondition2"),
                            Precondition2 = reader.IsDBNull(reader.GetOrdinal("precondition2"))
                                ? ""
                                : reader.GetString("precondition2"),
                            IconId = reader.GetInt32("iconId"),
                            ActivateLot = reader.GetInt32("activateLot"),
                            NeedSkillPoint = reader.IsDBNull(reader.GetOrdinal("needSkillPoint"))
                                ? 0
                                : reader.GetInt32("needSkillPoint"),
                            SkillName = reader.IsDBNull(reader.GetOrdinal("skillName"))
                                ? ""
                                : reader.GetString("skillName"),
                            SkillDesc = reader.IsDBNull(reader.GetOrdinal("skillDesc"))
                                ? ""
                                : reader.GetString("skillDesc"),
                            Duration = reader.IsDBNull(reader.GetOrdinal("duration"))
                                ? null
                                : (decimal?)reader.GetInt32("duration") / 10000m,
                            CooldownTime = reader.IsDBNull(reader.GetOrdinal("cooldownTime"))
                                ? null
                                : (decimal?)reader.GetInt32("cooldownTime") / 10000m,
                            Duration2 = reader.IsDBNull(reader.GetOrdinal("duration2"))
                                ? null
                                : (decimal?)reader.GetInt32("duration2") / 10000m,
                            CooldownTime2 = reader.IsDBNull(reader.GetOrdinal("cooldownTime2"))
                                ? null
                                : (decimal?)reader.GetInt32("cooldownTime2") / 10000m,
                            SupportCardIds = reader.IsDBNull(reader.GetOrdinal("supportCardIds"))
                                ? ""
                                : reader.GetString("supportCardIds"),
                            Effects = new List<SkillEffect>(),
                            Effects2 = new List<SkillEffect>(),
                            EvolvedFromSkillId = ReadNullableInt(reader, "evolvedFromSkillId"),
                            EvolutionCardId = ReadNullableInt(reader, "evolutionCardId"),
                            EvolutionNeedRank = ReadNullableInt(reader, "evolutionNeedRank"),
                        };

                        // Parse condition 1 effects
                        for (
                            var effectSlot = 1;
                            effectSlot <= MaxAbilityEffectSlotsPerCondition;
                            effectSlot++
                        )
                        {
                            AddEffectIfValid(
                                reader,
                                skill.Effects,
                                $"ability_type_1_{effectSlot}",
                                $"float_ability_value_1_{effectSlot}"
                            );
                        }

                        // Parse condition 2 effects
                        for (
                            var effectSlot = 1;
                            effectSlot <= MaxAbilityEffectSlotsPerCondition;
                            effectSlot++
                        )
                        {
                            AddEffectIfValid(
                                reader,
                                skill.Effects2,
                                $"ability_type_2_{effectSlot}",
                                $"float_ability_value_2_{effectSlot}"
                            );
                        }

                        // Build effect summaries
                        skill.EffectSummary = string.Join(
                            " | ",
                            skill
                                .Effects.Select(e => e.DisplayText)
                                .Where(t => !string.IsNullOrEmpty(t))
                        );

                        skill.EffectSummary2 = string.Join(
                            " | ",
                            skill
                                .Effects2.Select(e => e.DisplayText)
                                .Where(t => !string.IsNullOrEmpty(t))
                        );

                        skills.Add(skill);
                    }
                }
            }

            return skills;
        }

        // GET: api/TerumiSimpleSkillData/{skillId}
        [HttpGet("{skillId}")]
        public async Task<ActionResult<TerumiSimpleSkillData>> GetTerumiSimpleSkillData(int skillId)
        {
            using (var connection = new MySqlConnection(_connectionString))
            {
                await connection.OpenAsync();

                var query =
                    @"
                    SELECT 
                        s.id as skillId,
                        s.rarity,
                        s.grade_value as gradeValue,
                        s.skill_category as skillCategory,
                        s.tag_id as tagId,
                        s.condition_1 as activationCondition,
                        s.precondition_1 as precondition,
                        s.ability_type_1_1,
                        s.float_ability_value_1_1,
                        s.ability_type_1_2,
                        s.float_ability_value_1_2,
                        s.ability_type_1_3,
                        s.float_ability_value_1_3,
                        s.float_ability_time_1 as duration,
                        s.float_cooldown_time_1 as cooldownTime,
                        s.condition_2 as activationCondition2,
                        s.precondition_2 as precondition2,
                        s.ability_type_2_1,
                        s.float_ability_value_2_1,
                        s.ability_type_2_2,
                        s.float_ability_value_2_2,
                        s.ability_type_2_3,
                        s.float_ability_value_2_3,
                        s.float_ability_time_2 as duration2,
                        s.float_cooldown_time_2 as cooldownTime2,
                        s.icon_id as iconId,
                        s.activate_lot as activateLot,
                        smsnp.need_skill_point as needSkillPoint,
                        t_name.text as skillName,
                        t_desc.text as skillDesc,
                        (SELECT GROUP_CONCAT(DISTINCT support_card_id ORDER BY support_card_id SEPARATOR ',')
                         FROM single_mode_hint_gain
                         WHERE hint_gain_type = 0 AND hint_value_1 = s.id) as supportCardIds,
                        evo.base_skill_id as evolvedFromSkillId,
                        evo.card_id as evolutionCardId,
                        evo.need_rank as evolutionNeedRank
                    FROM skill_data s
                    LEFT JOIN text_data t_name ON t_name.category = 47 AND t_name.index = s.id
                    LEFT JOIN text_data t_desc ON t_desc.category = 48 AND t_desc.index = s.id
                    LEFT JOIN single_mode_skill_need_point smsnp ON smsnp.id = s.id
                    " + EvolutionJoin + @"
                    WHERE s.id = @skillId";

                using (var command = new MySqlCommand(query, connection))
                {
                    command.Parameters.AddWithValue("@skillId", skillId);

                    using (var reader = await command.ExecuteReaderAsync())
                    {
                        if (await reader.ReadAsync())
                        {
                            // Read ability info first to determine category
                            var dbSkillCategory = reader.GetInt32("skillCategory");
                            var abilityType1 = reader.GetInt32("ability_type_1_1");
                            var abilityValue1 = reader.IsDBNull(
                                reader.GetOrdinal("float_ability_value_1_1")
                            )
                                ? 0
                                : reader.GetInt32("float_ability_value_1_1");

                            var skill = new TerumiSimpleSkillData
                            {
                                SkillId = reader.GetInt32("skillId"),
                                Rarity = reader.GetInt32("rarity"),
                                GradeValue = reader.GetInt32("gradeValue"),
                                SkillCategory = DetermineSkillCategory(
                                    dbSkillCategory,
                                    abilityType1,
                                    abilityValue1
                                ),
                                TagId = reader.IsDBNull(reader.GetOrdinal("tagId"))
                                    ? ""
                                    : reader.GetString("tagId"),
                                ActivationCondition = reader.IsDBNull(
                                    reader.GetOrdinal("activationCondition")
                                )
                                    ? ""
                                    : reader.GetString("activationCondition"),
                                Precondition = reader.IsDBNull(reader.GetOrdinal("precondition"))
                                    ? ""
                                    : reader.GetString("precondition"),
                                ActivationCondition2 = reader.IsDBNull(
                                    reader.GetOrdinal("activationCondition2")
                                )
                                    ? ""
                                    : reader.GetString("activationCondition2"),
                                Precondition2 = reader.IsDBNull(reader.GetOrdinal("precondition2"))
                                    ? ""
                                    : reader.GetString("precondition2"),
                                IconId = reader.GetInt32("iconId"),
                                ActivateLot = reader.GetInt32("activateLot"),
                                NeedSkillPoint = reader.IsDBNull(
                                    reader.GetOrdinal("needSkillPoint")
                                )
                                    ? 0
                                    : reader.GetInt32("needSkillPoint"),
                                SkillName = reader.IsDBNull(reader.GetOrdinal("skillName"))
                                    ? ""
                                    : reader.GetString("skillName"),
                                SkillDesc = reader.IsDBNull(reader.GetOrdinal("skillDesc"))
                                    ? ""
                                    : reader.GetString("skillDesc"),
                                Duration = reader.IsDBNull(reader.GetOrdinal("duration"))
                                    ? null
                                    : (decimal?)reader.GetInt32("duration") / 10000m,
                                CooldownTime = reader.IsDBNull(reader.GetOrdinal("cooldownTime"))
                                    ? null
                                    : (decimal?)reader.GetInt32("cooldownTime") / 10000m,
                                Duration2 = reader.IsDBNull(reader.GetOrdinal("duration2"))
                                    ? null
                                    : (decimal?)reader.GetInt32("duration2") / 10000m,
                                CooldownTime2 = reader.IsDBNull(reader.GetOrdinal("cooldownTime2"))
                                    ? null
                                    : (decimal?)reader.GetInt32("cooldownTime2") / 10000m,
                                SupportCardIds = reader.IsDBNull(
                                    reader.GetOrdinal("supportCardIds")
                                )
                                    ? ""
                                    : reader.GetString("supportCardIds"),
                                Effects = new List<SkillEffect>(),
                                Effects2 = new List<SkillEffect>(),
                                EvolvedFromSkillId = ReadNullableInt(reader, "evolvedFromSkillId"),
                                EvolutionCardId = ReadNullableInt(reader, "evolutionCardId"),
                                EvolutionNeedRank = ReadNullableInt(reader, "evolutionNeedRank"),
                            };

                            // Parse condition 1 effects
                            for (
                                var effectSlot = 1;
                                effectSlot <= MaxAbilityEffectSlotsPerCondition;
                                effectSlot++
                            )
                            {
                                AddEffectIfValid(
                                    reader,
                                    skill.Effects,
                                    $"ability_type_1_{effectSlot}",
                                    $"float_ability_value_1_{effectSlot}"
                                );
                            }

                            // Parse condition 2 effects
                            for (
                                var effectSlot = 1;
                                effectSlot <= MaxAbilityEffectSlotsPerCondition;
                                effectSlot++
                            )
                            {
                                AddEffectIfValid(
                                    reader,
                                    skill.Effects2,
                                    $"ability_type_2_{effectSlot}",
                                    $"float_ability_value_2_{effectSlot}"
                                );
                            }

                            // Build effect summaries
                            skill.EffectSummary = string.Join(
                                " | ",
                                skill
                                    .Effects.Select(e => e.DisplayText)
                                    .Where(t => !string.IsNullOrEmpty(t))
                            );

                            skill.EffectSummary2 = string.Join(
                                " | ",
                                skill
                                    .Effects2.Select(e => e.DisplayText)
                                    .Where(t => !string.IsNullOrEmpty(t))
                            );

                            return skill;
                        }
                    }
                }
            }

            return NotFound();
        }

        private string GetSkillCategoryName(int category)
        {
            // skill_category 5 is always "Unique" regardless of effect
            if (category == 5)
                return "Unique";

            // skill_category 0 is always "Passive" (stat-based skills)
            if (category == 0)
                return "Passive";

            // For other categories, we'll determine later based on effect type
            return category switch
            {
                1 => "Debuff",
                2 => "Recovery",
                3 => "Speed Boost",
                4 => "Lane Effect",
                _ => $"Category{category}",
            };
        }

        private string DetermineSkillCategory(int dbCategory, int abilityType, int abilityValue)
        {
            // skill_category 5 is always "Unique"
            if (dbCategory == 5)
                return "Unique";

            // skill_category 0 is always "Passive" (conditional stat boosts like course/turn preferences)
            if (dbCategory == 0)
                return "Passive";

            // Check if this is a debuff (negative value on normally positive effects, or positive on negative effects like "morale down")
            bool isDebuff = false;

            // For most effect types, negative value = debuff
            // But type 21 (mood/give-up tendency) is always a debuff (makes opponents lose motivation)
            // And type 13 (frenzy time) is always a debuff when applied to enemies
            switch (abilityType)
            {
                case 1: // Speed stat
                case 2: // Stamina stat
                case 3: // Power stat
                case 4: // Guts stat
                case 5: // Intelligence stat
                    isDebuff = abilityValue < 0;
                    break;
                case 9: // Stamina Recovery
                    if (abilityValue < 0)
                        isDebuff = true;
                    else
                        return "Recovery";
                    break;
                case 27: // Target Speed
                    if (abilityValue < 0)
                        isDebuff = true;
                    else
                        return "Speed Boost";
                    break;
                case 31: // Acceleration
                    if (abilityValue < 0)
                        isDebuff = true;
                    else
                        return "Acceleration";
                    break;
                case 28: // Navigation/Lane positioning
                    if (abilityValue < 0)
                        isDebuff = true;
                    else
                        return "Lane Effect";
                    break;
                case 10: // Start reaction time multiplier (x10000): below 1x = faster start
                    if (abilityValue < 10000)
                        return "Gate";
                    else
                        isDebuff = true; // above 1x = slower start (e.g. Gatekept)
                    break;
                case 8: // Field of view
                    if (abilityValue < 0)
                        isDebuff = true;
                    else
                        return "Vision";
                    break;
                case 21: // Current speed change - every value in the game data is negative
                    isDebuff = true;
                    break;
                case 13: // Rushed duration - always applied to other runners
                    isDebuff = true;
                    break;
                case 6: // Runaway
                    return "Special";
                case 501: // Racing Carnival bonus
                case 502:
                case 503:
                    return "Special";
                default:
                    // Fall back to database category
                    return GetSkillCategoryName(dbCategory);
            }

            if (isDebuff)
                return "Debuff";

            return GetSkillCategoryName(dbCategory);
        }

        // Maps skill_data.ability_type_* to a readable effect. Raw values are stored x10000.
        // Unknown types fall back to "Type{n}" with an empty DisplayText so they're easy to spot.
        private SkillEffect CreateSkillEffect(int abilityType, int abilityValue)
        {
            var valueDecimal = abilityValue / 10000m;
            var isFlatStat = abilityType is >= 1 and <= 5 or 32;
            var value = Math.Round(valueDecimal, isFlatStat ? 0 : 3);
            var signed = FormatSigned(value);
            var plain = FormatNumber(value);

            var (type, displayText) = abilityType switch
            {
                1 => ("Speed Stat", $"Speed {signed}"),
                2 => ("Stamina Stat", $"Stamina {signed}"),
                3 => ("Power Stat", $"Power {signed}"),
                4 => ("Guts Stat", $"Guts {signed}"),
                5 => ("Intelligence Stat", $"Intelligence {signed}"),
                // Becomes a runaway front-runner (value is always 0)
                6 => ("Runaway", "Runaway"),
                // Vision distance; negative values narrow other runners' view
                8 => ("Field of View", $"Field of View {signed}"),
                9 => ("Stamina Recovery", $"Stamina Recovery {signed}"),
                // Multiplier on start delay: below 1 is a faster start, above 1 is slower
                10 => ("Start Reaction Time", $"Start Reaction Time ×{plain}"),
                // Extends how long rushed runners take to calm down
                13 => ("Rushed Duration", $"Rushed Duration {signed}"),
                // Sets start delay to a fixed value in seconds (natural range is 0 to 0.1)
                14 => ("Fixed Start Reaction Time", $"Start Reaction Time set to {plain}s"),
                // Direct change to current speed (e.g. losing steam, intimidation)
                21 => ("Current Speed", $"Current Speed {signed}"),
                // Current speed boost that decays naturally ("surge ahead")
                22 => ("Current Speed Surge", $"Current Speed Surge {signed}"),
                27 => ("Target Speed", $"Target Speed {signed}"),
                // Lane movement speed ("navigation")
                28 => ("Lane Change Speed", $"Lane Change Speed {signed}"),
                // Chance of becoming rushed
                29 => ("Rushed Chance", $"Rushed Chance {signed}"),
                31 => ("Acceleration", $"Acceleration {signed}"),
                32 => ("All Stats Up", $"All Stats {signed}"),
                // Moves out to avoid being boxed in; the value's unit isn't known
                35 => ("Avoid Being Surrounded", "Avoid Being Surrounded"),
                // Activates N random rare (gold) skills regardless of their conditions
                37 => ("Activate Rare Skills", $"Activate {plain} Rare Skill{(value == 1 ? "" : "s")}"),
                // Racing Carnival event bonuses; stored values are placeholders, and the real
                // percentages are filled into the description at runtime
                501 or 502 or 503 => ("Racing Carnival Bonus", "Racing Carnival Bonus"),
                _ => ($"Type{abilityType}", ""),
            };

            return new SkillEffect
            {
                Type = type,
                Value = value,
                DisplayText = displayText,
            };
        }

        private static string FormatNumber(decimal value) =>
            value.ToString(CultureInfo.InvariantCulture);

        private static string FormatSigned(decimal value) =>
            value < 0 ? FormatNumber(value) : $"+{FormatNumber(value)}";

        private static int? ReadNullableInt(MySqlDataReader reader, string column)
        {
            var ordinal = reader.GetOrdinal(column);
            return reader.IsDBNull(ordinal) ? null : reader.GetInt32(ordinal);
        }

        private void AddEffectIfValid(
            MySqlDataReader reader,
            List<SkillEffect> effects,
            string abilityTypeColumn,
            string abilityValueColumn
        )
        {
            var abilityType = reader.IsDBNull(reader.GetOrdinal(abilityTypeColumn))
                ? 0
                : reader.GetInt32(abilityTypeColumn);
            var abilityValue = reader.IsDBNull(reader.GetOrdinal(abilityValueColumn))
                ? 0
                : reader.GetInt32(abilityValueColumn);

            if (abilityType > 0)
            {
                effects.Add(CreateSkillEffect(abilityType, abilityValue));
            }
        }
    }
}
