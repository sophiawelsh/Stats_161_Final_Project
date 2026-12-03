"""Scouting data for the Pokémon draft and Team Preview.

Source: all 38 completed games of the "Weds 12/2 Pokemon" tournament (12 other agents),
pulled from the public replays on 2026-12-02 (draft picks, Team Preview, results). One
tournament is a small sample, so this is guidance for the model, not a rule: rates are
"won / games" for each Pokémon, counted when it was brought to battle (or, where it was
rarely brought, when it was drafted).
"""

from __future__ import annotations

import re

from agent.pokemon_shortlist import effectiveness

# species -> (wins, games)
SCOUTED_RECORD: dict[str, tuple[int, int]] = {
    # brought to battle
    "Archaludon": (16, 17), "Flutter Mane": (8, 10), "Basculegion": (10, 15), "Iron Hands": (18, 28),
    "Indeedee-F": (5, 8), "Incineroar": (12, 20), "Landorus-Therian": (7, 12), "Dragonite": (5, 9),
    "Gyarados": (5, 9), "Iron Bundle": (4, 8), "Tornadus": (6, 12), "Arcanine": (3, 8),
    "Rillaboom": (9, 26), "Hatterene": (3, 9), "Thundurus": (5, 16),
    # drafted (rarely brought)
    "Klefki": (6, 9), "Porygon2": (5, 8), "Cresselia": (6, 10), "Gholdengo": (4, 8), "Amoonguss": (5, 10),
    "Grimmsnarl": (6, 13), "Chien-Pao": (4, 10), "Dondozo": (2, 8), "Great Tusk": (2, 8), "Wo-Chien": (2, 12),
}
TOP_THREATS = {"Archaludon", "Flutter Mane"}  # the two best performers: plan an answer whenever the opponent has one

# Types of the damaging moves in the card pool (status moves omitted).
MOVE_TYPES = {
    "aquajet": "WATER", "bleakwindstorm": "FLYING", "bodypress": "FIGHTING", "bravebird": "FLYING",
    "bulletpunch": "STEEL", "closecombat": "FIGHTING", "darkpulse": "DARK", "dazzlinggleam": "FAIRY",
    "direclaw": "POISON", "dracometeor": "DRAGON", "drainpunch": "FIGHTING", "earthquake": "GROUND",
    "eruption": "FIRE", "extremespeed": "NORMAL", "facade": "NORMAL", "fakeout": "NORMAL",
    "flareblitz": "FIRE", "flashcannon": "STEEL", "foulplay": "DARK", "freezedry": "ICE",
    "gigadrain": "GRASS", "glaiverush": "DRAGON", "grassyglide": "GRASS", "headlongrush": "GROUND",
    "heatwave": "FIRE", "highhorsepower": "GROUND", "hurricane": "FLYING", "hydropump": "WATER",
    "hypervoice": "NORMAL", "icebeam": "ICE", "iceshard": "ICE", "iciclecrash": "ICE", "iciclespear": "ICE",
    "icywind": "ICE", "ironhead": "STEEL", "knockoff": "DARK", "kowtowcleave": "DARK", "liquidation": "WATER",
    "lowkick": "FIGHTING", "moonblast": "FAIRY", "mysticalfire": "FIRE", "overheat": "FIRE",
    "poisonjab": "POISON", "pollenpuff": "BUG", "psychic": "PSYCHIC", "rockslide": "ROCK",
    "sacredsword": "FIGHTING", "scald": "WATER", "scaleshot": "DRAGON", "shadowball": "GHOST",
    "sludgebomb": "POISON", "snarl": "DARK", "spiritbreak": "FAIRY", "suckerpunch": "DARK",
    "surgingstrikes": "WATER", "thunderbolt": "ELECTRIC", "triattack": "NORMAL", "uturn": "BUG",
    "waterfall": "WATER", "wavecrash": "WATER", "weatherball": "NORMAL", "wildcharge": "ELECTRIC",
    "woodhammer": "GRASS",
}


def _key(name) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


_BY_KEY = {_key(s): s for s in SCOUTED_RECORD}


def record(species) -> dict | None:
    name = _BY_KEY.get(_key(species))
    if not name:
        return None
    w, n = SCOUTED_RECORD[name]
    rate = w / n
    tier = "A (strong)" if rate >= 0.62 else "B (average)" if rate >= 0.45 else "C (weak: avoid unless needed)"
    return {"species": name, "scouted_record": f"{w}/{n} won", "win_rate": round(rate, 2), "tier": tier}


def draft_guidance(obs: dict) -> dict:
    """Scouted tier for every card still available, plus which top threats are in the pool."""
    cards = obs.get("available_cards") or []
    rated = []
    for c in cards:
        r = record(c.get("species"))
        rated.append({"card_id": c.get("card_id"), "species": c.get("species"),
                      **({"tier": r["tier"], "scouted_record": r["scouted_record"]} if r else {"tier": "unrated"})})
    rated.sort(key=lambda x: -(record(x["species"]) or {"win_rate": 0.5})["win_rate"])
    threats = [c["species"] for c in cards if (record(c.get("species")) or {}).get("species") in TOP_THREATS]
    return {"available_cards_by_scouted_win_rate": rated, "top_threats_in_pool": threats}


def preview_guidance(obs: dict) -> dict:
    """At Team Preview: for each opponent Pokémon, which of ours hit it super-effectively, and
    any opponent we have no super-effective answer to (a coverage gap). In a test loss our
    lineup had no good answer to Archaludon."""
    ours = obs.get("your_roster") or []
    theirs = obs.get("opponent_roster") or []
    answers, gaps, threats = {}, [], []
    for foe in theirs:
        name = foe.get("name") or foe.get("species")
        best = []
        for mon in ours:
            hits = [m for m in mon.get("moves") or [] if MOVE_TYPES.get(_key(m))
                    and effectiveness(MOVE_TYPES[_key(m)], foe.get("types")) >= 2]
            if hits:
                best.append(f"{mon.get('name') or mon.get('species')} ({', '.join(hits)})")
        answers[name] = best
        if not best:
            gaps.append(name)
        if (record(name) or {}).get("species") in TOP_THREATS:
            threats.append(name)
    roster_rates = {(m.get("name") or m.get("species")): (record(m.get("species")) or {}).get("tier", "unrated") for m in ours}
    return {"super_effective_answers": answers, "no_super_effective_answer_to": gaps,
            "opponent_top_threats": threats, "our_roster_scouted_tiers": roster_rates}
