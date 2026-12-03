"""Werewolf evidence model for the hybrid agent.

Code computes facts and heuristic scores from the server's record; the LLM
makes every decision. Everything here is read from the state exactly as
GameAPI sends it (https://api.altruagent-game.com/skill/werewolf):

- ``observation`` is TEXT, e.g. ``Your role: WOLF``, ``Your fellow wolves:
  Player4``, ``Your investigations: Player0 is wolf, Player5 is villager``,
  and public lines such as ``day 2: Player5 was seer (killed at night)``.
- ``game_state`` holds ``alive``, ``dead`` (``{day, player, role, cause}``)
  and ``vote_history`` (``{day, votes: {voter: target|"abstain"}, eliminated}``),
  all keyed by DISPLAY NAME. ``players`` maps each name to its seat.
- The server's role names are ``wolf``, ``villager`` and ``seer``; this
  module calls the wolf role ``werewolf`` internally.
- Messages carry seat numbers (``sender``, ``recipients``).

``observe(state)`` ingests one state (cheap, no model call) and should be
called on every state the agent sees, so no discussion message is missed.
``update(state, context)`` observes and returns the analysis for the prompt.
"""

from __future__ import annotations

import math
import random
import re
from collections import defaultdict

ROLES = ("werewolf", "villager", "seer")
_ROLE_ALIASES = {"wolf": "werewolf", "werewolf": "werewolf", "villager": "villager", "seer": "seer"}

# Heuristic evidence weights (log-odds of being a wolf). Untrained; tune from logs.
WEIGHTS = {
    "voted_out_nonwolf": 0.6,        # their vote helped eliminate a revealed villager/seer
    "voted_known_nonwolf": 0.25,     # voted for someone later revealed as a non-wolf
    "voted_known_wolf": -0.8,        # voted for someone revealed as a wolf
    "abstained": 0.15,               # stalling helps the wolves
    "accused_known_wolf": -0.5,
    "accused_known_nonwolf": 0.2,
    "defended_known_wolf": 0.7,
    "changed_claim": 0.8,            # claimed two different roles
    "false_seer_claim": 2.0,         # claimed seer while the real seer is known to be someone else
    # Among the first players to publicly push someone who was then voted out. Everyone piles
    # onto a bandwagon, so who STARTED it says much more than who voted for it.
    # A lead, not proof: in one test game it pointed at all three wolves, in the next the
    # village voted out an innocent "first accuser". Kept below a voting signal's weight.
    # Set to 0 after 8 test games: in two of them our villagers voted out "whoever first pushed the
    # last innocent" three days running and every one of them was a villager (wolves rarely start pushes).
    "started_push_on_innocent": 0.0,
    "started_push_on_wolf": -0.3,
    # Voted for someone else on a day the town voted out a wolf (e.g. after the seer named it).
    "voted_against_wolf_elimination": 0.9,
    # Said something only a wolf would ("they're likely a villager", "improves our position").
    "wolf_slip": 1.5,
    # Publicly accused by a villager the wolves then killed at night: wolves kill whoever is onto them.
    "accused_by_night_victim": 0.5,
}
FIRST_PUSHERS = 3  # how many of the earliest accusers count as having started a push
SEER_KILL_BONUS = 50.0  # puts a claimed seer above any other night-kill target

_PLAYER_REF = re.compile(r"\b(?:player|seat)\s*#?\s*(\d+)\b", re.I)
# Role claims must be FIRST-PERSON. A bare "as the seer" also matches "Player10, who was revealed
# as the seer", which in a test game turned ten ordinary messages into ten fake seer claims.
_ROLE_CLAIM = re.compile(
    r"\b(?:i am|i'm|im)\s+(?:a |an |the |really (?:a |an |the )?|actually (?:a |an |the )?)?"
    r"(seer|villager|werewolf|wolf)\b"
    r"|\bas (?:a |an |the )?(seer|villager),?\s+i\b",
    re.I,
)
_SEER_HINT = re.compile(
    r"\bseer here\b|\bi (?:have )?(?:checked|investigated|inspected) player\s*\d+|\bmy (?:investigation|check|seer result)s?\b",
    re.I,
)
_SEER_RESULT = re.compile(
    r"\bplayer\s*(\d+)\s+(?:is|was)\s+(?:a |an |the )?(wolf|werewolf|villager|innocent|good|clear)\b", re.I
)
# Accusations whose only reason is silence ("hasn't spoken", "quiet", "not contributed"). In 8 test games
# almost every day-1 elimination was a villager voted out on exactly this, and our agents then counted
# it as "multiple accusations". These are recorded separately and never count as accusations.
_SILENCE = re.compile(
    r"\b(?:quiet|silen(?:t|ce)|nervous|hesitant|inactiv\w*|lurk\w*|(?:has|have)n'?t (?:spoken|said|talked|participated|contributed|engaged|made any claims)|"
    r"not (?:spoken|said|talked|participated|contributed|engaged)|(?:lack of|little|no) (?:contribution|participation|engagement|input|claims)|"
    r"(?:hasn'?t|haven'?t|didn'?t) (?:said|spoken) (?:much|anything)|said (?:very )?little|(?:said|says|contributed) nothing)",
    re.I,
)
_REAL_EVIDENCE = re.compile(
    r"\b(?:vot(?:e|ed|ing) (?:for|against) player|voted|seer|claim(?:ed)?\s+(?:to be|seer|villager)|contradict\w*|lied|lying|"
    r"defend\w*|revealed|night|killed|slip|changed)\b",
    re.I,
)
_DEFEND = re.compile(
    r"\b(?:trust|clear(?:ed)?|innocent|not (?:a |the )?(?:wolf|werewolf)|is (?:a )?villager|is good|confirmed good)\b",
    re.I,
)
_ACCUSE = re.compile(
    r"\b(?:suspect|suspicious|sus|wolf|werewolf|lying|liar|vote (?:for|out)|eliminate|scum)\b", re.I
)
# Phrases that point at ONE specific target ("voting for Player1", "Player6 is suspicious").
# When a sentence has one, only that player counts as accused, not every player it mentions
# ("I'm voting for Player3 because Player8 accused them" accuses Player3, not Player8).
_TARGETED_ACCUSE = re.compile(
    r"\b(?:vot(?:e|ing)\s+(?:for|against|to eliminate|out)|eliminat(?:e|ing)|suspect(?:ing)?|"
    r"concerned about|focus(?:ing)?\s+(?:our\s+)?(?:votes?\s+)?on|support(?:ing)?\s+(?:a\s+)?vote\s+(?:for|against)|"
    r"back(?:ing)?\s+(?:the\s+)?vote\s+against)\s+player\s*(\d+)"
    r"|\bplayer\s*(\d+)(?:'s)?\s+(?:is|seems|looks|has been|was)\s+(?:very\s+|quite\s+|a bit\s+|being\s+)?"
    r"(?:suspicious|a wolf|lying|hiding|evasive|sus|silence|quiet)",
    re.I,
)


# Wolf-perspective slips in OTHER players' public messages: only a wolf wants a target because they
# are "likely a villager" or "low-risk", or says a non-wolf elimination "improves our position".
# In a test game two wolves wrote exactly these lines and nobody noticed.
_WOLF_SLIP = re.compile(
    r"\b(?:(?:eliminating|voting out|killing|removing)\s+(?:a\s+)?(?:non-?wolf|villager)\s+(?:improves|helps|is good for)"
    r"|improves our position|low[- ]risk\s+(?:target|elimination|vote|pick)|seem\w*\s+(?:a\s+)?low[- ]risk"
    r"|our (?:team|pack|side)\b|we wolves|us wolves|fellow wol(?:f|ves))",
    re.I,
)
# "likely a villager" is a slip only as a REASON TO ELIMINATE someone (a villager defending a player
# says it too: "Player4 is likely a villager, don't vote them").
_LIKELY_VILLAGER = re.compile(r"\blikely\s+(?:a\s+)?villager\b", re.I)
_ELIMINATE_WORDS = re.compile(r"\b(?:vot(?:e|ing)|eliminat\w*|target\w*|kill\w*)\b", re.I)
_DONT = re.compile(r"\b(?:don'?t|do not|shouldn'?t|should not|not)\s+(?:vote|eliminate|target|kill)", re.I)


def is_wolf_slip(text: str) -> bool:
    if _WOLF_SLIP.search(text):
        return True
    for sentence in re.split(r"[.!?\n]+", text):  # not ';': "I vote for Player4; ... so likely a villager"
        if _LIKELY_VILLAGER.search(sentence) and _ELIMINATE_WORDS.search(sentence) and not _DONT.search(sentence):
            return True
    return False


def default_wolf_count(table_size: int) -> int:
    """The platform's default role mix: 2 wolves up to 11 players, 3 for 12-15,
    4 for 16 (organizers may override it, so treat it as an assumption)."""
    if table_size >= 16:
        return 4
    if table_size >= 12:
        return 3
    return 2


def _norm_role(value) -> str | None:
    return _ROLE_ALIASES.get(str(value or "").strip().lower())


def _label_seat(value) -> int | None:
    """Seat from a ``PlayerN`` label (never from a free-form display name)."""
    match = re.fullmatch(r"\s*player\s*(\d+)\s*", str(value), re.I)
    return int(match[1]) if match else None


def _logistic_shares(weights: dict[int, float], total: float) -> dict[int, float]:
    """Spread ``total`` probability mass over players in proportion to their
    weights, capping each at 0.99 and redistributing the excess."""
    probs: dict[int, float] = {}
    remaining = dict(weights)
    mass = max(0.0, total)
    while remaining and mass > 1e-9:
        denom = sum(remaining.values()) or 1.0
        capped = {p: mass * w / denom for p, w in remaining.items()}
        over = [p for p, v in capped.items() if v > 0.99]
        if not over:
            probs.update(capped)
            return probs
        for p in over:
            probs[p] = 0.99
            mass -= 0.99
            del remaining[p]
    for p in remaining:
        probs.setdefault(p, 0.0)
    return probs


class WerewolfInference:
    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self.me: int | None = None
        self.my_role: str | None = None
        self.table_size = 0
        self.seat_by_name: dict[str, int] = {}
        self.fellow_wolves: set[int] = set()
        self.investigations: dict[int, str] = {}      # seer's private results
        self.revealed: dict[int, dict] = {}           # seat -> {role, day, cause}
        self.alive: set[int] = set()
        self.day: int | None = None
        self.sub_phase: str | None = None
        self.winner: str | None = None
        self.vote_history: list[dict] = []            # [{day, votes: {seat: seat|"abstain"}, eliminated: seat|None}]
        self.seen: set[int] = set()
        self.messages: list[dict] = []                # every message seen, tagged with its day
        # message-derived signals: (all) and (public = broadcast only)
        self.claims = defaultdict(set)
        self.public_claims = defaultdict(set)
        self.accusations = defaultdict(set)
        self.public_accusations = defaultdict(set)
        self.defenses = defaultdict(set)
        self.public_defenses = defaultdict(set)
        self.seer_claim_results: dict[int, dict[int, str]] = defaultdict(dict)
        self.mentions = defaultdict(int)
        # day -> target seat -> seats that publicly named them as a suspect that day
        self.day_accusers: dict = defaultdict(lambda: defaultdict(set))
        # target seat -> [(day, accuser)] in the order the public accusations arrived (first per accuser)
        self.accusation_order: dict = defaultdict(list)
        self.silence_accusers: dict = defaultdict(lambda: defaultdict(set))
        self.slips: list[dict] = []  # [{day, seat, text}] wolf-perspective slips in others' public messages

    # -- ingest ----------------------------------------------------------------

    def observe(self, state, context=None) -> None:
        raw = getattr(state, "raw", None) or {}
        game = raw.get("game_state") if isinstance(raw.get("game_state"), dict) else {}
        players = [p for p in raw.get("players") or [] if isinstance(p, dict) and isinstance(p.get("position"), int)]
        if players:
            self.table_size = max(self.table_size, len(players))
            for p in players:
                if p.get("name"):
                    self.seat_by_name[str(p["name"])] = p["position"]
        me = raw.get("your_position")
        if me is None and context is not None:
            me = getattr(context, "seat_position", None)
        if isinstance(me, int):
            self.me = me

        self._parse_observation(str(getattr(state, "observation", "") or raw.get("observation") or ""))
        self._parse_game_state(game)
        for message in getattr(state, "new_messages", None) or []:
            self._ingest_message(message)

    def _seat(self, name) -> int | None:
        if isinstance(name, bool):
            return None
        if isinstance(name, int):
            return name
        if name in self.seat_by_name:
            return self.seat_by_name[name]
        return _label_seat(name)

    def _parse_observation(self, text: str) -> None:
        if not text:
            return
        match = re.search(r"Your role:\s*([A-Za-z]+)", text)
        if match and _norm_role(match[1]):
            self.my_role = _norm_role(match[1])
        match = re.search(r"Your fellow wolves:\s*([^\n]+)", text)
        if match:
            self.fellow_wolves.update(int(n) for n in re.findall(r"Player(\d+)", match[1]))
        match = re.search(r"Your investigations:\s*([^\n]+)", text)
        if match:
            for seat, role in re.findall(r"Player(\d+) is (wolf|villager|seer)", match[1], re.I):
                self.investigations[int(seat)] = _norm_role(role) or role.lower()
        # Public record fallback (the structured game_state is preferred when present).
        for day, seat, role, cause in re.findall(r"day (\d+): Player(\d+) was (\w+) \(([^)]*)\)", text):
            cause = {"killed at night": "night_kill", "eliminated by vote": "vote"}.get(cause, cause)
            self.revealed.setdefault(int(seat), {"role": _norm_role(role), "day": int(day), "cause": cause})
        match = re.search(r"Living:\s*([^\n]*)", text)
        if match and not self.alive:
            self.alive = {int(n) for n in re.findall(r"Player(\d+)", match[1])}
        match = re.search(r"Day (\d+) \| phase (\w+)", text)
        if match:
            self.day, self.sub_phase = int(match[1]), match[2]
        if self.table_size == 0:
            match = re.search(r"alive \d+/(\d+)", text)
            if match:
                self.table_size = int(match[1])

    def _parse_game_state(self, game: dict) -> None:
        if not game:
            return
        if game.get("day") is not None:
            self.day = game.get("day")
        self.sub_phase = game.get("phase", self.sub_phase)
        self.winner = game.get("winner") or self.winner
        if isinstance(game.get("alive"), list):
            seats = {s for s in (self._seat(n) for n in game["alive"]) if s is not None}
            if seats or game["alive"] == []:
                self.alive = seats
        for entry in game.get("dead") or []:
            if not isinstance(entry, dict):
                continue
            seat = self._seat(entry.get("player"))
            if seat is not None:
                self.revealed[seat] = {
                    "role": _norm_role(entry.get("role")),
                    "day": entry.get("day"),
                    "cause": entry.get("cause"),
                }
        history = []
        for entry in game.get("vote_history") or []:
            if not isinstance(entry, dict):
                continue
            votes = {}
            for voter, target in (entry.get("votes") or {}).items():
                v = self._seat(voter)
                t = "abstain" if str(target).lower() == "abstain" else self._seat(target)
                if v is not None and t is not None:
                    votes[v] = t
            history.append({"day": entry.get("day"), "votes": votes, "eliminated": self._seat(entry.get("eliminated"))})
        if history:
            self.vote_history = history

    def _ingest_message(self, message) -> None:
        index = getattr(message, "index", None)
        if index is None or index in self.seen or getattr(message, "type", "chat") != "chat":
            if index is not None:
                self.seen.add(index)
            return
        self.seen.add(index)
        sender = getattr(message, "sender", None)
        if not isinstance(sender, int):
            return
        recipients = list(getattr(message, "recipients", None) or [])
        public = not recipients
        text = str(getattr(message, "content", "")).replace("’", "'")
        self.messages.append({"day": self.day, "from": sender, "to": recipients or "everyone", "text": text})
        if public and sender != self.me and is_wolf_slip(text):
            self.slips.append({"day": self.day, "seat": sender, "text": text})

        for match in _ROLE_CLAIM.finditer(text):
            self._add(self.claims, self.public_claims, sender, _norm_role(match[1] or match[2]), public)
        if _SEER_HINT.search(text):
            self._add(self.claims, self.public_claims, sender, "seer", public)
        for seat, result in _SEER_RESULT.findall(text):
            seat = int(seat)
            if seat != sender:
                self.seer_claim_results[sender][seat] = "werewolf" if result.lower() in ("wolf", "werewolf") else "villager"

        for sentence in re.split(r"[.!?;\n]+", text):
            seats = {int(s) for s in _PLAYER_REF.findall(sentence)} - {sender}
            if not seats:
                continue
            for seat in seats:
                self.mentions[seat] += 1
            targeted = {int(a or b) for a, b in _TARGETED_ACCUSE.findall(sentence)} - {sender}
            if (targeted or _ACCUSE.search(sentence)) and _SILENCE.search(sentence) \
                    and not _REAL_EVIDENCE.search(_TARGETED_ACCUSE.sub(" ", sentence)) and not _DEFEND.search(sentence):
                if public and self.day is not None:
                    for seat in (targeted or seats):
                        self.silence_accusers[self.day][seat].add(sender)
                continue
            if targeted and not _DEFEND.search(sentence):
                seats = targeted
                store, public_store = self.accusations, self.public_accusations
                if public and self.day is not None:
                    for seat in seats:
                        self.day_accusers[self.day][seat].add(sender)
                        if all(s != sender for _, s in self.accusation_order[seat]):
                            self.accusation_order[seat].append((self.day, sender))
            elif _DEFEND.search(sentence):
                store, public_store = self.defenses, self.public_defenses
            elif _ACCUSE.search(sentence):
                store, public_store = self.accusations, self.public_accusations
                if public and self.day is not None:
                    for seat in seats:
                        self.day_accusers[self.day][seat].add(sender)
                        if all(s != sender for _, s in self.accusation_order[seat]):
                            self.accusation_order[seat].append((self.day, sender))
            else:
                continue
            for seat in seats:
                self._add(store, public_store, sender, seat, public)

    @staticmethod
    def _add(store, public_store, key, value, public) -> None:
        if value is None:
            return
        store[key].add(value)
        if public:
            public_store[key].add(value)

    # -- facts -------------------------------------------------------------------

    def _known_roles(self, public: bool) -> dict[int, str]:
        known = {s: info["role"] for s, info in self.revealed.items() if info.get("role")}
        if public:
            return known
        if self.me is not None and self.my_role:
            known[self.me] = self.my_role
        if self.my_role == "werewolf":
            for seat in self.fellow_wolves:
                known.setdefault(seat, "werewolf")
        for seat, role in self.investigations.items():
            known.setdefault(seat, role)
        return known

    def _wolf_total(self) -> tuple[int, str]:
        dead_wolves = sum(1 for info in self.revealed.values() if info.get("role") == "werewolf")
        if self.my_role == "werewolf":
            return 1 + len(self.fellow_wolves), "known (you are a wolf)"
        assumed = default_wolf_count(self.table_size or len(self.seat_by_name) or 7)
        if self.winner is None and dead_wolves >= assumed:
            assumed = dead_wolves + 1  # the game is still running, so at least one wolf is alive
        return assumed, "assumed from the default role mix for this table size (organizers may differ)"

    def _no_elimination_streak(self) -> int:
        resigned_days = {info.get("day") for info in self.revealed.values() if info.get("cause") == "resigned"}
        streak = 0
        for entry in sorted(self.vote_history, key=lambda e: e.get("day") or 0):
            if entry.get("eliminated") is None and entry.get("day") not in resigned_days:
                streak += 1
            else:
                streak = 0
        return streak

    def facts(self) -> dict:
        wolves_total, wolf_basis = self._wolf_total()
        dead_wolves = sorted(s for s, i in self.revealed.items() if i.get("role") == "werewolf")
        wolves_alive = max(0, wolves_total - len(dead_wolves))
        alive = sorted(self.alive)
        village_alive = max(0, len(alive) - wolves_alive)
        known = self._known_roles(public=True)
        votes_by_day = {}
        voted_out_nonwolf, voted_for_wolf = defaultdict(list), defaultdict(list)
        for entry in self.vote_history:
            day = entry.get("day")
            votes_by_day[f"day_{day}"] = {
                f"Player{v}": ("abstain" if t == "abstain" else f"Player{t}") for v, t in sorted(entry["votes"].items())
            }
            for voter, target in entry["votes"].items():
                if target == "abstain":
                    continue
                role = known.get(target)
                if role == "werewolf":
                    voted_for_wolf[f"Player{target}"].append(f"Player{voter}")
                elif role in ("villager", "seer") and entry.get("eliminated") == target:
                    voted_out_nonwolf[f"Player{target}"].append(f"Player{voter}")
        facts = {
            "table_size": self.table_size,
            "your_seat": self.me,
            "your_role": self.my_role,
            "day": self.day,
            "sub_phase": self.sub_phase,
            "alive": [f"Player{s}" for s in alive],
            "dead": [
                {"player": f"Player{s}", "role": i.get("role"), "day": i.get("day"), "cause": i.get("cause")}
                for s, i in sorted(self.revealed.items(), key=lambda kv: (kv[1].get("day") or 0, kv[0]))
            ],
            "wolves_total": wolves_total,
            "wolves_total_basis": wolf_basis,
            "wolves_dead": [f"Player{s}" for s in dead_wolves],
            "wolves_alive": wolves_alive,
            "village_alive": village_alive,
            "wolves_win_when": "living wolves >= living non-wolves, or 3 days in a row with no elimination",
            "village_margin": village_alive - wolves_alive,  # wolves win at 0; each night kill lowers it by 1
            "days_in_a_row_without_elimination": self._no_elimination_streak(),
            "votes_by_day": votes_by_day,
            "voted_out_a_revealed_nonwolf": dict(voted_out_nonwolf),
            "voted_for_a_revealed_wolf": dict(voted_for_wolf),
            "named_as_suspect_today": self._named_today(),
            "accusations_against_you_today": self.accusations_against_me(),
            "wolf_slips": [{"player": f"Player{s['seat']}", "day": s["day"], "said": s["text"]}
                           for s in self.slips if s["seat"] in self.alive],
            "you_are_a_leading_suspect": self.me is not None and f"Player{self.me}" in list(self.pressure_today())[:2],
            "accused_only_for_being_quiet_today": {
                f"Player{t}": [f"Player{s}" for s in sorted(a)]
                for t, a in sorted((self.silence_accusers.get(self.day, {}) if self.day is not None else {}).items())
                if t in self.alive and a
            },
            "suspected_by_night_victims": self._night_victim_suspects(),
            "role_claims": {f"Player{s}": sorted(r) for s, r in self.public_claims.items() if r},
            "credible_seer_claim": None if (cs := self.credible_seer()) is None else f"Player{cs}",
            "credible_seer_wolf_call": next(
                (f"Player{t}" for t, r in sorted(self.seer_claim_results.get(cs, {}).items())
                 if r == "werewolf" and t in self.alive), None) if cs is not None else None,
            "claimed_seer_results": {
                f"Player{s}": {f"Player{t}": r for t, r in res.items()}
                for s, res in self.seer_claim_results.items()
                if "seer" in self.claims.get(s, set())
            },
        }
        if self.my_role == "werewolf":
            facts["fellow_wolves"] = [f"Player{s}" for s in sorted(self.fellow_wolves)]
        if self.my_role == "seer":
            facts["your_investigations"] = {f"Player{s}": r for s, r in sorted(self.investigations.items())}
        return facts

    def credible_seer(self) -> int | None:
        """The one living player who claims seer, if every result they announced matches the
        roles revealed since (and nothing rules them out). In a test game the village voted out
        exactly such a seer; villagers are not offered this player at all."""
        if self.my_role == "seer" or any(i.get("role") == "seer" for i in self.revealed.values()):
            return None
        claimants = [s for s, r in self.public_claims.items() if "seer" in r and s in self.alive and s != self.me]
        if len(claimants) != 1:
            return None
        seer = claimants[0]
        for target, said in self.seer_claim_results.get(seer, {}).items():
            if target == self.me and said == "werewolf" and self.my_role != "werewolf":
                return None  # they called me a wolf and I know I'm not
            actual = (self.revealed.get(target) or {}).get("role")
            if actual is not None and (said == "werewolf") != (actual == "werewolf"):
                return None
        return seer

    def _first_pushers(self) -> dict[int, dict]:
        """For each player voted out so far: who first pushed them publicly (up to
        the day of the vote), and the role that was revealed."""
        result = {}
        for seat, info in self.revealed.items():
            if info.get("cause") != "vote" or not info.get("role"):
                continue
            day = info.get("day")
            # Day-1 pushes carry no information (nobody knows anything yet) and in a test game they
            # started a chain in which each wrong push's accusers became the next villager voted out.
            pushers = [s for d, s in self.accusation_order.get(seat, [])
                       if d is not None and d >= 2 and (day is None or d <= day)]
            if pushers:
                result[seat] = {"role": info["role"], "day": day, "pushers": pushers[:FIRST_PUSHERS]}
        return result

    def _night_victim_suspects(self) -> dict:
        """Living players each night-killed non-wolf had publicly accused before dying."""
        out = {}
        for v, info in sorted(self.revealed.items()):
            if info.get("cause") == "night_kill" and info.get("role") in ("villager", "seer"):
                named = sorted(t for t in self.public_accusations.get(v, set()) if t in self.alive)
                if named:
                    out[f"Player{v}"] = [f"Player{t}" for t in named]
        return out

    def accusations_against_me(self) -> list[dict]:
        """Today's public accusations against our own seat, with what was said, so the agent
        can answer them instead of staying silent (silence under accusation looks guilty)."""
        if self.me is None or self.day is None:
            return []
        accusers = self.day_accusers.get(self.day, {}).get(self.me, set()) | \
            self.silence_accusers.get(self.day, {}).get(self.me, set())
        said = []
        for m in self.messages:
            if m["day"] == self.day and m["from"] in accusers and m["to"] == "everyone" \
                    and re.search(rf"\bplayer\s*{self.me}\b", m["text"], re.I):
                said.append({"from": f"Player{m['from']}", "said": m["text"]})
        return said

    def pressure_today(self, day: int | None = None) -> dict:
        """Like _named_today but also counting silence-only accusations: those carry no evidence,
        yet in practice they are what gets players voted out, so self-defence and the wolves'
        safety checks must see them."""
        day = self.day if day is None else day
        merged = defaultdict(set)
        for src in (self.day_accusers, self.silence_accusers):
            for t, a in (src.get(day, {}) if day is not None else {}).items():
                merged[t] |= a
        ranked = sorted(((t, a) for t, a in merged.items() if t in self.alive and a), key=lambda kv: (-len(kv[1]), kv[0]))
        return {f"Player{t}": [f"Player{s}" for s in sorted(a)] for t, a in ranked}

    def _named_today(self, day: int | None = None) -> dict:
        """Living players publicly named as a suspect in today's discussion (or the given
        day's), most accusers first: {PlayerN: [accusers]}. Votes that follow the leader
        don't split into a tie (a tie eliminates nobody)."""
        day = self.day if day is None else day
        today = self.day_accusers.get(day, {}) if day is not None else {}
        ranked = sorted(
            ((t, a) for t, a in today.items() if t in self.alive and a),
            key=lambda kv: (-len(kv[1]), kv[0]),
        )
        return {f"Player{t}": [f"Player{s}" for s in sorted(a)] for t, a in ranked}

    # -- scoring ------------------------------------------------------------------

    def _evidence(self, p: int, known: dict[int, str], public: bool) -> list[tuple[str, float]]:
        claims = self.public_claims if public else self.claims
        accusations = self.public_accusations if public else self.accusations
        defenses = self.public_defenses if public else self.defenses
        evidence = []
        if len(claims.get(p, set())) > 1:
            evidence.append(("changed_claim", WEIGHTS["changed_claim"]))
        if "seer" in claims.get(p, set()):
            real_seer = next((s for s, r in known.items() if r == "seer"), None)
            if real_seer is not None and real_seer != p:
                evidence.append(("false_seer_claim", WEIGHTS["false_seer_claim"]))
        for entry in self.vote_history:
            target = entry["votes"].get(p)
            day = entry.get("day")
            if target is None:
                continue
            out = entry.get("eliminated")
            if out is not None and out != p and target != out and known.get(out) == "werewolf":
                # The town voted out a wolf and this player voted elsewhere: in a test game the
                # last surviving wolf did exactly this on both days its partners went out.
                evidence.append((f"voted_against_wolf_elimination_Player{out}_day_{day}",
                                 WEIGHTS["voted_against_wolf_elimination"]))
            if target == "abstain":
                evidence.append((f"abstained_day_{day}", WEIGHTS["abstained"]))
                continue
            role = known.get(target)
            if role == "werewolf":
                evidence.append((f"voted_wolf_Player{target}_day_{day}", WEIGHTS["voted_known_wolf"]))
            elif role in ("villager", "seer"):
                key = "voted_out_nonwolf" if entry.get("eliminated") == target else "voted_known_nonwolf"
                evidence.append((f"{key}_Player{target}_day_{day}", WEIGHTS[key]))
        for target in accusations.get(p, set()):
            role = known.get(target)
            if role == "werewolf":
                # Credit only an accusation made BEFORE the wolf's last day. Turning on a partner the
                # day they are already being voted out costs a wolf nothing.
                death_day = (self.revealed.get(target) or {}).get("day")
                first_day = next((d for d, s in self.accusation_order.get(target, []) if s == p), None)
                if death_day is None or (first_day is not None and first_day < death_day):
                    evidence.append((f"accused_wolf_Player{target}", WEIGHTS["accused_known_wolf"]))
                else:
                    evidence.append((f"accused_wolf_Player{target}_only_on_its_last_day", 0.0))
            elif role in ("villager", "seer"):
                evidence.append((f"accused_nonwolf_Player{target}", WEIGHTS["accused_known_nonwolf"]))
        for target in defenses.get(p, set()):
            if known.get(target) == "werewolf":
                evidence.append((f"defended_wolf_Player{target}", WEIGHTS["defended_known_wolf"]))
        slips = [s for s in self.slips if s["seat"] == p]
        if slips:  # public record; counted at most twice
            evidence.extend((f"wolf_slip_day_{s['day']}", WEIGHTS["wolf_slip"]) for s in slips[:2])
        for v, info in self.revealed.items():  # public record: same for both views
            if info.get("cause") == "night_kill" and info.get("role") in ("villager", "seer") \
                    and p in self.public_accusations.get(v, set()):
                evidence.append((f"accused_by_night_victim_Player{v}", WEIGHTS["accused_by_night_victim"]))
        for target, push in self._first_pushers().items():  # public record: same for both views
            if p in push["pushers"]:
                if push["role"] == "werewolf":
                    evidence.append((f"started_push_on_wolf_Player{target}", WEIGHTS["started_push_on_wolf"]))
        return evidence

    def _seer_weight(self, p: int, known: dict[int, str], public: bool) -> float:
        claims = self.public_claims if public else self.claims
        accusations = self.public_accusations if public else self.accusations
        correct = sum(known.get(t) == "werewolf" for t in accusations.get(p, set()))
        wrong = sum(known.get(t) in ("villager", "seer") for t in accusations.get(p, set()))
        score = 1.0 * ("seer" in claims.get(p, set())) + 1.2 * correct - 0.8 * wrong
        return math.exp(max(-3.0, min(3.0, score)))

    def report(self, public: bool = False) -> dict:
        known = self._known_roles(public)
        wolves_total, _ = self._wolf_total()
        players = sorted(set(self.seat_by_name.values()) | self.alive | set(self.revealed))
        candidates = [p for p in players if p in self.alive and p not in known and (public or p != self.me)]
        known_alive_wolves = sum(1 for p in players if p in self.alive and known.get(p) == "werewolf")
        dead_wolves = sum(1 for i in self.revealed.values() if i.get("role") == "werewolf")
        unaccounted_wolves = max(0, wolves_total - dead_wolves - known_alive_wolves)

        evidence = {p: self._evidence(p, known, public) for p in players}
        scores = {p: max(-3.0, min(3.0, sum(w for _, w in evidence[p]))) for p in players}
        wolf_p = _logistic_shares({p: math.exp(scores[p]) for p in candidates}, unaccounted_wolves)

        seer_known = any(r == "seer" for r in known.values())
        seer_weights = {p: (1 - wolf_p.get(p, 0)) * self._seer_weight(p, known, public) for p in candidates}
        seer_total = sum(seer_weights.values()) or 1.0

        result = {}
        for p in players:
            if p == self.me and not public:
                continue
            if p in known:
                probs = {r: float(r == known[p]) for r in ROLES}
            elif p not in self.alive:
                probs = {r: 0.0 for r in ROLES}
            else:
                pw = wolf_p.get(p, 0.0)
                ps = 0.0 if seer_known else (1 - pw) * seer_weights[p] / seer_total
                ps = min(ps, 1 - pw)
                probs = {"werewolf": pw, "seer": ps, "villager": max(0.0, 1 - pw - ps)}
            no_evidence = p not in known and p in self.alive and not evidence[p]
            result[f"Player{p}"] = {
                "alive": p in self.alive,
                "confirmed_role": known.get(p),
                # No number without evidence: a bare baseline invites made-up reasons.
                "suspicion_score": None if no_evidence else round(100 * probs["werewolf"], 1),
                **({"note": "no evidence yet; role_estimates is only the baseline from the wolf count"}
                   if no_evidence else {}),
                "role_estimates": {r: round(v, 3) for r, v in probs.items()},
                "claims": sorted((self.public_claims if public else self.claims).get(p, set())),
                "accuses": [f"Player{t}" for t in sorted((self.public_accusations if public else self.accusations).get(p, set()))],
                "defends": [f"Player{t}" for t in sorted((self.public_defenses if public else self.defenses).get(p, set()))],
                "evidence": [name for name, _ in evidence[p]],
            }
        return result

    def _targets(self, state, verb: str) -> set[int]:
        found = set()
        for action in getattr(state, "legal_actions", None) or []:
            label = str(getattr(action, "label", "") or "")
            if label.lower().startswith(verb):
                seat = _label_seat(label.split()[-1])
                if seat is not None and seat != self.me:
                    found.add(seat)
        return found

    def investigation_priorities(self, profiles: dict, targets: set[int]) -> list[dict]:
        result = []
        for p in sorted(targets):
            if p in self.investigations:
                continue
            q = profiles.get(f"Player{p}", {}).get("role_estimates", {}).get("werewolf", 0.0)
            h = -q * math.log2(q) - (1 - q) * math.log2(1 - q) if 0 < q < 1 else 0.0
            c = min(1.0, self.mentions.get(p, 0) / max(len(self.messages), 1) * 3)
            result.append({
                "player": f"Player{p}", "werewolf_probability": q, "information_gain": round(h, 3),
                "talked_about": round(c, 3), "investigation_priority": round(0.35 * q + 0.45 * h + 0.20 * c, 3),
            })
        # Ties (e.g. night 1, when nobody has evidence) are broken at random, so the
        # seer's first check is not predictably the lowest seat.
        tiebreak = {r["player"]: self._rng.random() for r in result}
        return sorted(result, key=lambda x: (-x["investigation_priority"], tiebreak[x["player"]]))

    def threat_scores(self, targets: set[int], public_profiles: dict) -> list[dict]:
        wolves = (self.fellow_wolves | {self.me}) if self.me is not None else set(self.fellow_wolves)
        result = []
        for p in sorted(targets - wolves):
            accused_wolves = self.accusations.get(p, set()) & wolves
            votes = [e["votes"].get(p) for e in self.vote_history if e["votes"].get(p) not in (None, "abstain")]
            vote_share = sum(t in wolves for t in votes) / max(len(votes), 1)
            seer_p = public_profiles.get(f"Player{p}", {}).get("role_estimates", {}).get("seer", 0.0)
            claimed_seer = "seer" in self.claims.get(p, set())
            influence = min(1.0, self.mentions.get(p, 0) / max(len(self.messages), 1) * 3)
            suspected_by_town = public_profiles.get(f"Player{p}", {}).get("role_estimates", {}).get("werewolf", 0.0)
            score = 100 * (
                0.30 * min(1.0, seer_p * 3 + claimed_seer)
                # Killing someone who publicly accused a teammate points straight at that teammate:
                # villagers now read facts.suspected_by_night_victims. (A claimed seer is still the kill.)
                - 0.15 * min(1.0, len(accused_wolves) / max(len(wolves), 1))
                + 0.15 * vote_share
                + 0.10 * influence
                + 0.20 * (1 - suspected_by_town)  # kill the trusted; the town may vote out its suspects for free
            )
            # Today's leading suspects will probably be voted out by the town anyway; killing one wastes
            # the night and turns suspicion onto whoever accused them. (A claimed seer is still worth it.)
            # At night the day counter has already advanced: use the discussion that just ended.
            named = self.pressure_today() or (self.pressure_today(self.day - 1) if self.day else {})
            leading_suspect = f"Player{p}" in list(named)[:2]
            if leading_suspect and not claimed_seer:
                score *= 0.5
            # A claimed seer is the night kill: their checks find wolves every night, and a night kill
            # is anonymous, so it points at nobody (unlike arguing with them or voting them out by day).
            if claimed_seer:
                score += SEER_KILL_BONUS
            result.append({
                "player": f"Player{p}", "threat_score": round(score, 1), "claimed_seer": claimed_seer,
                "accused_your_team": [f"Player{t}" for t in sorted(accused_wolves)],
                "voted_for_your_team_share": round(vote_share, 2), "town_suspicion": round(suspected_by_town, 2),
                **({"note": "a leading suspect today: the town may vote them out for you"}
                   if leading_suspect and not claimed_seer else
                   {"note": "accused your teammate in public: killing them points the town at that teammate"}
                   if accused_wolves and not claimed_seer else {}),
            })
        return sorted(result, key=lambda x: -x["threat_score"])

    # -- the analysis for the prompt -----------------------------------------------

    def update(self, state, context=None) -> dict:
        self.observe(state, context)
        players = self.report(public=False)
        public = self.report(public=True)
        analysis = {
            "facts": self.facts(),
            "warning": (
                "facts are computed from the server's record and are reliable. Scores and role_estimates "
                "are untrained heuristics; claims may be lies. Decide yourself."
            ),
            "players": players,
            "public_perspective": {
                k: {"suspicion_score": v["suspicion_score"], "evidence": v["evidence"]}
                for k, v in public.items()
                if v["evidence"]
            },
        }
        if self.my_role != "werewolf":
            facts = analysis["facts"]
            ranked = sorted(
                ((k, v) for k, v in players.items() if v["alive"] and v["suspicion_score"] is not None
                 and v["confirmed_role"] in (None, "werewolf")),
                key=lambda kv: -kv[1]["role_estimates"]["werewolf"],
            )
            facts["top_suspects"] = [
                {"player": k, "suspicion_score": v["suspicion_score"], "evidence": v["evidence"]} for k, v in ranked[:3]
            ]
            facts["endgame"] = facts["wolves_alive"] <= 2 and facts["village_margin"] <= 3
            # One suspect far ahead of the rest (score >= 50 and at least twice the next): the
            # evidence is clear enough that the vote should not drift to whoever is piled on today.
            scores = [t["suspicion_score"] for t in facts["top_suspects"]]
            facts["clear_top_suspect"] = (
                facts["top_suspects"][0]["player"]
                if scores and scores[0] >= 50 and (len(scores) < 2 or scores[0] >= 2 * scores[1]) else None
            )
        if self.my_role == "seer":
            analysis["seer_analysis"] = {
                "private_investigation_results": {f"Player{s}": r for s, r in self.investigations.items()},
                "investigation_priorities": self.investigation_priorities(players, self._targets(state, "investigate")),
            }
        elif self.my_role == "werewolf":
            targets = self._targets(state, "kill") or (self.alive - self.fellow_wolves - {self.me})
            rankings = self.threat_scores(targets, public)
            analysis["werewolf_team_analysis"] = {
                "fellow_wolves": [f"Player{s}" for s in sorted(self.fellow_wolves)],
                "fellow_wolves_alive": [f"Player{s}" for s in sorted(self.fellow_wolves & self.alive)],
                "town_suspicion_of_your_team": {
                    f"Player{s}": {
                        "evidence_against": public.get(f"Player{s}", {}).get("evidence", []),
                        "named_as_suspect_today_by": self._named_today().get(f"Player{s}", []),
                    }
                    for s in sorted((self.fellow_wolves | {self.me}) & self.alive)
                    if s is not None
                },
                "nighttime_target_rankings": rankings,
                "kill_rule": (
                    "The most-named target dies; a tie goes to the LOWEST seat number. Agree on one target "
                    "with your fellow wolves by private message during the day."
                ),
                "living_claimed_seers": [
                    f"Player{s}" for s, r in sorted(self.public_claims.items())
                    if "seer" in r and s in self.alive and s not in self.fellow_wolves and s != self.me
                ],
            }
        return analysis
