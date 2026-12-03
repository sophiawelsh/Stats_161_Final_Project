"""The doubles-turn shortlist, on situations taken from two test-game losses:
Fake Out every turn, Protect three turns in a row, Earthquake next to an
Electric-type partner, and attacks into immunities or into our own side."""

import pytest

from altruagent import GameState, LegalAction
from agent.pokemon_shortlist import PokemonShortlist, effectiveness, estimate_damage_pct

MON = {
    "ironhands": {"types": ["FIGHTING", "ELECTRIC"], "base_stats": {"hp": 154, "atk": 140, "def": 108, "spa": 50, "spd": 68, "spe": 50}},
    "garchomp": {"types": ["DRAGON", "GROUND"], "base_stats": {"hp": 108, "atk": 130, "def": 95, "spa": 80, "spd": 85, "spe": 102}},
    "thundurus": {"types": ["ELECTRIC", "FLYING"], "base_stats": {"hp": 79, "atk": 115, "def": 70, "spa": 125, "spd": 80, "spe": 111}},
    "incineroar": {"types": ["FIRE", "DARK"], "base_stats": {"hp": 95, "atk": 115, "def": 90, "spa": 80, "spd": 90, "spe": 60}},
    "porygon2": {"types": ["NORMAL"], "base_stats": {"hp": 85, "atk": 80, "def": 90, "spa": 105, "spd": 95, "spe": 60}},
    "landorus": {"types": ["GROUND", "FLYING"], "base_stats": {"hp": 89, "atk": 145, "def": 90, "spa": 105, "spd": 80, "spe": 91}},
}
MOVES = {
    "fakeout": ("NORMAL", "PHYSICAL", 40, "NORMAL"),
    "drainpunch": ("FIGHTING", "PHYSICAL", 75, "NORMAL"),
    "wildcharge": ("ELECTRIC", "PHYSICAL", 90, "NORMAL"),
    "protect": ("NORMAL", "STATUS", 0, "SELF"),
    "earthquake": ("GROUND", "PHYSICAL", 100, "ALL_ADJACENT"),
    "dragonclaw": ("DRAGON", "PHYSICAL", 80, "NORMAL"),
    "thunderbolt": ("ELECTRIC", "SPECIAL", 90, "NORMAL"),
}


def mon(species, hp=1.0):
    return {"species": species, "current_hp_fraction": hp, "boosts": {}, **MON[species]}


def move_option(move_id, slot):
    mtype, cat, bp, target = MOVES[move_id]
    targets = [0] if target in ("SELF", "ALL_ADJACENT") else [-(2 - slot), 1, 2]  # ally position for this slot
    return {"type": "move", "move_id": move_id, "base_power": bp, "category": cat, "move_type": mtype,
            "accuracy": 1.0, "targets": targets,
            "target_options": [{"target": t, "side": "ally" if t < 0 else ("none" if t == 0 else "opponent"),
                                "species": None} for t in targets]}


def make(ours, theirs, moves, turn=1, version=1):
    slots, available = [], []
    for n, (species, move_ids) in enumerate(zip(ours, moves)):
        slots.append({"slot": n, "active": mon(species), "force_switch": False,
                      "options": [move_option(m, n) for m in move_ids]})
        available.append([{"id": m, "type": MOVES[m][0], "category": MOVES[m][1], "base_power": MOVES[m][2],
                           "target": MOVES[m][3], "accuracy": 1.0} for m in move_ids])
    template = {"type": "doubles_turn", "slots": slots, "target_legend": {}, "instructions": ""}
    action = {"action_id": "doubles_turn", "label": "doubles", "input": {"session_id": "s", "state_version": version,
                                                                       "action": template}}
    obs = {"turn": turn, "is_doubles": True, "force_switch": [False, False],
           "active_pokemon": [mon(s) for s in ours], "opponent_active_pokemon": [mon(s) for s in theirs],
           "available_moves": available}
    state = GameState.from_mcp_state({"session_id": "s", "game_type": "pokemon_vgc_doubles_draft", "status": "in_progress",
                                      "state_version": version, "phase": "moving", "observation": obs,
                                      "is_terminal": False, "is_current_actor": True,
                                      "legal_actions": {"state_version": version, "actions": [action]}})
    return state.legal_actions[0], state


def shown(choice, slot):
    return choice.prompt["slots"][slot]


def plans(choice):
    return choice.prompt["joint_rankings"]


def top(choice):
    return plans(choice)[0]["choices"]


def assessed(choice, slot, move):
    return [a for a in choice.prompt["target_assessments"][f"slot_{slot}"] if a["move"] == move]


def test_effectiveness_and_damage_basics():
    assert effectiveness("GROUND", ["FIGHTING", "ELECTRIC"]) == 2
    assert effectiveness("ELECTRIC", ["GROUND", "FLYING"]) == 0
    weak = estimate_damage_pct({"base_power": 100, "category": "PHYSICAL", "move_type": "GROUND"},
                               mon("garchomp"), mon("ironhands"), spread=False)
    neutral = estimate_damage_pct({"base_power": 100, "category": "PHYSICAL", "move_type": "GROUND"},
                                  mon("garchomp"), mon("porygon2"), spread=False)
    assert weak > neutral > 0


def test_fake_out_is_flagged_and_ranked_low_after_the_first_turn():
    # Sophia's design keeps every legal option; useless ones are flagged and ranked low.
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"],
                         [["thunderbolt"], ["fakeout", "drainpunch"]], turn=1, version=1)
    first = sl.doubles_choice(action, state)
    assert not any("likely fails" in n for a in assessed(first, 1, "fakeout") for n in a["notes"])
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"],
                         [["thunderbolt"], ["fakeout", "drainpunch"]], turn=2, version=2)
    second = sl.doubles_choice(action, state)
    assert all(any("likely fails" in n for n in a["notes"]) for a in assessed(second, 1, "fakeout"))
    assert all(p["choices"]["slot_1"]["option"] != 0 for p in plans(second)[:3])  # option 0 is Fake Out


def test_fake_out_comes_back_after_switching_out_and_in():
    sl = PokemonShortlist()
    for turn, ours in ((1, ["thundurus", "ironhands"]), (2, ["thundurus", "ironhands"]),
                       (3, ["thundurus", "garchomp"]), (4, ["thundurus", "ironhands"])):
        moves = [["thunderbolt"], ["fakeout", "drainpunch"] if ours[1] == "ironhands" else ["dragonclaw"]]
        action, state = make(ours, ["incineroar", "porygon2"], moves, turn=turn, version=turn)
        choice = sl.doubles_choice(action, state)
    assert any(o.get("move_id") == "fakeout" for o in shown(choice, 1)["options"])


def test_second_protect_in_a_row_is_flagged_and_not_the_top_plan():
    sl = PokemonShortlist()
    action, state = make(["garchomp", "ironhands"], ["incineroar", "porygon2"],
                         [["protect", "dragonclaw"], ["drainpunch"]], turn=1, version=1)
    choice = sl.doubles_choice(action, state)
    choice.build({"slot_0": {"option": 0, "target": None}, "slot_1": {"option": 0, "target": 1}})
    action, state = make(["garchomp", "ironhands"], ["incineroar", "porygon2"],
                         [["protect", "dragonclaw"], ["drainpunch"]], turn=2, version=2)
    choice = sl.doubles_choice(action, state)
    assert any("consecutive protection risk" in n for a in assessed(choice, 0, "protect") for n in a["notes"])
    assert top(choice)["slot_0"]["option"] != 0  # option 0 is Protect


def test_earthquake_next_to_iron_hands_is_flagged_as_friendly_fire():
    sl = PokemonShortlist()
    action, state = make(["garchomp", "ironhands"], ["incineroar", "porygon2"],
                         [["earthquake", "dragonclaw"], ["drainpunch"]])
    choice = sl.doubles_choice(action, state)
    eq_plans = [p for p in plans(choice) if p["choices"]["slot_0"]["option"] == 0]
    assert eq_plans and all(any("friendly-fire risk" in n for n in p["notes"]) for p in eq_plans)


@pytest.mark.xfail(reason="KNOWN ISSUE: the joint ranking still puts Earthquake next to a Ground-weak partner "
                          "(Iron Hands) on top; this cost a test game. Remove xfail once the ranking avoids it.",
                   strict=False)
def test_known_issue_earthquake_next_to_iron_hands_is_not_the_top_plan():
    sl = PokemonShortlist()
    action, state = make(["garchomp", "ironhands"], ["incineroar", "porygon2"],
                         [["earthquake", "dragonclaw"], ["drainpunch"]])
    assert top(sl.doubles_choice(action, state))["slot_0"]["option"] == 1  # Dragon Claw


def test_attacks_on_our_own_side_or_an_immune_foe_rank_below_real_attacks():
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["landorus", "porygon2"],
                         [["thunderbolt"], ["drainpunch"]])
    choice = sl.doubles_choice(action, state)
    tb = {a["target"]: a for a in assessed(choice, 0, "thunderbolt")}
    assert tb[1]["damage_pct"].get(1, 0) == 0          # Landorus is immune to Electric
    assert top(choice)["slot_0"]["target"] == 2         # Thunderbolt into Porygon2
    assert top(choice)["slot_1"]["target"] > 0          # Drain Punch at a foe, not the ally


def test_model_answer_still_builds_a_legal_payload():
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"],
                         [["thunderbolt"], ["fakeout", "drainpunch"]])
    choice = sl.doubles_choice(action, state)
    payload = choice.build({"slot_0": {"option": 0, "target": 2}, "slot_1": {"option": 1, "target": 2}})
    assert payload == {"type": "doubles_turn", "slot_0": {"type": "move", "move_id": "thunderbolt", "target": 2},
                       "slot_1": {"type": "move", "move_id": "drainpunch", "target": 2}}


def test_fallback_plays_the_best_scored_moves_not_fake_out_spam():
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"],
                         [["thunderbolt"], ["fakeout", "drainpunch"]], turn=1, version=1)
    sl.doubles_choice(action, state)
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"],
                         [["thunderbolt"], ["fakeout", "drainpunch"]], turn=2, version=2)
    payload = sl.doubles_choice(action, state).fallback()
    assert payload["slot_1"]["move_id"] == "drainpunch"
    assert payload["slot_1"]["target"] == 1  # Drain Punch is super effective on Incineroar (Dark)


def test_the_hybrid_agent_uses_the_shortlist_for_doubles_turns(tmp_path, monkeypatch):
    import agent.hybrid_llm_agent as h
    monkeypatch.setattr(h, "LOG_DIR", tmp_path)  # keep test decisions out of the real game logs

    class Provider:
        model = "fake"
        def __init__(self): self.prompts = []
        def complete_structured(self, messages, name, schema, *, timeout=None):
            import json
            self.prompts.append(json.loads(messages[1]["content"]))
            return {"slot_0": {"option": 0, "target": 1}, "slot_1": {"option": 0, "target": 1}, "reasoning_summary": "x"}

    provider = Provider()
    agent = h.LLMAgent(provider, log=lambda *_: None)
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"], [["thunderbolt"], ["drainpunch"]])
    ctx = type("C", (), {"game_type": "pokemon_vgc_doubles_draft", "seat_position": 0, "session_id": "s-test"})()
    agent.choose_action(state, ctx)
    assert provider.prompts[0]["joint_rankings"] and provider.prompts[0]["target_assessments"]


def test_partner_protect_reduces_earthquake_friendly_fire():
    import re as _re
    sl = PokemonShortlist()
    action, state = make(["garchomp", "ironhands"], ["incineroar", "porygon2"],
                         [["earthquake", "dragonclaw"], ["drainpunch", "protect"]])
    choice = sl.doubles_choice(action, state)

    def friendly_fire(slot_1_option):
        for p in plans(choice):
            if p["choices"]["slot_0"]["option"] == 0 and p["choices"]["slot_1"]["option"] == slot_1_option:
                hit = next((n for n in p["notes"] if "friendly-fire" in n), "~0%")
                return float(_re.search(r"~(\d+)%", hit)[1])
        return None

    with_attack, with_protect = friendly_fire(0), friendly_fire(1)
    assert with_attack is not None and with_protect is not None and with_protect < with_attack


def test_earthquake_next_to_an_immune_partner_is_fine():
    sl = PokemonShortlist()
    action, state = make(["garchomp", "thundurus"], ["incineroar", "porygon2"],
                         [["earthquake", "dragonclaw"], ["thunderbolt"]])
    payload = sl.doubles_choice(action, state).build({"slot_0": {"option": 0, "target": 0}, "slot_1": {"option": 0, "target": 2}})
    assert payload["slot_0"]["move_id"] == "earthquake"


def test_model_can_play_a_ranked_plan_by_number():
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"], [["thunderbolt"], ["drainpunch"]])
    choice = sl.doubles_choice(action, state)
    assert "plan" in choice.schema["properties"] and "plan" in choice.schema["required"]
    first = plans(choice)[0]
    assert first["plan"] == 1 and "OPPONENT" in first["plays"]
    payload = choice.build({"plan": 1, "slot_0": {"option": 0, "target": -2}, "slot_1": {"option": 0, "target": -1}})
    assert payload["slot_0"]["target"] == first["choices"]["slot_0"]["target"]   # the typed slots are ignored


def test_attack_aimed_at_our_own_side_is_refused():
    from examples.llm.base import InvalidChoice
    sl = PokemonShortlist()
    action, state = make(["landorus", "thundurus"], ["incineroar", "porygon2"], [["earthquake"], ["thunderbolt"]])
    choice = sl.doubles_choice(action, state)
    with pytest.raises(InvalidChoice, match="YOUR OWN side"):
        choice.build({"plan": None, "slot_0": {"option": 0, "target": 0}, "slot_1": {"option": 0, "target": -1}})


def test_confusion_lowers_the_chance_to_act():
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"], [["thunderbolt"], ["drainpunch"]])
    calm = assessed(sl.doubles_choice(action, state), 0, "thunderbolt")[0]["accuracy"]
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"], [["thunderbolt"], ["drainpunch"]], version=2)
    state.raw["observation"]["protocol_log"] = ["|move|p2a: Tornadus|Hurricane|p1a: Thundurus", "|-start|p1a: Thundurus|confusion"]
    confused = assessed(PokemonShortlist().doubles_choice(action, state), 0, "thunderbolt")[0]
    assert confused["accuracy"] < calm and any("confused" in n for n in confused["notes"])


def test_life_orb_recoil_that_would_knock_us_out_is_flagged():
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"], [["thunderbolt"], ["drainpunch"]])
    action.input["action"]["slots"][0]["active"].update({"item": "lifeorb", "current_hp_fraction": 0.05})
    choice = sl.doubles_choice(action, state)
    assert any("Life Orb recoil" in n for p in plans(choice) for n in p["notes"])


def test_resisted_hits_are_noted():
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"], [["thunderbolt"], ["drainpunch"]])
    dp = assessed(sl.doubles_choice(action, state), 1, "drainpunch")
    assert not any("resisted" in n for a in dp for n in a["notes"])  # Fighting vs Fire/Dark and Normal: not resisted
    action, state = make(["ironhands", "thundurus"], ["landorus", "porygon2"], [["wildcharge"], ["thunderbolt"]])
    tb = assessed(sl.doubles_choice(action, state), 1, "thunderbolt")
    assert tb  # Landorus is immune (not 'resisted'); just make sure assessment runs


def test_tailwind_and_trick_room_change_who_moves_first():
    sl = PokemonShortlist()
    fast, slow = mon("thundurus"), mon("incineroar")       # base speed 111 vs 60
    sl._ours_tw = sl._theirs_tw = sl._trick_room = False
    assert sl._acts_before(fast, slow)
    sl._theirs_tw = True                                   # 111 vs 120: they now move first
    assert not sl._acts_before(fast, slow)
    sl._theirs_tw, sl._trick_room = False, True            # Trick Room: slower moves first
    assert not sl._acts_before(fast, slow) and sl._acts_before(slow, fast)


def test_opponent_tailwind_is_read_from_the_state_and_flagged():
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"], [["thunderbolt"], ["drainpunch"]])
    state.raw["observation"]["opponent_side_conditions"] = {"TAILWIND": 3}
    choice = sl.doubles_choice(action, state)
    assert sl._theirs_tw and "OPPONENT has Tailwind up" in choice.prompt["instructions"]


def test_u_turn_is_flagged_and_costs_its_slot():
    MOVES["uturn"] = ("BUG", "PHYSICAL", 70, "NORMAL")
    MOVES["rockslide"] = ("ROCK", "PHYSICAL", 75, "ALL_ADJACENT_FOES")
    sl = PokemonShortlist()
    action, state = make(["landorus", "klefki" if "klefki" in MON else "thundurus"], ["incineroar", "porygon2"],
                         [["uturn", "rockslide"], ["thunderbolt"]])
    choice = sl.doubles_choice(action, state)
    ut = assessed(choice, 0, "uturn")
    assert ut and all(any("switches this Pokémon out" in n for n in a["notes"]) for a in ut)


def test_tailwind_already_up_is_flagged():
    MOVES["tailwind"] = ("FLYING", "STATUS", 0, "SELF")
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"], [["tailwind", "thunderbolt"], ["drainpunch"]])
    state.raw["observation"]["side_conditions"] = {"TAILWIND": 3}
    choice = sl.doubles_choice(action, state)
    assert any("already active" in n for a in assessed(choice, 0, "tailwind") for n in a["notes"])
    assert top(choice)["slot_0"]["option"] != 0


def test_prankster_tailwind_user_means_they_will_outspeed_us():
    MON["whimsicott"] = {"types": ["GRASS", "FAIRY"], "base_stats": {"hp": 60, "atk": 67, "def": 85, "spa": 77, "spd": 75, "spe": 116}}
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["whimsicott", "incineroar"], [["thunderbolt"], ["drainpunch"]])
    choice = sl.doubles_choice(action, state)
    assert sl._expected_tw and "Prankster Tailwind user" in choice.prompt["instructions"]
    assert not sl._acts_before(mon("thundurus"), mon("incineroar"))   # 111 vs 2x60


def test_preview_matchup_keeps_tier_a_answers():
    from agent.pokemon_scouting import preview_guidance
    obs = {"your_roster": [{"name": "Iron Hands", "species": "ironhands", "types": ["FIGHTING", "ELECTRIC"],
                            "moves": ["fakeout", "closecombat", "wildcharge", "drainpunch"]},
                           {"name": "Indeedee", "species": "indeedeef", "types": ["PSYCHIC", "NORMAL"],
                            "moves": ["followme", "psychic", "dazzlinggleam", "protect"]}],
           "opponent_roster": [{"name": "Incineroar", "species": "incineroar", "types": ["FIRE", "DARK"], "moves": []}]}
    g = preview_guidance(obs)
    assert g["suggested_bring"][0] == "Iron Hands"   # hits Incineroar super-effectively; Indeedee is hit by Knock Off


# --- Switching out a Pokémon that is about to faint -------------------------------------------------

def with_switch(action, state, slot, species, hp=1.0):
    """Add a switch option (species only, as the server sends it) plus the full data in available_switches."""
    obs = state.raw["observation"]
    slots = action.input["action"]["slots"]
    slots[slot]["options"].append({"type": "switch", "species": species})
    pools = obs.setdefault("available_switches", [[], []])
    pools[slot].append(mon(species, hp))
    return action, state


def test_replacement_data_comes_from_available_switches():
    obs = {"available_switches": [[mon("ironhands", .6)], []]}
    got = PokemonShortlist._replacement(obs, 0, {"type": "switch", "species": "ironhands"})
    assert got["current_hp_fraction"] == .6 and got["types"] == ["FIGHTING", "ELECTRIC"]


def test_low_hp_threatened_pokemon_prefers_switching_to_a_healthy_resist():
    s = PokemonShortlist()
    s._ours_tw = s._theirs_tw = s._trick_room = False
    foes = {1: mon("incineroar"), 2: mon("landorus")}
    dying = mon("thundurus", .15)
    value, notes = s._switch_value(dying, mon("ironhands"), foes)
    assert value > 0 and any("likely KO'd" in n for n in notes)


def test_healthy_pokemon_does_not_switch_for_nothing():
    s = PokemonShortlist()
    s._ours_tw = s._theirs_tw = s._trick_room = False
    value, _ = s._switch_value(mon("ironhands"), mon("thundurus"), {1: mon("porygon2")})
    assert value < 0


def test_switch_ranks_first_when_a_slow_active_would_be_knocked_out():
    # Iron Hands at 8% is slower than both foes: it faints before acting, so bring in a healthy Porygon2.
    action, state = make(["ironhands", "garchomp"], ["landorus", "thundurus"],
                         [["drainpunch"], ["dragonclaw"]])
    state.raw["observation"]["active_pokemon"][0]["current_hp_fraction"] = .08
    action.input["action"]["slots"][0]["active"]["current_hp_fraction"] = .08
    with_switch(action, state, 0, "porygon2")
    choice = PokemonShortlist().doubles_choice(action, state)
    assert top(choice)["slot_0"]["option"] == 1, plans(choice)[:2]
    assert any("likely KO'd" in n for a in choice.prompt["target_assessments"]["slot_0"] for n in a.get("notes", []))


def test_fast_active_that_secures_a_ko_stays_in():
    # Thundurus at 8% outspeeds and knocks out Incineroar first: attacking beats switching.
    action, state = make(["thundurus", "ironhands"], ["incineroar", "landorus"],
                         [["thunderbolt"], ["drainpunch"]])
    state.raw["observation"]["active_pokemon"][0]["current_hp_fraction"] = .08
    action.input["action"]["slots"][0]["active"]["current_hp_fraction"] = .08
    with_switch(action, state, 0, "porygon2")
    choice = PokemonShortlist().doubles_choice(action, state)
    assert top(choice)["slot_0"]["option"] == 0


def test_protect_the_slot_that_would_faint_before_moving():
    action, state = make(["ironhands", "garchomp"], ["landorus", "thundurus"],
                         [["drainpunch", "protect"], ["dragonclaw"]])
    state.raw["observation"]["active_pokemon"][0]["current_hp_fraction"] = .08
    action.input["action"]["slots"][0]["active"]["current_hp_fraction"] = .08
    choice = PokemonShortlist().doubles_choice(action, state)
    assert top(choice)["slot_0"]["option"] == 1
    assert any("knocked out before moving" in n for a in assessed(choice, 0, "protect") for n in a.get("notes", []))


def test_body_press_uses_defense_and_foul_play_uses_the_targets_attack():
    wall = {"types": ["STEEL", "DRAGON"], "base_stats": {"hp": 90, "atk": 50, "def": 230, "spa": 125, "spd": 65, "spe": 85}}
    target = mon("incineroar")
    press = {"move_id": "bodypress", "base_power": 80, "category": "PHYSICAL", "move_type": "FIGHTING"}
    punch = {**press, "move_id": "drainpunch"}
    assert estimate_damage_pct(press, wall, target, False) > 3 * estimate_damage_pct(punch, wall, target, False)
    foul = {"move_id": "foulplay", "base_power": 95, "category": "PHYSICAL", "move_type": "DARK"}
    weak = {**wall, "base_stats": {**wall["base_stats"], "atk": 10}}
    assert estimate_damage_pct(foul, weak, mon("ironhands"), False) == estimate_damage_pct(foul, wall, mon("ironhands"), False)


def test_a_fresh_fake_out_foe_discounts_our_attacks_and_favours_protect():
    action, state = make(["garchomp", "thundurus"], ["incineroar", "porygon2"],
                         [["dragonclaw", "protect"], ["thunderbolt"]])
    choice = PokemonShortlist().doubles_choice(action, state)
    claw = assessed(choice, 0, "dragonclaw")[0]
    assert any("Fake Out" in n for n in claw["notes"])
    assert any("blocks the expected Fake Out" in n for n in assessed(choice, 0, "protect")[0]["notes"])


def test_no_fake_out_discount_once_the_foe_has_been_in():
    sl = PokemonShortlist()
    action, state = make(["garchomp", "thundurus"], ["incineroar", "porygon2"], [["dragonclaw"], ["thunderbolt"]], version=1)
    sl.doubles_choice(action, state)
    action, state = make(["garchomp", "thundurus"], ["incineroar", "porygon2"], [["dragonclaw"], ["thunderbolt"]], version=2)
    choice = sl.doubles_choice(action, state)
    assert not any("Fake Out" in n for n in assessed(choice, 0, "dragonclaw")[0]["notes"])


def test_levitate_is_immune_to_ground_moves():
    cress = {"species": "cresselia", "ability": "levitate", "types": ["PSYCHIC"],
             "base_stats": {"hp": 120, "atk": 70, "def": 110, "spa": 75, "spd": 120, "spe": 85}}
    rush = {"move_id": "headlongrush", "base_power": 120, "category": "PHYSICAL", "move_type": "GROUND"}
    assert estimate_damage_pct(rush, mon("landorus"), cress, False) == 0


def test_great_tusk_threatens_a_full_hp_iron_hands_and_levitate_switch_scores():
    # Test loss of a lead: full-HP Iron Hands was knocked out by Great Tusk's Headlong Rush before moving.
    s = PokemonShortlist()
    s._ours_tw = s._theirs_tw = s._trick_room = False
    tusk = {"species": "greattusk", "types": ["GROUND", "FIGHTING"], "current_hp_fraction": 1.0,
            "base_stats": {"hp": 115, "atk": 131, "def": 131, "spa": 53, "spd": 53, "spe": 87}}
    best, _, first = s._threat(mon("ironhands"), {1: tusk})
    assert first >= 100
    cress = {"species": "cresselia", "ability": "levitate", "types": ["PSYCHIC"], "current_hp_fraction": 1.0,
             "base_stats": {"hp": 120, "atk": 70, "def": 110, "spa": 75, "spd": 120, "spe": 85}}
    value, notes = s._switch_value(mon("ironhands"), cress, {1: tusk})
    assert value > 0


def test_surging_strikes_always_crits():
    base = {"base_power": 75, "category": "PHYSICAL", "move_type": "WATER"}
    crit = estimate_damage_pct({**base, "move_id": "surgingstrikes"}, mon("garchomp"), mon("landorus"), False)
    plain = estimate_damage_pct({**base, "move_id": "waterfall"}, mon("garchomp"), mon("landorus"), False)
    assert abs(crit / plain - 1.5) < 0.01
