"""Pokémon time budgets in the hybrid agent: one 7-minute bank covers the whole battle
(empty bank = forfeit), and the platform plays a random move at ~50 s per decision."""

from types import SimpleNamespace

import agent.hybrid_llm_agent as h
from altruagent import GameState


def state(phase, clock=None):
    obs = {"phase": phase}
    if clock is not None:
        obs["clock"] = clock
    return GameState.from_mcp_state({"session_id": "s", "game_type": "pokemon_vgc_doubles_draft", "status": "in_progress",
                                     "state_version": 1, "phase": phase, "observation": obs, "is_terminal": False})


CTX = SimpleNamespace(game_type="pokemon_vgc_doubles_draft")


def test_draft_and_preview_budgets():
    assert h._time_budget(state("draft"), CTX) == h.POKEMON_DRAFT_SECONDS < 15
    assert h._time_budget(state("team_preview"), CTX) == h.POKEMON_PREVIEW_SECONDS < 85


def test_battle_decision_is_capped_when_the_bank_is_full():
    assert h._time_budget(state("moving", {"decision_seconds_left": 50, "bank_seconds_left": 420}), CTX) == 15


def test_battle_decision_shrinks_with_the_bank():
    assert h._time_budget(state("moving", {"decision_seconds_left": 50, "bank_seconds_left": 60}), CTX) == 5


def test_battle_decision_respects_the_decision_clock():
    assert h._time_budget(state("moving", {"decision_seconds_left": 12, "bank_seconds_left": 400}), CTX) == 4


def test_nearly_empty_bank_means_no_model_call():
    # below MIN_ATTEMPT_SECONDS the agent plays its fallback at once
    assert h._time_budget(state("moving", {"decision_seconds_left": 30, "bank_seconds_left": 20}), CTX) < h.MIN_ATTEMPT_SECONDS


def test_no_clock_yet_uses_the_cap():
    assert h._time_budget(state("moving"), CTX) == h.POKEMON_BATTLE_SECONDS


def test_other_games_have_no_budget():
    assert h._time_budget(state("moving"), SimpleNamespace(game_type="werewolf")) is None


def test_a_whole_battle_fits_in_the_bank():
    # 25 decisions that each use their full budget never empty the 420 s bank
    bank = 420.0
    for _ in range(25):
        spent = h._time_budget(state("moving", {"decision_seconds_left": 50, "bank_seconds_left": bank}), CTX)
        bank -= spent + 1.0  # +1 s for reading the state and sending the move
    assert bank > 0
