"""Tests for agent/werewolf_inference.py against the state shapes documented in
https://api.altruagent-game.com/skill/werewolf (text observation, game_state
keyed by display name, players mapping names to seats)."""

from altruagent import GameState
import pytest

from agent.werewolf_inference import WerewolfInference, default_wolf_count

N = 14
NAMES = [f"Bot{i} (Official)" for i in range(N)]


def make_state(*, me, observation, alive=None, dead=(), votes=(), day=2, phase="day_vote",
               messages=(), legal=(), winner=None):
    alive = list(range(N)) if alive is None else alive
    return GameState.from_mcp_state({
        "session_id": "s1",
        "game_type": "werewolf",
        "status": "in_progress",
        "state_version": 5,
        "phase": "moving",
        "observation": observation,
        "is_terminal": False,
        "is_current_actor": bool(legal),
        "your_position": me,
        "players": [{"position": i, "name": NAMES[i], "agent_id": f"a{i}"} for i in range(N)],
        "game_state": {
            "day": day,
            "phase": phase,
            "alive": [NAMES[i] for i in alive],
            "dead": [{"day": d, "player": NAMES[s], "role": r, "cause": c} for s, r, d, c in dead],
            "vote_history": [
                {"day": d, "votes": {NAMES[v]: ("abstain" if t == "abstain" else NAMES[t]) for v, t in vs.items()},
                 "eliminated": NAMES[e] if e is not None else None}
                for d, vs, e in votes
            ],
            "winner": winner,
        },
        "new_messages": [
            {"seq": i, "sender": s, "recipients": r, "type": "chat", "content": c}
            for i, (s, r, c) in enumerate(messages)
        ],
        "legal_actions": {"state_version": 5, "actions": [
            {"action_id": str(a), "label": label, "input": {"session_id": "s1", "action_id": str(a), "state_version": 5}}
            for a, label in legal
        ]},
    })


class Ctx:
    def __init__(self, seat):
        self.seat_position = seat
        self.game_type = "werewolf"


def test_default_wolf_count_matches_platform_defaults():
    assert default_wolf_count(7) == 2
    assert default_wolf_count(11) == 2
    assert default_wolf_count(12) == 3
    assert default_wolf_count(14) == 3
    assert default_wolf_count(16) == 4


def test_wolf_reads_role_and_teammates_from_text_observation():
    obs = "=== Werewolf ===\nYour role: WOLF\nYour fellow wolves: Player4, Player9\n"
    inf = WerewolfInference()
    a = inf.update(make_state(me=2, observation=obs), Ctx(2))
    assert a["facts"]["your_role"] == "werewolf"
    assert a["facts"]["fellow_wolves"] == ["Player4", "Player9"]
    assert a["facts"]["wolves_total"] == 3
    assert a["players"]["Player4"]["confirmed_role"] == "werewolf"
    team = a["werewolf_team_analysis"]
    assert team["fellow_wolves_alive"] == ["Player4", "Player9"]
    # rankings never include a wolf
    ranked = {r["player"] for r in team["nighttime_target_rankings"]}
    assert not ranked & {"Player2", "Player4", "Player9"}


def test_seer_reads_investigations():
    obs = "=== Werewolf ===\nYour role: SEER\nYour investigations: Player0 is wolf, Player5 is villager\n"
    inf = WerewolfInference()
    legal = [(i, f"Investigate Player{i}") for i in range(N) if i != 3]
    a = inf.update(make_state(me=3, observation=obs, phase="night_seer", legal=legal), Ctx(3))
    assert a["facts"]["your_role"] == "seer"
    assert a["facts"]["your_investigations"] == {"Player0": "werewolf", "Player5": "villager"}
    assert a["players"]["Player0"]["suspicion_score"] == 100.0
    assert a["players"]["Player5"]["suspicion_score"] == 0.0
    prioritized = [p["player"] for p in a["seer_analysis"]["investigation_priorities"]]
    assert "Player0" not in prioritized and "Player5" not in prioritized and "Player3" not in prioritized


def test_deaths_and_votes_map_display_names_to_seats():
    obs = "=== Werewolf ===\nYour role: VILLAGER\nYou do not know anyone else's role.\n"
    alive = [i for i in range(N) if i not in (1, 6)]
    dead = [(1, "villager", 1, "vote"), (6, "seer", 2, "night_kill")]
    votes = [(1, {0: 1, 2: 1, 3: 1, 4: "abstain", 5: 7}, 1)]
    a = WerewolfInference().update(make_state(me=8, observation=obs, alive=alive, dead=dead, votes=votes), Ctx(8))
    f = a["facts"]
    assert f["alive"] == [f"Player{i}" for i in alive]
    assert {d["player"]: d["role"] for d in f["dead"]} == {"Player1": "villager", "Player6": "seer"}
    assert f["votes_by_day"]["day_1"]["Player4"] == "abstain"
    assert sorted(f["voted_out_a_revealed_nonwolf"]["Player1"]) == ["Player0", "Player2", "Player3"]
    assert f["wolves_total"] == 3 and f["wolves_alive"] == 3
    assert f["village_alive"] == len(alive) - 3
    assert f["village_margin"] == (len(alive) - 3) - 3
    # voting out an innocent raises suspicion above the baseline; an uninvolved player has no score
    p0, p9 = a["players"]["Player0"], a["players"]["Player9"]
    assert p9["suspicion_score"] is None and "note" in p9
    assert p0["role_estimates"]["werewolf"] > p9["role_estimates"]["werewolf"]
    assert p0["suspicion_score"] is not None
    # the seer is dead and known, so no living player is estimated as the seer
    assert all(p["role_estimates"]["seer"] == 0 for k, p in a["players"].items() if p["alive"])


def test_wolf_probabilities_respect_wolves_remaining():
    obs = "=== Werewolf ===\nYour role: VILLAGER\n"
    a = WerewolfInference().update(make_state(me=0, observation=obs), Ctx(0))
    total = sum(p["role_estimates"]["werewolf"] for p in a["players"].values())
    assert abs(total - 3) < 1e-2  # 3 wolves spread over the 13 other players


def test_no_elimination_streak():
    obs = "Your role: VILLAGER"
    votes = [(1, {0: 1}, None), (2, {0: 2}, None)]
    a = WerewolfInference().update(make_state(me=0, observation=obs, votes=votes, day=3), Ctx(0))
    assert a["facts"]["days_in_a_row_without_elimination"] == 2


def test_messages_claims_accusations_and_false_seer():
    obs = "=== Werewolf ===\nYour role: SEER\nYour investigations: Player5 is villager\n"
    msgs = [
        (7, [], "I am the seer. Player5 is a wolf, vote Player5 out."),
        (9, [], "I trust Player7."),
        (2, [3], "Private: I suspect Player10."),
    ]
    inf = WerewolfInference()
    a = inf.update(make_state(me=3, observation=obs, messages=msgs), Ctx(3))
    p7 = a["players"]["Player7"]
    assert "seer" in p7["claims"]
    assert "Player5" in p7["accuses"]
    assert "false_seer_claim" in p7["evidence"]  # we are the real seer
    assert "Player7" in a["players"]["Player9"]["defends"]
    assert a["facts"]["claimed_seer_results"]["Player7"] == {"Player5": "werewolf"}
    # private messages are kept out of the public view
    assert "Player10" in a["players"]["Player2"]["accuses"]
    assert inf.public_accusations.get(2, set()) == set()


def test_messages_are_not_double_counted_across_states():
    obs = "Your role: VILLAGER"
    msgs = [(4, [], "Player6 is suspicious.")]
    inf = WerewolfInference()
    inf.observe(make_state(me=0, observation=obs, messages=msgs))
    inf.observe(make_state(me=0, observation=obs, messages=msgs))
    assert len(inf.messages) == 1


def test_seen_dead_wolves_raise_assumed_count_if_game_still_running():
    obs = "Your role: VILLAGER"
    alive = [i for i in range(N) if i not in (1, 2, 3)]
    dead = [(1, "wolf", 1, "vote"), (2, "wolf", 2, "vote"), (3, "wolf", 3, "vote")]
    a = WerewolfInference().update(make_state(me=0, observation=obs, alive=alive, dead=dead, day=4), Ctx(0))
    assert a["facts"]["wolves_total"] == 4  # three dead and no winner yet: at least one more wolf
    assert a["facts"]["wolves_alive"] == 1


def test_named_as_suspect_today_ranks_by_accusers():
    obs = "Your role: VILLAGER"
    msgs = [
        (1, [], "Player6 is suspicious."),
        (2, [], "I suspect Player6 too."),
        (3, [], "Player8 is lying."),
        (4, [8], "Private: Player8 is a wolf."),  # private: not counted as public pressure
    ]
    a = WerewolfInference().update(make_state(me=0, observation=obs, messages=msgs), Ctx(0))
    named = a["facts"]["named_as_suspect_today"]
    assert list(named) == ["Player6", "Player8"]
    assert named["Player6"] == ["Player1", "Player2"]
    assert named["Player8"] == ["Player3"]


def test_seer_night_one_ties_are_not_always_lowest_seat():
    import random
    obs = "Your role: SEER\nYou have not investigated anyone yet.\n"
    legal = [(i, f"Investigate Player{i}") for i in range(N) if i != 3]
    firsts = set()
    for seed in range(20):
        inf = WerewolfInference(rng=random.Random(seed))
        a = inf.update(make_state(me=3, observation=obs, day=1, phase="night_seer", legal=legal), Ctx(3))
        firsts.add(a["seer_analysis"]["investigation_priorities"][0]["player"])
    assert len(firsts) > 3


def test_targeted_accusation_names_only_the_target():
    msgs = [(11, [], "I'm voting for Player3 because Player8 has accused them today.")]
    inf = WerewolfInference()
    inf.observe(make_state(me=0, observation="Your role: VILLAGER", messages=msgs, day=1))
    assert inf.public_accusations[11] == {3}


def test_starting_a_push_on_an_innocent_is_not_held_against_anyone():
    # In two test games this signal voted out villager after villager: most players had joined the push.
    day2 = [
        (6, [], "I'm voting for Player1 because they voted for Player5 yesterday."),
        (9, [], "I'm voting for Player1, their vote on day 1 was odd."),
    ]
    inf = WerewolfInference()
    inf.observe(make_state(me=4, observation="Your role: VILLAGER", messages=day2, day=2))
    alive = [i for i in range(N) if i != 1]
    votes = [(2, {s: 1 for s in alive}, 1)]
    a = inf.update(make_state(me=4, observation="Your role: VILLAGER", alive=alive,
                              dead=[(1, "villager", 2, "vote")], votes=votes, day=3), Ctx(4))
    assert "first_to_push_each_eliminated_player" not in a["facts"]
    assert not any("started_push" in e for e in a["players"]["Player6"]["evidence"])


def test_silence_only_accusations_are_not_counted_as_accusations():
    msgs = [(6, [], "I'm voting for Player4 for being quiet."),
            (7, [], "Player4 hasn't contributed anything yet, suspicious."),
            (8, [], "I suspect Player3 because they voted for Player5 on day 1.")]
    inf = WerewolfInference()
    a = inf.update(make_state(me=0, observation="Your role: VILLAGER", messages=msgs, day=2), Ctx(0))
    assert "Player4" not in a["facts"]["named_as_suspect_today"]
    assert a["facts"]["named_as_suspect_today"]["Player3"] == ["Player8"]
    assert a["facts"]["accused_only_for_being_quiet_today"]["Player4"] == ["Player6", "Player7"]
    assert list(inf.pressure_today())[0] == "Player4"  # still what gets players voted out


def test_silence_accusation_against_me_still_asks_for_a_defence():
    msgs = [(6, [], "I'm voting for Player0, they've been quiet.")]
    inf = WerewolfInference()
    a = inf.update(make_state(me=0, observation="Your role: VILLAGER", messages=msgs, day=2), Ctx(0))
    assert [x["from"] for x in a["facts"]["accusations_against_you_today"]] == ["Player6"]


def test_players_a_night_victim_accused_gain_suspicion():
    msgs = [(3, [], "I suspect Player8 because they voted for Player5 yesterday.")]
    inf = WerewolfInference()
    inf.observe(make_state(me=0, observation="Your role: VILLAGER", messages=msgs, day=2))
    alive = [i for i in range(N) if i != 3]
    a = inf.update(make_state(me=0, observation="Your role: VILLAGER", alive=alive,
                              dead=[(3, "villager", 3, "night_kill")], day=3), Ctx(0))
    assert a["facts"]["suspected_by_night_victims"] == {"Player3": ["Player8"]}
    assert any("accused_by_night_victim_Player3" in e for e in a["players"]["Player8"]["evidence"])


def test_credible_seer_is_detected_and_named_wolf_reported():
    # Player11 claims seer; its villager results for Player1 and Player6 match their revealed roles.
    from types import SimpleNamespace
    inf = WerewolfInference()
    alive = [i for i in range(N) if i not in (1, 6)]
    inf.observe(make_state(me=0, observation="Your role: VILLAGER", alive=alive, day=4,
                           dead=[(1, "villager", 2, "vote"), (6, "villager", 3, "vote")]))
    inf._ingest_message(SimpleNamespace(index=50, type="chat", sender=11, recipients=[],
        content="I am the seer: Player1 is a villager, Player6 is a villager, Player2 is a wolf."))
    f = inf.facts()
    assert f["credible_seer_claim"] == "Player11"
    assert f["credible_seer_wolf_call"] == "Player2"
    # a second claimant makes neither credible
    inf._ingest_message(SimpleNamespace(index=51, type="chat", sender=2, recipients=[], content="I am the seer."))
    assert inf.facts()["credible_seer_claim"] is None


def test_seer_claim_contradicted_by_a_revealed_role_is_not_credible():
    from types import SimpleNamespace
    inf = WerewolfInference()
    alive = [i for i in range(N) if i != 1]
    inf.observe(make_state(me=0, observation="Your role: VILLAGER", alive=alive, day=3,
                           dead=[(1, "villager", 2, "vote")]))
    inf._ingest_message(SimpleNamespace(index=60, type="chat", sender=5, recipients=[],
        content="I am the seer: Player1 is a wolf."))
    assert inf.facts()["credible_seer_claim"] is None


def test_talking_about_the_seer_is_not_claiming_seer():
    # Real messages from a test game that the old detector turned into seer claims.
    msgs = [
        (7, [], "I'm voting for Player12 today. They were first to push against Player10, who was revealed as the seer."),
        (13, [], "I'm voting for Player6 today. Their claim as seer raises suspicion."),
        (2, [], "I'm concerned about Player6's claim as seer."),
        (4, [], "I'm not the seer, but I checked the votes from yesterday."),
    ]
    inf = WerewolfInference()
    inf.observe(make_state(me=0, observation="Your role: VILLAGER", messages=msgs))
    assert dict(inf.public_claims) == {}


def test_first_person_seer_claims_are_detected():
    msgs = [
        (3, [], "I am the seer. Player5 is a wolf."),
        (8, [], "I checked Player2 last night: villager."),
        (9, [], "As the seer, I can confirm Player1 is good."),
        (11, [], "My investigation says Player4 is a villager."),
    ]
    inf = WerewolfInference()
    inf.observe(make_state(me=0, observation="Your role: VILLAGER", messages=msgs))
    assert {s for s, r in inf.public_claims.items() if "seer" in r} == {3, 8, 9, 11}


def _game3_like_state(messages, day=3):
    # Player2 (wolf) was voted out on day 2 after the seer named it; seats 10 and 13 voted elsewhere.
    alive = [i for i in range(N) if i not in (2, 4, 7)]
    dead = [(4, "villager", 1, "vote"), (2, "wolf", 2, "vote"), (7, "seer", 3, "night_kill")]
    votes = [(1, {s: 4 for s in range(N) if s != 4} | {4: 10}, 4),
             (2, {s: 2 for s in range(N) if s not in (2, 4, 10, 13)} | {2: 12, 10: 12, 13: 3}, 2)]
    return make_state(me=0, observation="Your role: VILLAGER", alive=alive, dead=dead, votes=votes,
                      day=day, messages=messages)


def test_voting_elsewhere_when_a_wolf_goes_out_is_strong_evidence():
    a = WerewolfInference().update(_game3_like_state([]), Ctx(0))
    for wolf_like in ("Player10", "Player13"):
        assert any(e.startswith("voted_against_wolf_elimination_Player2") for e in a["players"][wolf_like]["evidence"])
    assert not any(e.startswith("voted_against_wolf") for e in a["players"]["Player9"]["evidence"])
    top = [t["player"] for t in a["facts"]["top_suspects"][:2]]
    assert set(top) == {"Player10", "Player13"}


def test_accusing_a_wolf_only_on_its_last_day_earns_no_credit():
    from types import SimpleNamespace
    inf = WerewolfInference()
    inf.observe(make_state(me=0, observation="Your role: VILLAGER", day=1))
    inf.day = 1  # Player11 accuses Player2 a day early: real credit
    inf._ingest_message(SimpleNamespace(index=1, type="chat", sender=11, recipients=[], content="I suspect Player2."))
    inf.day = 2  # Player13 only joins on Player2's last day: no credit
    inf._ingest_message(SimpleNamespace(index=2, type="chat", sender=13, recipients=[], content="I'm voting for Player2."))
    a = inf.update(_game3_like_state([]), Ctx(0))
    assert "accused_wolf_Player2" in a["players"]["Player11"]["evidence"]
    assert "accused_wolf_Player2_only_on_its_last_day" in a["players"]["Player13"]["evidence"]


def test_endgame_flag():
    alive = [0, 9, 13, 5, 11]
    dead = [(s, "villager", 1, "vote") for s in range(N) if s not in alive and s not in (2, 10)]
    dead += [(2, "wolf", 2, "vote"), (10, "wolf", 3, "vote")]
    a = WerewolfInference().update(make_state(me=0, observation="Your role: VILLAGER", alive=alive, dead=dead, day=6), Ctx(0))
    assert a["facts"]["wolves_alive"] == 1 and a["facts"]["endgame"] is True


def test_wolves_prefer_killing_a_trusted_player_over_the_towns_suspect():
    # Day 1: several villagers accuse Player6. At night 2 the wolves (2, 4, 9) pick a kill.
    from types import SimpleNamespace
    obs = "=== Werewolf ===\nYour role: WOLF\nYour fellow wolves: Player4, Player9\n"
    inf = WerewolfInference()
    inf.observe(make_state(me=2, observation=obs, day=1))
    inf.day = 1
    for i, sender in enumerate((1, 3, 5)):
        inf._ingest_message(SimpleNamespace(index=i, type="chat", sender=sender, recipients=[],
                                            content="I'm voting for Player6."))
    kills = [(i, f"Kill Player{i}") for i in range(N) if i not in (2, 4, 9)]
    a = inf.update(make_state(me=2, observation=obs, day=2, phase="night_wolf", legal=kills), Ctx(2))
    ranking = a["werewolf_team_analysis"]["nighttime_target_rankings"]
    order = [r["player"] for r in ranking]
    p6 = next(r for r in ranking if r["player"] == "Player6")
    assert "may vote them out for you" in p6.get("note", "")
    assert order.index("Player6") > order.index("Player7")  # an untouched, trusted player ranks higher


@pytest.mark.parametrize("text,slip", [
    # real lines from a test game
    ("I vote Player5 because many suspect them and eliminating a non-wolf improves our position.", True),
    ("I'm voting for Player0—they've been silent and contributed nothing, making them a likely villager.", True),
    ("I vote for Player5 because they have not contributed much and seem a low-risk target.", True),
    ("I vote for Player4; they've been quiet and haven't provided solid evidence, so likely a villager.", True),
    # not slips
    ("Player4 is likely a villager, so don't vote them.", False),
    ("I vote for Player5 because they have been silent and many suspect them.", False),
    ("Player5 was a villager, so whoever pushed them deserves a look.", False),
])
def test_wolf_slip_detection(text, slip):
    from agent.werewolf_inference import is_wolf_slip
    assert is_wolf_slip(text) is slip


def test_slips_become_evidence_and_a_fact():
    from types import SimpleNamespace
    inf = WerewolfInference()
    inf.observe(make_state(me=0, observation="Your role: VILLAGER", day=1))
    inf.day = 1
    inf._ingest_message(SimpleNamespace(index=1, type="chat", sender=10, recipients=[],
        content="I vote for Player5 because eliminating a non-wolf improves our position."))
    a = inf.update(make_state(me=0, observation="Your role: VILLAGER", day=1), Ctx(0))
    assert a["facts"]["wolf_slips"][0]["player"] == "Player10"
    assert a["facts"]["top_suspects"][0]["player"] == "Player10"
