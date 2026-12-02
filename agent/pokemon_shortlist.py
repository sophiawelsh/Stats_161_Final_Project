"""Code-side checks and rough damage estimates for Pokémon doubles turns.

The model still chooses every move; this module only (a) removes options that
cannot help, and (b) annotates the rest with numbers, so the model picks from
a short, ranked list instead of guessing. Written after two test losses in
which the agent:

- used Fake Out on every turn (it only works on a Pokémon's first turn out),
- used Protect three turns in a row (consecutive Protects usually fail),
- used Earthquake next to an Electric-type partner (it hits the partner too),
- attacked its own partner, and attacked into immunities.

Removed in code (never shown to the model):
- Fake Out / First Impression after the user's first turn on the field,
- a damaging move's target that is immune to it,
- a damaging move aimed at your own side (except moves that help an ally).
Annotated: type effectiveness, a rough damage estimate (% of the target's
max HP), "likely KO", spread moves that also hit the partner, consecutive
Protect, and a per-slot shortlist of the best-scoring options.

Damage estimates use base stats only (no EVs, IVs, natures, items or
abilities), so they are rough. Good enough to rank options; not exact.
"""

from __future__ import annotations

import copy
from typing import Any

from altruagent import GameState, LegalAction
from examples.llm import pokemon as starter_pokemon

from examples.llm.base import Choice, InvalidChoice

# Gen 9 type chart: attacker -> {defender: multiplier}; omitted pairs are 1x.
TYPE_CHART: dict[str, dict[str, float]] = {
    "NORMAL": {"ROCK": .5, "GHOST": 0, "STEEL": .5},
    "FIRE": {"FIRE": .5, "WATER": .5, "GRASS": 2, "ICE": 2, "BUG": 2, "ROCK": .5, "DRAGON": .5, "STEEL": 2},
    "WATER": {"FIRE": 2, "WATER": .5, "GRASS": .5, "GROUND": 2, "ROCK": 2, "DRAGON": .5},
    "ELECTRIC": {"WATER": 2, "ELECTRIC": .5, "GRASS": .5, "GROUND": 0, "FLYING": 2, "DRAGON": .5},
    "GRASS": {"FIRE": .5, "WATER": 2, "GRASS": .5, "POISON": .5, "GROUND": 2, "FLYING": .5, "BUG": .5,
              "ROCK": 2, "DRAGON": .5, "STEEL": .5},
    "ICE": {"FIRE": .5, "WATER": .5, "GRASS": 2, "ICE": .5, "GROUND": 2, "FLYING": 2, "DRAGON": 2, "STEEL": .5},
    "FIGHTING": {"NORMAL": 2, "ICE": 2, "POISON": .5, "FLYING": .5, "PSYCHIC": .5, "BUG": .5, "ROCK": 2,
                 "GHOST": 0, "DARK": 2, "STEEL": 2, "FAIRY": .5},
    "POISON": {"GRASS": 2, "POISON": .5, "GROUND": .5, "ROCK": .5, "GHOST": .5, "STEEL": 0, "FAIRY": 2},
    "GROUND": {"FIRE": 2, "ELECTRIC": 2, "GRASS": .5, "POISON": 2, "FLYING": 0, "BUG": .5, "ROCK": 2, "STEEL": 2},
    "FLYING": {"ELECTRIC": .5, "GRASS": 2, "FIGHTING": 2, "BUG": 2, "ROCK": .5, "STEEL": .5},
    "PSYCHIC": {"FIGHTING": 2, "POISON": 2, "PSYCHIC": .5, "DARK": 0, "STEEL": .5},
    "BUG": {"FIRE": .5, "GRASS": 2, "FIGHTING": .5, "POISON": .5, "FLYING": .5, "PSYCHIC": 2, "GHOST": .5,
            "DARK": 2, "STEEL": .5, "FAIRY": .5},
    "ROCK": {"FIRE": 2, "ICE": 2, "FIGHTING": .5, "GROUND": .5, "FLYING": 2, "BUG": 2, "STEEL": .5},
    "GHOST": {"NORMAL": 0, "PSYCHIC": 2, "GHOST": 2, "DARK": .5},
    "DRAGON": {"DRAGON": 2, "STEEL": .5, "FAIRY": 0},
    "DARK": {"FIGHTING": .5, "PSYCHIC": 2, "GHOST": 2, "DARK": .5, "FAIRY": .5},
    "STEEL": {"FIRE": .5, "WATER": .5, "ELECTRIC": .5, "ICE": 2, "ROCK": 2, "STEEL": .5, "FAIRY": 2},
    "FAIRY": {"FIRE": .5, "FIGHTING": 2, "POISON": .5, "DRAGON": 2, "DARK": 2, "STEEL": .5},
}

FIRST_TURN_ONLY = {"fakeout", "firstimpression", "matblock"}
PROTECT_MOVES = {"protect", "detect", "spikyshield", "kingsshield", "banefulbunker", "silktrap",
                 "burningbulwark", "obstruct", "maxguard", "wideguard", "quickguard"}
# Damaging moves that are meant for an ally (Pollen Puff heals an ally; Beat Up can trigger Justified).
ALLY_FRIENDLY_DAMAGING = {"pollenpuff", "beatup"}
# Move target classes that hit both foes; ALL_ADJACENT also hits your partner.
SPREAD_TARGETS = {"ALL_ADJACENT_FOES", "ALL_ADJACENT", "ALLADJACENTFOES", "ALLADJACENT"}
HITS_ALLY_TOO = {"ALL_ADJACENT", "ALLADJACENT"}
STAGE = {-6: 2 / 8, -5: 2 / 7, -4: 2 / 6, -3: 2 / 5, -2: 2 / 4, -1: 2 / 3, 0: 1, 1: 1.5, 2: 2, 3: 2.5, 4: 3, 5: 3.5, 6: 4}
SHORTLIST_SIZE = 3
ALLY_DAMAGE_LIMIT_PCT = 25.0  # a spread move may not hit our own partner harder than this unless it Protects


def effectiveness(move_type: str | None, defender_types: list[str] | None) -> float:
    m = 1.0
    for t in defender_types or []:
        m *= TYPE_CHART.get(str(move_type or "").upper(), {}).get(str(t).upper(), 1.0)
    return m


def _stat(mon: dict, key: str) -> float:
    """Level-50 stat from the base stat (no EVs/IVs/nature), with stat-stage boosts."""
    base = (mon.get("base_stats") or {}).get(key) or 80
    boost = (mon.get("boosts") or {}).get(key, 0) or 0
    return (base + 20) * STAGE.get(max(-6, min(6, int(boost))), 1)


def estimate_damage_pct(move: dict, attacker: dict, defender: dict, spread: bool) -> float:
    """Rough % of the defender's MAX HP one hit does (level-50 formula, base stats only)."""
    bp = move.get("base_power") or 0
    if not bp:
        return 0.0
    physical = str(move.get("category", "")).upper() == "PHYSICAL"
    a = _stat(attacker, "atk" if physical else "spa")
    d = _stat(defender, "def" if physical else "spd")
    stab = 1.5 if str(move.get("move_type", "")).upper() in [str(t).upper() for t in attacker.get("types") or []] else 1.0
    mult = effectiveness(move.get("move_type"), defender.get("types"))
    damage = ((2 * 50 / 5 + 2) * bp * a / d / 50 + 2) * stab * mult * (0.75 if spread else 1.0) * 0.925  # avg roll
    max_hp = ((defender.get("base_stats") or {}).get("hp") or 80) + 75
    return 100.0 * damage / max_hp


class PokemonShortlist:
    """Per-match memory (who just entered, who used Protect last turn) plus the
    doubles_turn adapter that filters and annotates options before the model sees them."""

    def __init__(self) -> None:
        self.turns_on_field: dict[str, int] = {}
        self.last_move: dict[str, str] = {}
        self._last_active: set[str] = set()
        self._seen_version: Any = None

    # -- memory -------------------------------------------------------------------

    def _update(self, state: GameState, obs: dict) -> None:
        if state.state_version == self._seen_version:
            return  # a retry of the same decision
        self._seen_version = state.state_version
        forced = obs.get("force_switch")
        if isinstance(forced, list) and any(forced):
            return  # a replacement after a faint is not a turn on the field
        active = {p.get("species") for p in obs.get("active_pokemon") or [] if isinstance(p, dict)}
        for species in active:
            if species in self._last_active:
                self.turns_on_field[species] = self.turns_on_field.get(species, 0) + 1
            else:
                self.turns_on_field[species] = 0
                self.last_move.pop(species, None)
        self._last_active = active

    def record(self, payload: dict, slots: list[dict]) -> None:
        """Remember what each slot did this turn (for the consecutive-Protect check)."""
        for n, slot in enumerate(slots):
            species = (slot.get("active") or {}).get("species")
            choice = payload.get(f"slot_{n}") or {}
            if species and choice.get("type") == "move":
                self.last_move[species] = choice.get("move_id")
            elif species:
                self.last_move.pop(species, None)

    # -- the adapter ---------------------------------------------------------------

    def doubles_choice(self, action: LegalAction, state: GameState) -> Choice:
        obs = state.raw.get("observation") if isinstance(state.raw.get("observation"), dict) else {}
        self._update(state, obs)
        template = copy.deepcopy(action.input["action"])
        notes_by_slot = {}
        for index, slot in enumerate(template.get("slots") or []):
            notes_by_slot[slot.get("slot", index)] = self._filter_and_score(slot, obs)
        filtered = LegalAction(action_id=action.action_id, label=action.label,
                               input={**action.input, "action": template}, raw=action.raw)
        choice = starter_pokemon.doubles_choice(filtered, state)

        # Annotate what the model sees: per option, the code's numbers; per slot, a shortlist.
        for shown_slot in choice.prompt["slots"]:
            scores, removed = notes_by_slot.get(shown_slot.get("slot"), ({}, []))
            for option in shown_slot["options"]:
                key = (option.get("move_id") or option.get("species") or option.get("type"))
                if key in scores:
                    option["code_assessment"] = scores[key]["notes"]
            ranked = sorted(scores.items(), key=lambda kv: -kv[1]["score"])
            shown_slot["shortlist"] = [
                f"{name}: {info['summary']}" for name, info in ranked[:SHORTLIST_SIZE] if info["score"] > 0
            ]
            if removed:
                shown_slot["removed_by_code"] = removed
        choice.prompt["instructions"] = (
            f"{choice.prompt.get('instructions', '')} Code has removed options that cannot help (see "
            "removed_by_code) and added code_assessment to each option: type effectiveness, a ROUGH damage "
            "estimate as % of the target's max HP (base stats only), likely KOs, and warnings. Each slot's "
            "shortlist lists the strongest options by that estimate. Start from the shortlist; prefer a likely "
            "KO, then the most damage, and use Protect, Fake Out, speed control or support only when they "
            "clearly help this turn."
        )

        build, fallback, slots = choice.build, choice.fallback, template["slots"]

        by_number = {slot.get("slot", i): slot for i, slot in enumerate(slots)}

        def build_and_record(answer: dict):
            # A move with exactly one legal target needs no choice: fill it in. The model often sent
            # null for Protect (whose only target is 0), and each rejection cost a retry.
            answer = dict(answer)
            for n, slot in by_number.items():
                pick = answer.get(f"slot_{n}")
                if not isinstance(pick, dict) or not isinstance(pick.get("option"), int):
                    continue
                options = slot.get("options") or []
                if 0 <= pick["option"] < len(options):
                    targets = options[pick["option"]].get("targets") or []
                    if len(targets) == 1 and pick.get("target") != targets[0]:
                        answer[f"slot_{n}"] = {**pick, "target": targets[0]}
            payload = build(answer)
            # Joint check: a spread move that hits our own partner hard is only fine if the partner Protects.
            for n in by_number:
                mine, partner = payload.get(f"slot_{n}") or {}, payload.get(f"slot_{1 - n}") or {}
                if mine.get("type") != "move":
                    continue
                info = notes_by_slot.get(n, ({}, []))[0].get(mine.get("move_id"), {})
                if info.get("ally_pct", 0) >= ALLY_DAMAGE_LIMIT_PCT and not (
                        partner.get("type") == "move" and partner.get("move_id") in PROTECT_MOVES):
                    raise InvalidChoice(
                        f"slot_{n}: {mine.get('move_id')} also hits your partner {info.get('ally')} for about "
                        f"{info['ally_pct']:.0f}% of its HP. Change slot_{n} to a different move and keep slot_{1 - n}'s "
                        f"choice (only if slot_{1 - n} really needs to Protect this turn may slot_{n} keep it)"
                    )
            self.record(payload, slots)
            return payload

        def best_fallback():
            payload = self._best_payload(template, notes_by_slot) or fallback()
            if isinstance(payload, dict):
                self.record(payload, slots)
            return payload

        choice.build, choice.fallback = build_and_record, best_fallback
        return choice

    # -- per slot ---------------------------------------------------------------------

    def _filter_and_score(self, slot: dict, obs: dict) -> tuple[dict, list[str]]:
        """Edit slot["options"] in place (drop useless options / targets) and return
        ({option key: {score, notes, summary}}, [removed descriptions])."""
        me = slot.get("active") or {}
        species = me.get("species")
        n = slot.get("slot", 0)
        moves_info = {m.get("id"): m for m in ((obs.get("available_moves") or [[], []])[n] or []) if isinstance(m, dict)}
        opponents = {i + 1: p for i, p in enumerate(obs.get("opponent_active_pokemon") or []) if isinstance(p, dict)}
        allies = [p for p in obs.get("active_pokemon") or [] if isinstance(p, dict) and p.get("species") != species]
        ally = allies[0] if allies else None
        scores: dict[str, dict] = {}
        removed: list[str] = []
        kept = []
        for option in slot.get("options") or []:
            if option.get("type") != "move":
                kept.append(option)
                continue
            move_id = option.get("move_id")
            info = {**moves_info.get(move_id, {}), **option}
            damaging = str(info.get("category", "")).upper() != "STATUS" and (info.get("base_power") or 0) > 0

            if move_id in FIRST_TURN_ONLY and self.turns_on_field.get(species, 0) > 0:
                removed.append(f"{move_id} (only works on {species}'s first turn on the field)")
                continue

            targets = option.get("targets") or []
            if damaging and targets:
                keep_targets = []
                for t in targets:
                    if t < 0 and move_id not in ALLY_FRIENDLY_DAMAGING:
                        continue  # never attack your own side
                    if t > 0 and t in opponents and effectiveness(info.get("move_type"), opponents[t].get("types")) == 0:
                        continue  # immune
                    keep_targets.append(t)
                dropped = [t for t in targets if t not in keep_targets]
                if dropped and not keep_targets:
                    removed.append(f"{move_id} (no target it can hurt)")
                    continue
                option["targets"] = keep_targets
                if "target_options" in option:
                    option["target_options"] = [o for o in option["target_options"] if o.get("target") in keep_targets]

            kept.append(option)
            scores[move_id] = self._assess(info, option, me, opponents, ally, species)
        slot["options"] = kept
        return scores, removed

    def _assess(self, info: dict, option: dict, me: dict, opponents: dict, ally: dict | None, species: str) -> dict:
        move_id = option.get("move_id")
        target_class = str(info.get("target", "")).upper().replace("-", "_")
        spread = target_class in SPREAD_TARGETS
        damaging = str(info.get("category", "")).upper() != "STATUS" and (info.get("base_power") or 0) > 0
        notes: list[str] = []
        score = 0.0
        ally_pct, ally_name = 0.0, None
        accuracy = info.get("accuracy") if isinstance(info.get("accuracy"), (int, float)) else 1.0
        if accuracy is True:
            accuracy = 1.0
        if damaging:
            hit_targets = opponents.items() if spread else [(t, opponents[t]) for t in option.get("targets") or [] if t in opponents]
            best = 0.0
            for t, foe in hit_targets:
                mult = effectiveness(info.get("move_type"), foe.get("types"))
                pct = estimate_damage_pct(info, me, foe, spread)
                hp_left = 100.0 * (foe.get("current_hp_fraction") or 1.0)
                ko = pct >= hp_left * 1.05
                label = "immune" if mult == 0 else f"x{mult:g}"
                notes.append(f"vs {foe.get('species')} (target {t}): {label}, ~{pct:.0f}% of max HP"
                             + (", likely KO" if ko else "") + f", it has {hp_left:.0f}% left")
                value = min(pct, hp_left) * accuracy + (40 if ko else 0)
                best = best + value if spread else max(best, value)
            score = best
            if target_class in HITS_ALLY_TOO and ally:
                mult = effectiveness(info.get("move_type"), ally.get("types"))
                pct = estimate_damage_pct(info, me, ally, True)
                if mult > 0:
                    ally_hp = 100.0 * (ally.get("current_hp_fraction") or 1.0)
                    kills_ally = pct >= ally_hp
                    notes.append(f"WARNING: also hits your partner {ally.get('species')} (x{mult:g}, ~{pct:.0f}% of its max HP"
                                 + (", could knock it out" if kills_ally else "")
                                 + "); only worth it if your partner uses Protect this turn")
                    # Your own HP is worth more than the opponent's: losing a partner costs a whole slot.
                    score -= min(pct, ally_hp) * 1.5 + (40 if kills_ally else 0)
                    ally_pct = min(pct, ally_hp)
                    ally_name = ally.get("species")
                else:
                    notes.append(f"also hits your partner {ally.get('species')}, but it is immune")
            if accuracy < 1:
                notes.append(f"{accuracy * 100:.0f}% accurate")
        else:
            notes.append("status / support move (no damage)")
            score = 5.0
        if move_id in PROTECT_MOVES:
            if self.last_move.get(species) in PROTECT_MOVES:
                notes.append("WARNING: you used a protecting move last turn; using it again in a row usually fails")
                score = -10.0
            else:
                score = 10.0
        if move_id in FIRST_TURN_ONLY:
            notes.append("works this turn only (first turn on the field): flinches the target")
            score = 30.0
        warnings = [n for n in notes if n.startswith("WARNING")]
        summary = "; ".join([n for n in notes if not n.startswith("WARNING")][:2] + warnings)
        return {"score": round(score, 1), "notes": notes, "summary": summary, "ally_pct": ally_pct, "ally": ally_name}

    def _best_payload(self, template: dict, notes_by_slot: dict) -> dict | None:
        """The highest-scoring legal choice per slot, used when the model gives no valid answer."""
        try:
            picks = {}
            taken = None
            for slot in sorted(template["slots"], key=lambda s: s.get("slot", 0)):
                scores, _ = notes_by_slot.get(slot.get("slot", 0), ({}, []))
                options = slot["options"]
                moves = [o for o in options if o.get("type") == "move" and o.get("move_id") in scores]
                if moves:
                    best = max(moves, key=lambda o: scores[o["move_id"]]["score"])
                    targets = best.get("targets") or []
                    pick = {"type": "move", "move_id": best["move_id"]}
                    foes = [t for t in targets if t > 0]
                    if targets:
                        pick["target"] = (foes or targets)[0]
                elif any(o.get("type") == "switch" and o.get("species") != taken for o in options):
                    sw = next(o for o in options if o.get("type") == "switch" and o.get("species") != taken)
                    pick = {"type": "switch", "species": sw["species"]}
                    taken = sw["species"]
                else:
                    pick = {"type": "pass"}
                picks[f"slot_{slot.get('slot', 0)}"] = pick
            if picks.get("slot_0", {}).get("type") == picks.get("slot_1", {}).get("type") == "pass":
                return None
            return {"type": "doubles_turn", **picks}
        except (KeyError, TypeError, StopIteration):
            return None
