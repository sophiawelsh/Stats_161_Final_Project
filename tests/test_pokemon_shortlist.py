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


def test_effectiveness_and_damage_basics():
    assert effectiveness("GROUND", ["FIGHTING", "ELECTRIC"]) == 2
    assert effectiveness("ELECTRIC", ["GROUND", "FLYING"]) == 0
    weak = estimate_damage_pct({"base_power": 100, "category": "PHYSICAL", "move_type": "GROUND"},
                               mon("garchomp"), mon("ironhands"), spread=False)
    neutral = estimate_damage_pct({"base_power": 100, "category": "PHYSICAL", "move_type": "GROUND"},
                                  mon("garchomp"), mon("porygon2"), spread=False)
    assert weak > neutral > 0


def test_fake_out_is_offered_on_the_first_turn_only():
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"],
                         [["thunderbolt"], ["fakeout", "drainpunch"]], turn=1, version=1)
    first = sl.doubles_choice(action, state)
    assert any(o.get("move_id") == "fakeout" for o in shown(first, 1)["options"])
    action, state = make(["thundurus", "ironhands"], ["incineroar", "porygon2"],
                         [["thunderbolt"], ["fakeout", "drainpunch"]], turn=2, version=2)
    second = sl.doubles_choice(action, state)
    assert not any(o.get("move_id") == "fakeout" for o in shown(second, 1)["options"])
    assert any("fakeout" in r for r in shown(second, 1)["removed_by_code"])


def test_fake_out_comes_back_after_switching_out_and_in():
    sl = PokemonShortlist()
    for turn, ours in ((1, ["thundurus", "ironhands"]), (2, ["thundurus", "ironhands"]),
                       (3, ["thundurus", "garchomp"]), (4, ["thundurus", "ironhands"])):
        moves = [["thunderbolt"], ["fakeout", "drainpunch"] if ours[1] == "ironhands" else ["dragonclaw"]]
        action, state = make(ours, ["incineroar", "porygon2"], moves, turn=turn, version=turn)
        choice = sl.doubles_choice(action, state)
    assert any(o.get("move_id") == "fakeout" for o in shown(choice, 1)["options"])


def test_second_protect_in_a_row_is_flagged_and_ranked_last():
    sl = PokemonShortlist()
    action, state = make(["garchomp", "ironhands"], ["incineroar", "porygon2"],
                         [["protect", "dragonclaw"], ["drainpunch"]], turn=1, version=1)
    choice = sl.doubles_choice(action, state)
    choice.build({"slot_0": {"option": 0, "target": None}, "slot_1": {"option": 0, "target": 1}})
    action, state = make(["garchomp", "ironhands"], ["incineroar", "porygon2"],
                         [["protect", "dragonclaw"], ["drainpunch"]], turn=2, version=2)
    choice = sl.doubles_choice(action, state)
    protect = next(o for o in shown(choice, 0)["options"] if o.get("move_id") == "protect")
    assert any("in a row usually fails" in n for n in protect["code_assessment"])
    assert not shown(choice, 0)["shortlist"][0].startswith("protect")


def test_earthquake_next_to_iron_hands_warns_about_the_partner():
    sl = PokemonShortlist()
    action, state = make(["garchomp", "ironhands"], ["incineroar", "porygon2"],
                         [["earthquake", "dragonclaw"], ["drainpunch"]])
    choice = sl.doubles_choice(action, state)
    eq = next(o for o in shown(choice, 0)["options"] if o.get("move_id") == "earthquake")
    assert any("also hits your partner ironhands (x2" in n for n in eq["code_assessment"])


def test_damaging_moves_cannot_target_our_own_side_or_an_immune_foe():
    sl = PokemonShortlist()
    action, state = make(["thundurus", "ironhands"], ["landorus", "porygon2"],
                         [["thunderbolt"], ["drainpunch"]])
    choice = sl.doubles_choice(action, state)
    tb = next(o for o in shown(choice, 0)["options"] if o.get("move_id") == "thunderbolt")
    assert [t["target"] for t in tb["targets"]] == [2]           # not the ally (-2), not immune Landorus (1)
    dp = next(o for o in shown(choice, 1)["options"] if o.get("move_id") == "drainpunch")
    assert all(t["target"] > 0 for t in dp["targets"])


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
    assert "shortlist" in provider.prompts[0]["slots"][0]


def test_earthquake_next_to_a_weak_partner_needs_the_partner_to_protect():
    from examples.llm.base import InvalidChoice
    sl = PokemonShortlist()
    action, state = make(["garchomp", "ironhands"], ["incineroar", "porygon2"],
                         [["earthquake", "dragonclaw"], ["drainpunch", "protect"]])
    choice = sl.doubles_choice(action, state)
    with pytest.raises(InvalidChoice, match="also hits your partner ironhands"):
        choice.build({"slot_0": {"option": 0, "target": 0}, "slot_1": {"option": 0, "target": 1}})
    ok = choice.build({"slot_0": {"option": 0, "target": 0}, "slot_1": {"option": 1, "target": None}})
    assert ok["slot_1"]["move_id"] == "protect"


def test_earthquake_next_to_an_immune_partner_is_fine():
    sl = PokemonShortlist()
    action, state = make(["garchomp", "thundurus"], ["incineroar", "porygon2"],
                         [["earthquake", "dragonclaw"], ["thunderbolt"]])
    payload = sl.doubles_choice(action, state).build({"slot_0": {"option": 0, "target": 0}, "slot_1": {"option": 0, "target": 2}})
    assert payload["slot_0"]["move_id"] == "earthquake"
