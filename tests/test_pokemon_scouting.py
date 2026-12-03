"""Scouting guidance for the Pokémon draft and Team Preview (agent/pokemon_scouting.py)."""

from agent.pokemon_scouting import MOVE_TYPES, draft_guidance, preview_guidance, record


def test_records_and_tiers():
    assert record("Archaludon")["tier"].startswith("A")
    assert record("wochien")["tier"].startswith("C")          # ids and display names both work
    assert record("Pikachu") is None


def test_draft_guidance_ranks_available_cards_and_flags_threats():
    obs = {"available_cards": [{"card_id": "vgc-wo-chien", "species": "Wo-Chien"},
                               {"card_id": "vgc-archaludon", "species": "Archaludon"},
                               {"card_id": "vgc-garchomp", "species": "Garchomp"}]}
    g = draft_guidance(obs)
    assert g["available_cards_by_scouted_win_rate"][0]["species"] == "Archaludon"
    assert g["available_cards_by_scouted_win_rate"][-1]["species"] == "Wo-Chien"
    assert g["top_threats_in_pool"] == ["Archaludon"]


def test_preview_finds_answers_and_gaps():
    obs = {"your_roster": [{"name": "Iron Hands", "species": "ironhands", "moves": ["closecombat", "wildcharge"]},
                           {"name": "Tornadus", "species": "tornadus", "moves": ["bleakwindstorm", "tailwind"]}],
           "opponent_roster": [{"name": "Archaludon", "species": "archaludon", "types": ["STEEL", "DRAGON"]},
                               {"name": "Dondozo", "species": "dondozo", "types": ["WATER"]}]}
    g = preview_guidance(obs)
    assert g["super_effective_answers"]["Archaludon"] == ["Iron Hands (closecombat)"]
    assert g["opponent_top_threats"] == ["Archaludon"]
    assert g["no_super_effective_answer_to"] == []  # Wild Charge hits Dondozo (Water) super-effectively


def test_every_pool_move_has_a_known_type():
    assert all(t.isupper() for t in MOVE_TYPES.values()) and len(MOVE_TYPES) >= 60


def test_preview_shows_their_answers_to_our_team():
    from agent.pokemon_scouting import CARD_MOVES
    assert "closecombat" in CARD_MOVES["ironhands"]
    obs = {"your_roster": [{"name": "Archaludon", "species": "archaludon", "types": ["STEEL", "DRAGON"],
                            "moves": ["bodypress", "dracometeor", "flashcannon", "protect"]}],
           "opponent_roster": [{"name": "Iron Hands", "species": "ironhands", "types": ["FIGHTING", "ELECTRIC"], "moves": []},
                               {"name": "Garchomp", "species": "garchomp", "types": ["DRAGON", "GROUND"], "moves": []}]}
    g = preview_guidance(obs)
    hitters = g["their_super_effective_answers_to_ours"]["Archaludon"]
    assert any(h.startswith("Iron Hands") for h in hitters) and any(h.startswith("Garchomp") for h in hitters)
    assert g["our_most_threatened"] == []  # only 2 hitters: below the threshold of 3


def test_counter_draft_ranks_cards_that_beat_the_opponents_picks():
    from agent.pokemon_scouting import counter_draft
    obs = {"current_seat": "me",
           "rosters": {"me": [{"species": "Iron Hands"}, {"species": "Klefki"}, {"species": "Porygon2"}],
                       "them": [{"species": "Incineroar"}, {"species": "Urshifu-Rapid-Strike"}]},
           "available_cards": [{"species": "Iron Valiant"}, {"species": "Cresselia"}, {"species": "Tornadus"}]}
    r = counter_draft(obs)
    assert r["vs_opponent_picks"][0]["species"] == "Iron Valiant"
    assert set(r["vs_opponent_picks"][0]["hits_their_picks_super_effectively"]) == {"incineroar", "urshifurapidstrike"}
    assert r["our_roster_needs"] and "attacker" in r["our_roster_needs"][0]


def test_levitate_card_is_not_hit_by_ground():
    from agent.pokemon_scouting import _hits_hard
    assert _hits_hard("greattusk", "cresselia") == []
