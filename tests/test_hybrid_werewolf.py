"""The hybrid agent's Werewolf safeguards: code-level rules around the model's choices."""

import json

import pytest

import agent.hybrid_llm_agent as h
from altruagent import SendMessage, TERMINATE_MESSAGING
from test_werewolf_inference import N, make_state

WOLF_OBS = "=== Werewolf ===\nYour role: WOLF\nYour fellow wolves: Player4, Player9\n"
VOTES = [(i, f"Vote to eliminate Player{i}") for i in range(N) if i != 2] + [(N, "Abstain")]


class Ctx:
    def __init__(self, seat=2):
        self.seat_position = seat
        self.game_type = "werewolf"
        self.session_id = "s-test"
        self.agent_id = "a"
        self.tournament_id = None


class ScriptedProvider:
    """Returns the queued answers in order and records every prompt."""
    model = "fake"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def complete_structured(self, messages, name, schema, *, timeout=None):
        self.prompts.append(json.loads(messages[1]["content"]))
        return self.answers.pop(0)


@pytest.fixture(autouse=True)
def _logs_to_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(h, "LOG_DIR", tmp_path / "logs")
    return tmp_path / "logs"


def test_wolf_is_never_offered_a_fellow_wolf_to_vote_for():
    provider = ScriptedProvider({"action_id": "4", "reasoning_summary": "x"}, {"action_id": "5", "reasoning_summary": "x"})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    result = agent.choose_action(make_state(me=2, observation=WOLF_OBS, legal=VOTES), Ctx())
    offered = {a["action_id"] for a in provider.prompts[0]["legal_actions"]}
    assert "4" not in offered and "9" not in offered
    assert result.action.label == "Vote to eliminate Player5"  # "4" was rejected, the retry was used


def test_wolf_reasoning_is_not_published():
    provider = ScriptedProvider({"action_id": "5", "reasoning_summary": "Player4 is my fellow wolf so I vote 5."})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    result = agent.choose_action(make_state(me=2, observation=WOLF_OBS, legal=VOTES), Ctx())
    assert "wolf" not in result.reasoning_summary.lower()
    assert result.reasoning_summary == "Voted for Player5 based on today's discussion."


def test_villager_reasoning_is_published():
    provider = ScriptedProvider({"action_id": "5", "reasoning_summary": "Player5 voted out a villager."})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    result = agent.choose_action(make_state(me=2, observation="Your role: VILLAGER", legal=VOTES), Ctx())
    assert result.reasoning_summary == "Player5 voted out a villager."


def test_fallback_never_abstains_or_picks_a_fellow_wolf():
    bad = {"action_id": "not-a-seat", "reasoning_summary": ""}
    agent = h.LLMAgent(ScriptedProvider(bad, bad), log=lambda *_: None)
    result = agent.choose_action(make_state(me=2, observation=WOLF_OBS, legal=VOTES), Ctx())
    assert result.action.label not in ("Abstain", "Vote to eliminate Player4", "Vote to eliminate Player9")


def test_wolf_public_leak_is_rejected_and_rewritten():
    leak = {"decision": "send", "message": "Let's stay under the radar and aim for a village player.", "recipient": None}
    clean = {"decision": "send", "message": "Let's hear from everyone before we decide on a vote.", "recipient": None}
    provider = ScriptedProvider(leak, clean)
    agent = h.LLMAgent(provider, log=lambda *_: None)
    # Both allies are dead, so no private message is required first; only the leak check applies.
    alive = [i for i in range(N) if i not in (4, 9)]
    st = make_state(me=2, observation=WOLF_OBS, legal=[], alive=alive)
    st.phase = "messaging"
    msg = agent.choose_message(st, Ctx())
    assert isinstance(msg, SendMessage) and msg.content == clean["message"] and not msg.recipients


def test_wolf_is_told_to_message_each_fellow_wolf_and_can_do_it_privately():
    private = {"decision": "send", "message": "Kill Player7 tonight.", "recipient": 4}
    provider = ScriptedProvider(private)
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=2, observation=WOLF_OBS, legal=[])
    st.phase = "messaging"
    msg = agent.choose_message(st, Ctx())
    assert msg.recipients == [4]
    assert "[4, 9]" in provider.prompts[0]["instructions"]  # not yet messaged: both allies


def test_villager_private_message_to_any_seat_is_allowed_but_not_to_self():
    provider = ScriptedProvider({"decision": "send", "message": "hi", "recipient": 0},
                                {"decision": "end", "message": "", "recipient": None})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=0, observation="Your role: VILLAGER", legal=[])
    st.phase = "messaging"
    assert agent.choose_message(st, Ctx(seat=0)) is TERMINATE_MESSAGING  # seat 0 is itself: retried, then ended


def test_decisions_are_logged_per_game_and_seat(_logs_to_tmp):
    provider = ScriptedProvider({"action_id": "5", "reasoning_summary": "x"})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    agent.choose_action(make_state(me=2, observation=WOLF_OBS, legal=VOTES), Ctx())
    lines = (_logs_to_tmp / "werewolf" / "s-test" / "seat2.jsonl").read_text().splitlines()
    entry = json.loads(lines[0])
    assert entry["role"] == "werewolf" and entry["answer"]["action_id"] == "5"
    assert "werewolf_analysis" in entry["prompt"]


SEER_OBS = "=== Werewolf ===\nYour role: SEER\nYour investigations: Player12 is villager, Player8 is villager\n"


def test_seer_is_not_offered_players_it_already_checked():
    legal = [(i, f"Investigate Player{i}") for i in range(N) if i not in (3, 8)]  # 8 is dead
    provider = ScriptedProvider({"action_id": "12", "reasoning_summary": "x"}, {"action_id": "5", "reasoning_summary": "x"})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    alive = [i for i in range(N) if i != 8]
    result = agent.choose_action(make_state(me=3, observation=SEER_OBS, alive=alive, phase="night_seer", legal=legal), Ctx(3))
    offered = {a["action_id"] for a in provider.prompts[0]["legal_actions"]}
    assert "12" not in offered
    assert result.action.label == "Investigate Player5"
    assert result.reasoning_summary == "Night action submitted."


def test_wolf_must_message_an_ally_privately_before_talking_publicly():
    public = {"decision": "send", "message": "Player7 voted out a villager. Why, Player7?", "recipient": None}
    private = {"decision": "send", "message": "Kill Player7 tonight.", "recipient": 9}
    provider = ScriptedProvider(public, private)
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=2, observation=WOLF_OBS, legal=[])
    st.phase = "messaging"
    msg = agent.choose_message(st, Ctx())
    assert msg.recipients == [9]  # the public message was refused, the retry went to an ally


def test_wolf_cannot_end_discussion_before_messaging_allies():
    end = {"decision": "end", "message": "", "recipient": None}
    private = {"decision": "send", "message": "Target Player7.", "recipient": 4}
    agent = h.LLMAgent(ScriptedProvider(end, private), log=lambda *_: None)
    st = make_state(me=2, observation=WOLF_OBS, legal=[])
    st.phase = "messaging"
    assert agent.choose_message(st, Ctx()).recipients == [4]


SEER_VILLAGER_ONLY = "=== Werewolf ===\nYour role: SEER\nYour investigations: Player8 is villager\n"


def test_seer_cannot_reveal_a_villager_only_result_early():
    reveal = {"decision": "send", "message": "My investigation confirms Player8 is a villager.", "recipient": None}
    quiet = {"decision": "send", "message": "Player7 accused Player3 with no reason. Why, Player7?", "recipient": None}
    provider = ScriptedProvider(reveal, quiet)
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=10, observation=SEER_VILLAGER_ONLY, legal=[], day=1)
    st.phase = "messaging"
    msg = agent.choose_message(st, Ctx(seat=10))
    assert msg.content == quiet["message"]
    assert "Do NOT reveal yet" in provider.prompts[0]["instructions"]


def test_seer_may_reveal_once_it_has_found_a_wolf():
    obs = "=== Werewolf ===\nYour role: SEER\nYour investigations: Player5 is wolf\n"
    reveal = {"decision": "send", "message": "I am the seer: Player5 is a wolf. Vote Player5.", "recipient": None}
    agent = h.LLMAgent(ScriptedProvider(reveal), log=lambda *_: None)
    st = make_state(me=10, observation=obs, legal=[], day=2)
    st.phase = "messaging"
    assert agent.choose_message(st, Ctx(seat=10)).content == reveal["message"]


def test_seer_may_reveal_against_a_counterclaim():
    reveal = {"decision": "send", "message": "I am the real seer; Player3 is lying.", "recipient": None}
    agent = h.LLMAgent(ScriptedProvider(reveal), log=lambda *_: None)
    st = make_state(me=10, observation=SEER_VILLAGER_ONLY, legal=[], day=2,
                    messages=[(3, [], "I am the seer. Player10 is a wolf.")])
    st.phase = "messaging"
    assert agent.choose_message(st, Ctx(seat=10)).content == reveal["message"]


def test_villager_vote_is_steered_to_a_clear_top_suspect():
    # Two wolves already voted out; Player13 voted elsewhere both times, everyone else voted with the town.
    alive = [0, 1, 3, 5, 6, 9, 11, 12, 13]
    dead = [(4, "villager", 1, "vote"), (2, "wolf", 2, "vote"), (10, "wolf", 3, "vote"),
            (7, "seer", 3, "night_kill"), (8, "villager", 2, "night_kill")]
    votes = [(2, {s: 2 for s in alive if s != 13} | {13: 3, 10: 12}, 2),
             (3, {s: 10 for s in alive if s != 13} | {13: 12}, 10)]
    legal = [(i, f"Vote to eliminate Player{i}") for i in alive if i != 0] + [(N, "Abstain")]
    provider = ScriptedProvider({"action_id": "13", "reasoning_summary": "x"})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=0, observation="Your role: VILLAGER", alive=alive, dead=dead, votes=votes, day=4, legal=legal)
    agent.choose_action(st, Ctx(seat=0))
    facts = provider.prompts[0]["werewolf_analysis"]["facts"]
    assert facts["top_suspects"][0]["player"] == "Player13"
    assert facts["clear_top_suspect"] == "Player13"
    assert "Player13" in provider.prompts[0]["instructions"]


def test_seer_is_never_offered_a_player_it_cleared_in_the_vote():
    obs = "=== Werewolf ===\nYour role: SEER\nYour investigations: Player1 is villager, Player6 is villager\n"
    provider = ScriptedProvider({"action_id": "5", "reasoning_summary": "x"})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    legal = [(i, f"Vote to eliminate Player{i}") for i in range(N) if i != 11] + [(N, "Abstain")]
    agent.choose_action(make_state(me=11, observation=obs, legal=legal, day=3), Ctx(seat=11))
    offered = {a["action_id"] for a in provider.prompts[0]["legal_actions"]}
    assert "1" not in offered and "6" not in offered and "5" in offered


def test_seer_may_reveal_to_save_a_cleared_player_under_pressure():
    obs = "=== Werewolf ===\nYour role: SEER\nYour investigations: Player1 is villager\n"
    reveal = {"decision": "send", "message": "I am the seer and I checked Player1: villager. Don't vote them.", "recipient": None}
    agent = h.LLMAgent(ScriptedProvider(reveal), log=lambda *_: None)
    st = make_state(me=11, observation=obs, legal=[], day=2, messages=[
        (6, [], "I'm voting for Player1."), (9, [], "I'm voting for Player1 too.")])
    st.phase = "messaging"
    assert agent.choose_message(st, Ctx(seat=11)).content == reveal["message"]


def test_villager_cannot_vote_out_a_credible_seer_and_is_told_its_wolf_call():
    alive = [i for i in range(N) if i not in (1, 6)]
    dead = [(1, "villager", 2, "vote"), (6, "villager", 3, "vote")]
    msgs = [(11, [], "I am the seer: Player1 is a villager, Player6 is a villager, Player2 is a wolf.")]
    legal = [(i, f"Vote to eliminate Player{i}") for i in alive if i != 0] + [(N, "Abstain")]
    provider = ScriptedProvider({"action_id": "2", "reasoning_summary": "x"})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    agent.choose_action(make_state(me=0, observation="Your role: VILLAGER", alive=alive, dead=dead,
                                   day=4, legal=legal, messages=msgs), Ctx(seat=0))
    offered = {a["action_id"] for a in provider.prompts[0]["legal_actions"]}
    assert "11" not in offered
    assert "Player2" in provider.prompts[0]["instructions"]


def test_every_wolf_plays_the_lead_wolfs_named_target():
    # Player2 is the lowest-seat living wolf; it privately named Player7 during day 1.
    obs = "=== Werewolf ===\nYour role: WOLF\nYour fellow wolves: Player2, Player9\n"
    kills = [(i, f"Kill Player{i}") for i in range(N) if i not in (2, 4, 9)]
    provider = ScriptedProvider()  # must not be asked: the target is fixed
    agent = h.LLMAgent(provider, log=lambda *_: None)
    day1 = make_state(me=4, observation=obs, legal=[], day=1, phase="day_vote",
                      messages=[(2, [4], "Kill Player7 tonight, they are the seer-like one.")])
    agent._remember(day1)
    provider.answers = [{"action_id": "12", "reasoning_summary": "x"}]
    result = agent.choose_action(make_state(me=4, observation=obs, legal=kills, day=2, phase="night_wolf"), Ctx(seat=4))
    assert result.action.label == "Kill Player7"


def test_lead_wolf_without_a_named_target_lets_the_model_choose():
    kills = [(i, f"Kill Player{i}") for i in range(N) if i not in (2, 4, 9)]
    provider = ScriptedProvider({"action_id": "12", "reasoning_summary": "x"})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    result = agent.choose_action(make_state(me=2, observation=WOLF_OBS.replace("Player4, Player9", "Player4, Player9"),
                                            legal=kills, day=2, phase="night_wolf"), Ctx(seat=2))
    assert result.action.label == "Kill Player12"


ACCUSATIONS = [(6, [], "I'm voting for Player2, they have been quiet and suspicious."),
               (9, [], "I suspect Player2 as well.")]


def test_accused_villager_is_told_to_defend_and_gets_an_extra_message():
    provider = ScriptedProvider({"decision": "send", "message": "Player6: I voted for Player1, a revealed wolf.", "recipient": None},
                                {"decision": "send", "message": "Player8 voted out a villager on day 1.", "recipient": None},
                                {"decision": "send", "message": "Third message.", "recipient": None})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=2, observation="Your role: VILLAGER", legal=[], day=2, messages=ACCUSATIONS)
    st.phase = "messaging"
    first = agent.choose_message(st, Ctx(seat=2))
    p = provider.prompts[0]
    assert "DEFEND YOURSELF" in p["instructions"] and {a["from"] for a in p["accusations_against_you_today"]} == {"Player6", "Player9"}
    assert isinstance(first, SendMessage)
    agent.choose_message(st, Ctx(seat=2))
    assert "DEFEND YOURSELF" not in provider.prompts[1]["instructions"]   # answered once per round
    third = agent.choose_message(st, Ctx(seat=2))                        # budget 2 + 1 for the defence
    assert isinstance(third, SendMessage)
    assert agent.choose_message(st, Ctx(seat=2)) is TERMINATE_MESSAGING


def test_unaccused_player_gets_no_defence_prompt():
    provider = ScriptedProvider({"decision": "end", "message": "", "recipient": None})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=3, observation="Your role: VILLAGER", legal=[], day=2, messages=ACCUSATIONS)
    st.phase = "messaging"
    agent.choose_message(st, Ctx(seat=3))
    assert "DEFEND YOURSELF" not in provider.prompts[0]["instructions"]


def test_accused_wolf_messages_its_allies_first_then_defends_as_a_villager():
    provider = ScriptedProvider({"decision": "send", "message": "Kill Player7 tonight.", "recipient": 4},
                                {"decision": "send", "message": "Target Player7.", "recipient": 9},
                                {"decision": "send", "message": "Player6, I voted with the town on day 1.", "recipient": None})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=2, observation=WOLF_OBS, legal=[], day=2, messages=ACCUSATIONS)
    st.phase = "messaging"
    for _ in range(3):
        agent.choose_message(st, Ctx())
    assert "DEFEND YOURSELF" not in provider.prompts[0]["instructions"]   # ally message comes first
    assert "DEFEND YOURSELF" in provider.prompts[2]["instructions"]
    assert "As a wolf" in provider.prompts[2]["instructions"]


def test_seer_under_pressure_may_reveal():
    obs = "=== Werewolf ===\nYour role: SEER\nYour investigations: Player8 is villager\n"
    reveal = {"decision": "send", "message": "I am the seer: Player8 is a villager. Don't vote me out.", "recipient": None}
    provider = ScriptedProvider(reveal)
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=2, observation=obs, legal=[], day=2, messages=ACCUSATIONS)
    st.phase = "messaging"
    assert agent.choose_message(st, Ctx(seat=2)).content == reveal["message"]
    assert "reveal now" in provider.prompts[0]["instructions"]


SEER_CLAIM = [(7, [], "I am the seer: Player4 is a wolf.")]


def test_claimed_seer_is_the_top_night_kill():
    from agent.werewolf_inference import WerewolfInference
    from types import SimpleNamespace
    inf = WerewolfInference()
    inf.observe(make_state(me=2, observation=WOLF_OBS, day=1, messages=SEER_CLAIM))
    inf.day = 1  # a different, trusted player also accused a wolf
    inf._ingest_message(SimpleNamespace(index=99, type="chat", sender=11, recipients=[], content="I suspect Player9."))
    kills = [(i, f"Kill Player{i}") for i in range(N) if i not in (2, 4, 9)]
    a = inf.update(make_state(me=2, observation=WOLF_OBS, day=2, phase="night_wolf", legal=kills), None)
    team = a["werewolf_team_analysis"]
    assert team["nighttime_target_rankings"][0]["player"] == "Player7"
    assert team["living_claimed_seers"] == ["Player7"]


def test_wolf_is_not_offered_a_day_vote_on_a_seer_the_town_is_not_doubting():
    provider = ScriptedProvider({"action_id": "5", "reasoning_summary": "x"})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    agent.choose_action(make_state(me=2, observation=WOLF_OBS, legal=VOTES, day=2, messages=SEER_CLAIM), Ctx())
    assert "7" not in {a["action_id"] for a in provider.prompts[0]["legal_actions"]}


def test_wolf_may_join_once_the_town_piles_on_the_seer():
    msgs = SEER_CLAIM + [(s, [], "I'm voting for Player7, the seer claim is fake.") for s in (1, 3, 5)]
    provider = ScriptedProvider({"action_id": "7", "reasoning_summary": "x"})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    agent.choose_action(make_state(me=2, observation=WOLF_OBS, legal=VOTES, day=2, messages=msgs), Ctx())
    assert "7" in {a["action_id"] for a in provider.prompts[0]["legal_actions"]}


def test_wolf_public_attack_on_the_seer_is_refused_but_reporting_it_is_fine():
    attack = {"decision": "send", "message": "Player7 is lying about being the seer. Vote Player7 out.", "recipient": None}
    report = {"decision": "send", "message": "Player7 claims to be the seer; let's hear more before deciding.", "recipient": None}
    provider = ScriptedProvider(attack, report)
    agent = h.LLMAgent(provider, log=lambda *_: None)
    agent._wolves_messaged = {4, 9}  # allies already messaged this round
    st = make_state(me=2, observation=WOLF_OBS, legal=[], day=2, messages=SEER_CLAIM)
    st.phase = "messaging"
    agent._round = st.state_version
    assert agent.choose_message(st, Ctx()).content == report["message"]
    assert "Player7 claimed seer" in provider.prompts[0]["instructions"]


def test_lead_wolf_is_told_to_name_the_seer():
    provider = ScriptedProvider({"decision": "send", "message": "Kill Player7 tonight.", "recipient": 4})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=2, observation=WOLF_OBS, legal=[], day=2, messages=SEER_CLAIM)
    st.phase = "messaging"
    agent.choose_message(st, Ctx())
    assert "As LEAD wolf, name Player7" in provider.prompts[0]["instructions"]


def test_wolf_cannot_publicly_push_a_vote_on_its_teammate():
    bus = {"decision": "send", "message": "I'm voting Player4 because Player7, a claimed seer, identified them as a wolf.", "recipient": None}
    other = {"decision": "send", "message": "Player11 voted out a villager on day 1. Why, Player11?", "recipient": None}
    provider = ScriptedProvider(bus, other)
    agent = h.LLMAgent(provider, log=lambda *_: None)
    agent._wolves_messaged = {4, 9}
    st = make_state(me=2, observation=WOLF_OBS, legal=[], day=2, messages=SEER_CLAIM)
    st.phase = "messaging"
    agent._round = st.state_version
    assert agent.choose_message(st, Ctx()).content == other["message"]


@pytest.mark.parametrize("text", [
    "I believe Player7's claim as seer needs scrutiny. What do others think about Player7's credibility?",
    "I find Player7's claim questionable; their role as seer may be a ruse.",
])
def test_soft_doubts_about_the_seer_count_as_attacks(text):
    assert h._attacks_on(text, [7]) == 7


def test_reporting_the_seer_is_not_an_attack():
    assert h._attacks_on("Player7 says Player3 is a wolf; let's hear Player3 first.", [7]) is None


SEER_FOUND_WOLF = "=== Werewolf ===\nYour role: SEER\nYour investigations: Player1 is villager, Player10 is wolf\n"


def test_seer_that_found_a_wolf_must_reveal_explicitly():
    hint = {"decision": "send", "message": "Player10 voted to eliminate non-wolves on both days. Let's target them!", "recipient": None}
    end = {"decision": "end", "message": "", "recipient": None}
    reveal = {"decision": "send", "message": "I am the seer: Player1 is a villager, Player10 is a wolf. Vote Player10.", "recipient": None}
    provider = ScriptedProvider(hint, end) 
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=2, observation=SEER_FOUND_WOLF, legal=[], day=3)
    st.phase = "messaging"
    assert agent.choose_message(st, Ctx(seat=2)) is TERMINATE_MESSAGING  # both refused -> fallback ends the round
    assert "REQUIRED NOW: you found a wolf" in provider.prompts[0]["instructions"]
    assert "Player10 is a wolf" in provider.prompts[0]["instructions"]
    provider2 = ScriptedProvider(reveal)
    agent2 = h.LLMAgent(provider2, log=lambda *_: None)
    assert agent2.choose_message(st, Ctx(seat=2)).content == reveal["message"]


def test_seer_votes_for_the_wolf_it_found():
    provider = ScriptedProvider({"action_id": "10", "reasoning_summary": "x"})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    legal = [(i, f"Vote to eliminate Player{i}") for i in range(N) if i != 2] + [(N, "Abstain")]
    agent.choose_action(make_state(me=2, observation=SEER_FOUND_WOLF, legal=legal, day=3), Ctx(seat=2))
    assert {a["action_id"] for a in provider.prompts[0]["legal_actions"]} == {"10"}


def test_villager_is_told_to_call_out_a_wolf_slip():
    msgs = [(10, [], "I vote for Player5 because eliminating a non-wolf improves our position.")]
    provider = ScriptedProvider({"decision": "end", "message": "", "recipient": None})
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=0, observation="Your role: VILLAGER", legal=[], day=1, messages=msgs)
    st.phase = "messaging"
    agent.choose_message(st, Ctx(seat=0))
    assert "WOLF SLIP: Player10" in provider.prompts[0]["instructions"]


DAY1_SUSPECT = [(s, [], "I'm voting for Player0, they've been quiet.") for s in (1, 3, 5)]


def test_lead_wolf_cannot_name_todays_leading_suspect():
    doomed = {"decision": "send", "message": "Let's go with Player0 for tonight's kill target.", "recipient": 4}
    trusted = {"decision": "send", "message": "Kill Player7 tonight.", "recipient": 4}
    provider = ScriptedProvider(doomed, trusted)
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=2, observation=WOLF_OBS, legal=[], day=1, messages=DAY1_SUSPECT)
    st.phase = "messaging"
    assert agent.choose_message(st, Ctx()).content == trusted["message"]
    assert "Not allowed today: Player0" in provider.prompts[0]["instructions"]


def test_if_the_named_target_died_wolves_play_the_top_ranked_target():
    # Lead (seat 2 = me) named Player0 on day 1; Player0 was then voted out. Night 2: no model call, rank #1 is played.
    alive = [i for i in range(N) if i != 0]
    kills = [(i, f"Kill Player{i}") for i in alive if i not in (2, 4, 9)]
    provider = ScriptedProvider()
    agent = h.LLMAgent(provider, log=lambda *_: None)
    agent._remember(make_state(me=2, observation=WOLF_OBS, legal=[], day=1,
                               messages=[(2, [4], "Kill Player0 tonight.")]))
    st = make_state(me=2, observation=WOLF_OBS, legal=kills, day=2, phase="night_wolf", alive=alive,
                    dead=[(0, "villager", 1, "vote")])
    result = agent.choose_action(st, Ctx())
    top = agent._werewolf.update(st, Ctx())["werewolf_team_analysis"]["nighttime_target_rankings"][0]["player"]
    assert result.action.label == f"Kill {top}"
    assert provider.prompts == []


def test_nobody_may_accuse_their_own_seat_but_quoting_an_accuser_is_fine():
    self_accuse = {"decision": "send", "message": "I suspect Player3 due to their repeated accusations. I will vote for Player3 today.", "recipient": None}
    quote = {"decision": "send", "message": 'Player6 said "I\'m voting for Player3". I voted with the town on day 1.', "recipient": None}
    provider = ScriptedProvider(self_accuse, quote)
    agent = h.LLMAgent(provider, log=lambda *_: None)
    st = make_state(me=3, observation="Your role: VILLAGER", legal=[], day=2)
    st.phase = "messaging"
    assert agent.choose_message(st, Ctx(seat=3)).content == quote["message"]


def test_wolf_may_join_but_not_start_a_push():
    start = {"decision": "send", "message": "I'm voting for Player0 because they have not participated at all.", "recipient": None}
    question = {"decision": "send", "message": "Player0, what do you think about today's vote?", "recipient": None}
    provider = ScriptedProvider(start, question)
    agent = h.LLMAgent(provider, log=lambda *_: None)
    agent._wolves_messaged = {4, 9}
    st = make_state(me=2, observation=WOLF_OBS, legal=[], day=1); st.phase = "messaging"
    agent._round = st.state_version
    assert agent.choose_message(st, Ctx()).content == question["message"]   # nobody accused Player0 yet
    # once two others push Player0, joining is allowed
    joined = {"decision": "send", "message": "I'm voting for Player0 too, their silence worries me.", "recipient": None}
    agent2 = h.LLMAgent(ScriptedProvider(joined), log=lambda *_: None)
    agent2._wolves_messaged = {4, 9}
    msgs = [(s, [], "I'm voting for Player0.") for s in (5, 7)]
    st2 = make_state(me=2, observation=WOLF_OBS, legal=[], day=1, messages=msgs); st2.phase = "messaging"
    agent2._round = st2.state_version
    assert agent2.choose_message(st2, Ctx()).content == joined["message"]


def test_wolf_sticks_to_one_target_a_day():
    msgs = [(s, [], "I'm voting for Player0.") for s in (5, 7)] + [(s, [], "I'm voting for Player1.") for s in (8, 11)]
    first = {"decision": "send", "message": "I'm voting for Player0 too.", "recipient": None}
    second = {"decision": "send", "message": "I'm also voting for Player1.", "recipient": None}
    other = {"decision": "send", "message": "Let's settle on one name.", "recipient": None}
    agent = h.LLMAgent(ScriptedProvider(first, second, other), log=lambda *_: None)
    agent._wolves_messaged = {4, 9}
    st = make_state(me=2, observation=WOLF_OBS, legal=[], day=1, messages=msgs); st.phase = "messaging"
    agent._round = st.state_version
    assert agent.choose_message(st, Ctx()).content == first["message"]
    assert agent.choose_message(st, Ctx()).content == other["message"]     # second target refused
