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


# Every draft card is a fixed set, so an opponent's moves are known from its species even though
# Team Preview does not show them (built from all 47 cards seen in our draft logs).
CARD_MOVES: dict[str, list[str]] = {
    "amoonguss": ['spore', 'ragepowder', 'pollenpuff', 'sludgebomb'],
    "arcanine": ['flareblitz', 'extremespeed', 'snarl', 'protect'],
    "archaludon": ['bodypress', 'dracometeor', 'flashcannon', 'protect'],
    "basculegion": ['wavecrash', 'aquajet', 'liquidation', 'protect'],
    "baxcalibur": ['iciclespear', 'glaiverush', 'iceshard', 'protect'],
    "chiyu": ['heatwave', 'darkpulse', 'overheat', 'snarl'],
    "chienpao": ['iciclecrash', 'sacredsword', 'suckerpunch', 'protect'],
    "cresselia": ['icywind', 'moonblast', 'helpinghand', 'protect'],
    "dondozo": ['wavecrash', 'earthquake', 'liquidation', 'protect'],
    "dragonite": ['extremespeed', 'scaleshot', 'tailwind', 'protect'],
    "fluttermane": ['moonblast', 'shadowball', 'icywind', 'protect'],
    "garchomp": ['earthquake', 'rockslide', 'ironhead', 'protect'],
    "gholdengo": ['makeitrain', 'shadowball', 'nastyplot', 'protect'],
    "greattusk": ['headlongrush', 'closecombat', 'rockslide', 'protect'],
    "grimmsnarl": ['lightscreen', 'reflect', 'spiritbreak', 'thunderwave'],
    "gyarados": ['waterfall', 'earthquake', 'taunt', 'protect'],
    "hatterene": ['trickroom', 'dazzlinggleam', 'psychic', 'mysticalfire'],
    "incineroar": ['fakeout', 'knockoff', 'partingshot', 'flareblitz'],
    "indeedeef": ['followme', 'helpinghand', 'dazzlinggleam', 'psychic'],
    "ironbundle": ['freezedry', 'hydropump', 'encore', 'protect'],
    "ironhands": ['fakeout', 'closecombat', 'wildcharge', 'drainpunch'],
    "irontreads": ['earthquake', 'ironhead', 'highhorsepower', 'protect'],
    "ironvaliant": ['moonblast', 'closecombat', 'thunderbolt', 'protect'],
    "kingambit": ['suckerpunch', 'ironhead', 'kowtowcleave', 'protect'],
    "klefki": ['reflect', 'lightscreen', 'dazzlinggleam', 'foulplay'],
    "landorustherian": ['earthquake', 'rockslide', 'uturn', 'protect'],
    "lucario": ['closecombat', 'bulletpunch', 'poisonjab', 'protect'],
    "milotic": ['scald', 'icebeam', 'recover', 'protect'],
    "pelipper": ['hurricane', 'weatherball', 'tailwind', 'protect'],
    "porygon2": ['trickroom', 'triattack', 'icebeam', 'recover'],
    "rillaboom": ['fakeout', 'woodhammer', 'grassyglide', 'uturn'],
    "sableye": ['foulplay', 'fakeout', 'willowisp', 'taunt'],
    "salamence": ['dracometeor', 'hurricane', 'tailwind', 'protect'],
    "screamtail": ['dazzlinggleam', 'encore', 'wish', 'protect'],
    "sneasler": ['fakeout', 'closecombat', 'direclaw', 'protect'],
    "sylveon": ['hypervoice', 'shadowball', 'calmmind', 'protect'],
    "talonflame": ['tailwind', 'bravebird', 'taunt', 'protect'],
    "thundurus": ['thunderbolt', 'sludgebomb', 'taunt', 'protect'],
    "tinglu": ['ruination', 'spikes', 'earthquake', 'protect'],
    "torkoal": ['eruption', 'heatwave', 'yawn', 'protect'],
    "tornadus": ['bleakwindstorm', 'taunt', 'tailwind', 'protect'],
    "toxapex": ['liquidation', 'haze', 'toxic', 'protect'],
    "tyranitar": ['rockslide', 'knockoff', 'lowkick', 'protect'],
    "ursaluna": ['facade', 'headlongrush', 'earthquake', 'protect'],
    "urshifurapidstrike": ['surgingstrikes', 'closecombat', 'aquajet', 'protect'],
    "whimsicott": ['tailwind', 'moonblast', 'encore', 'lightscreen'],
    "wochien": ['leechseed', 'foulplay', 'gigadrain', 'protect'],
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


# Types of every card in the pool. Draft cards don't carry types; the counter-draft check needs them.
CARD_TYPES: dict[str, list[str]] = {
    "amoonguss": ["GRASS", "POISON"], "arcanine": ["FIRE"], "archaludon": ["STEEL", "DRAGON"],
    "basculegion": ["WATER", "GHOST"], "baxcalibur": ["DRAGON", "ICE"], "chienpao": ["DARK", "ICE"],
    "chiyu": ["DARK", "FIRE"], "cresselia": ["PSYCHIC"], "dondozo": ["WATER"], "dragonite": ["DRAGON", "FLYING"],
    "fluttermane": ["GHOST", "FAIRY"], "garchomp": ["DRAGON", "GROUND"], "gholdengo": ["STEEL", "GHOST"],
    "greattusk": ["GROUND", "FIGHTING"], "grimmsnarl": ["DARK", "FAIRY"], "gyarados": ["WATER", "FLYING"],
    "hatterene": ["PSYCHIC", "FAIRY"], "incineroar": ["FIRE", "DARK"], "indeedeef": ["PSYCHIC", "NORMAL"],
    "ironbundle": ["ICE", "WATER"], "ironhands": ["FIGHTING", "ELECTRIC"], "irontreads": ["GROUND", "STEEL"],
    "ironvaliant": ["FAIRY", "FIGHTING"], "kingambit": ["DARK", "STEEL"], "klefki": ["STEEL", "FAIRY"],
    "landorustherian": ["GROUND", "FLYING"], "lucario": ["FIGHTING", "STEEL"], "milotic": ["WATER"],
    "pelipper": ["WATER", "FLYING"], "porygon2": ["NORMAL"], "rillaboom": ["GRASS"], "sableye": ["DARK", "GHOST"],
    "salamence": ["DRAGON", "FLYING"], "screamtail": ["FAIRY", "PSYCHIC"], "sneasler": ["FIGHTING", "POISON"],
    "sylveon": ["FAIRY"], "talonflame": ["FIRE", "FLYING"], "thundurus": ["ELECTRIC", "FLYING"],
    "tinglu": ["DARK", "GROUND"], "torkoal": ["FIRE"], "tornadus": ["FLYING"], "toxapex": ["POISON", "WATER"],
    "tyranitar": ["ROCK", "DARK"], "ursaluna": ["GROUND", "NORMAL"], "urshifurapidstrike": ["FIGHTING", "WATER"],
    "whimsicott": ["GRASS", "FAIRY"], "wochien": ["DARK", "GRASS"],
}
# Cards whose job is support rather than damage (screens, Trick Room, redirection, Tailwind, Spore...).
SUPPORT_CARDS = {"klefki", "grimmsnarl", "porygon2", "cresselia", "tornadus", "whimsicott", "amoonguss",
                 "indeedeef", "pelipper", "torkoal", "sableye", "hatterene", "toxapex", "dondozo", "screamtail"}
_LEVITATE = {"cresselia"}


def _hits_hard(attacker: str, defender: str) -> list[str]:
    """attacker's damaging card moves that hit defender super-effectively."""
    types = CARD_TYPES.get(defender)
    if not types:
        return []
    out = []
    for m in CARD_MOVES.get(attacker, []):
        t = MOVE_TYPES.get(m)
        if not t or m not in MOVE_DATA:
            continue
        mult = 0.0 if (t == "GROUND" and defender in _LEVITATE) else effectiveness(t, types)
        if mult >= 2:
            out.append(m)
    return out


def _walls(defender: str, attacker: str) -> bool:
    """defender resists or is immune to every damaging card move of attacker's STAB types."""
    types = CARD_TYPES.get(defender)
    atk_types = set(CARD_TYPES.get(attacker, []))
    stab = [MOVE_TYPES[m] for m in CARD_MOVES.get(attacker, []) if m in MOVE_DATA and MOVE_TYPES.get(m) in atk_types]
    if not types or not stab:
        return False
    return all((0.0 if (t == "GROUND" and defender in _LEVITATE) else effectiveness(t, types)) < 1 for t in stab)


def counter_draft(obs: dict) -> dict:
    """Score each available card against the opponent's picks so far, and say what our roster lacks.
    A test loss: the opponent named, with nearly every pick, how it beat one of ours (Gholdengo
    "immune to the Fighting type of their Iron Hands", Thundurus "immune to the Ground type of their
    Landorus"), while we drafted four support cards around two attackers."""
    me = obs.get("current_seat")
    rosters = obs.get("rosters") or {}
    ours = [_key(c.get("species")) for c in rosters.get(me, [])] if isinstance(rosters, dict) else []
    theirs = [_key(c.get("species")) for seat, cards in (rosters.items() if isinstance(rosters, dict) else [])
              if seat != me for c in cards]
    rows = []
    for c in obs.get("available_cards") or []:
        k = _key(c.get("species"))
        beats = [f"{t}" for t in theirs if _hits_hard(k, t)]
        walls = [t for t in theirs if _walls(k, t)]
        beaten_by = [t for t in theirs if _hits_hard(t, k)]
        # Cards that answer what WE picked are what the opponent wants next: taking one also denies it.
        denies = [o for o in ours if _hits_hard(k, o) or _walls(k, o)]
        score = 1.0 * len(beats) + 0.7 * len(walls) - 0.8 * len(beaten_by) + 0.4 * len(denies)
        rows.append({"species": c.get("species"), "counter_score": round(score, 1),
                     "hits_their_picks_super_effectively": beats, "walls_their_picks": walls,
                     "their_picks_that_hit_it_super_effectively": beaten_by,
                     "denies_an_answer_to_our": denies, "role": "support" if k in SUPPORT_CARDS else "attacker"})
    rows.sort(key=lambda r: -r["counter_score"])
    attackers = sum(1 for o in ours if o not in SUPPORT_CARDS)
    needs = []
    if len(ours) >= 2 and attackers < max(2, (len(ours) + 2) // 2):
        needs.append(f"only {attackers} attacker(s) among {len(ours)} picks: take a damage dealer next")
    return {"vs_opponent_picks": rows[:8], "our_roster_needs": needs}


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
    return {"available_cards_by_scouted_win_rate": rated, "top_threats_in_pool": threats, **counter_draft(obs)}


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
    # The other direction: which of THEIR Pokémon hit each of ours super-effectively (their moves come
    # from the fixed card sets). Yuzhe's agent drafts Iron Hands early and uses Close Combat most,
    # which hits our favourite pick, Archaludon, for double damage.
    their_answers, most_threatened = {}, []
    for mon in ours:
        name = mon.get("name") or mon.get("species")
        hitters = []
        for foe in theirs:
            moves = CARD_MOVES.get(_key(foe.get("species") or foe.get("name")), [])
            hits = [m for m in moves if MOVE_TYPES.get(m) and effectiveness(MOVE_TYPES[m], mon.get("types")) >= 2]
            if hits:
                hitters.append(f"{foe.get('name') or foe.get('species')} ({', '.join(hits)})")
        their_answers[name] = hitters
    # Two-way matchup score per Pokémon of ours. Counting only "who hits us hard" made the model bench
    # Iron Hands and Tyranitar in a test loss, though they were our best answers to that team: offence
    # (foes we hit super-effectively) and resistances to their attack types matter as much.
    foe_types = {}
    for foe in theirs:
        for m in CARD_MOVES.get(_key(foe.get("species") or foe.get("name")), []):
            if MOVE_TYPES.get(m) and MOVE_TYPES[m] != "NORMAL":
                foe_types.setdefault(MOVE_TYPES[m], 0)
                foe_types[MOVE_TYPES[m]] += 1
    tier_bonus = {"A": 1.0, "B": 0.0, "C": -1.0}
    matchup = {}
    for mon in ours:
        name = mon.get("name") or mon.get("species")
        offence = sum(1 for hitters in answers.values() if any(h.startswith(f"{name} (") for h in hitters))
        defence = len(their_answers[name])
        # distinct attack types resisted (counting every move over-rated Steel types like Klefki)
        resists = sum(1 for t in foe_types if effectiveness(t, mon.get("types")) < 1)
        tier = (record(mon.get("species")) or {}).get("tier", "B")[0]
        score = offence + 0.5 * resists - 0.8 * defence + tier_bonus.get(tier, 0.0)
        matchup[name] = {"score": round(score, 1), "hits_super_effectively": offence,
                         "resisted_enemy_attacks": resists, "hit_super_effectively_by": defence}
    best_four = [n for n, _ in sorted(matchup.items(), key=lambda kv: -kv[1]["score"])[:4]]
    ranked = sorted(their_answers.items(), key=lambda kv: -len(kv[1]))
    most_threatened = [n for n, h in ranked if len(h) >= 3 and n not in best_four][:3]
    attack_types: dict[str, set] = {}
    for foe in theirs:
        for m in CARD_MOVES.get(_key(foe.get("species") or foe.get("name")), []):
            if MOVE_TYPES.get(m) and MOVE_TYPES[m] != "NORMAL":  # Normal is never super-effective
                attack_types.setdefault(MOVE_TYPES[m], set()).add(foe.get("name") or foe.get("species"))
    common_attack_types = {t: sorted(users) for t, users in attack_types.items() if len(users) >= 3}
    return {"super_effective_answers": answers, "no_super_effective_answer_to": gaps,
            "opponent_top_threats": threats, "our_roster_scouted_tiers": roster_rates,
            "their_super_effective_answers_to_ours": their_answers,
            "our_most_threatened": most_threatened,
            "matchup_scores": matchup, "suggested_bring": best_four,
            "their_common_attack_types": common_attack_types}


# Base power and category of the damaging moves in the card pool, for estimating what the OPPONENT can do
# to us (their moves come from CARD_MOVES). Multi-hit moves use their typical total; spread flags match
# Showdown's targets (both foes, or everyone adjacent).
MOVE_DATA: dict[str, dict] = {
    "aquajet": {"bp": 40, "cat": "PHYSICAL", "priority": 1}, "bleakwindstorm": {"bp": 100, "cat": "SPECIAL", "spread": True},
    "bodypress": {"bp": 80, "cat": "PHYSICAL"}, "bravebird": {"bp": 120, "cat": "PHYSICAL"},
    "bulletpunch": {"bp": 40, "cat": "PHYSICAL", "priority": 1}, "closecombat": {"bp": 120, "cat": "PHYSICAL"},
    "darkpulse": {"bp": 80, "cat": "SPECIAL"}, "dazzlinggleam": {"bp": 80, "cat": "SPECIAL", "spread": True},
    "direclaw": {"bp": 80, "cat": "PHYSICAL"}, "dracometeor": {"bp": 130, "cat": "SPECIAL"},
    "drainpunch": {"bp": 75, "cat": "PHYSICAL"}, "earthquake": {"bp": 100, "cat": "PHYSICAL", "spread": True},
    "eruption": {"bp": 150, "cat": "SPECIAL", "spread": True}, "extremespeed": {"bp": 80, "cat": "PHYSICAL", "priority": 2},
    "facade": {"bp": 70, "cat": "PHYSICAL"}, "fakeout": {"bp": 40, "cat": "PHYSICAL", "priority": 3},
    "flareblitz": {"bp": 120, "cat": "PHYSICAL"}, "flashcannon": {"bp": 80, "cat": "SPECIAL"},
    "foulplay": {"bp": 95, "cat": "PHYSICAL"}, "freezedry": {"bp": 70, "cat": "SPECIAL"},
    "gigadrain": {"bp": 75, "cat": "SPECIAL"}, "glaiverush": {"bp": 120, "cat": "PHYSICAL"},
    "grassyglide": {"bp": 55, "cat": "PHYSICAL"}, "headlongrush": {"bp": 120, "cat": "PHYSICAL"},
    "heatwave": {"bp": 95, "cat": "SPECIAL", "spread": True}, "highhorsepower": {"bp": 95, "cat": "PHYSICAL"},
    "hurricane": {"bp": 110, "cat": "SPECIAL"}, "hydropump": {"bp": 110, "cat": "SPECIAL"},
    "hypervoice": {"bp": 90, "cat": "SPECIAL", "spread": True}, "icebeam": {"bp": 90, "cat": "SPECIAL"},
    "iceshard": {"bp": 40, "cat": "PHYSICAL", "priority": 1}, "iciclecrash": {"bp": 85, "cat": "PHYSICAL"},
    "iciclespear": {"bp": 75, "cat": "PHYSICAL"}, "icywind": {"bp": 55, "cat": "SPECIAL", "spread": True},
    "ironhead": {"bp": 80, "cat": "PHYSICAL"}, "knockoff": {"bp": 97, "cat": "PHYSICAL"},
    "kowtowcleave": {"bp": 85, "cat": "PHYSICAL"}, "liquidation": {"bp": 85, "cat": "PHYSICAL"},
    "lowkick": {"bp": 80, "cat": "PHYSICAL"}, "makeitrain": {"bp": 120, "cat": "SPECIAL", "spread": True},
    "moonblast": {"bp": 95, "cat": "SPECIAL"}, "mysticalfire": {"bp": 75, "cat": "SPECIAL"},
    "overheat": {"bp": 130, "cat": "SPECIAL"}, "poisonjab": {"bp": 80, "cat": "PHYSICAL"},
    "pollenpuff": {"bp": 90, "cat": "SPECIAL"}, "psychic": {"bp": 90, "cat": "SPECIAL"},
    "rockslide": {"bp": 75, "cat": "PHYSICAL", "spread": True}, "sacredsword": {"bp": 90, "cat": "PHYSICAL"},
    "scald": {"bp": 80, "cat": "SPECIAL"}, "scaleshot": {"bp": 75, "cat": "PHYSICAL"},
    "shadowball": {"bp": 80, "cat": "SPECIAL"}, "sludgebomb": {"bp": 90, "cat": "SPECIAL"},
    "snarl": {"bp": 55, "cat": "SPECIAL", "spread": True}, "spiritbreak": {"bp": 75, "cat": "PHYSICAL"},
    "suckerpunch": {"bp": 70, "cat": "PHYSICAL", "priority": 1}, "surgingstrikes": {"bp": 75, "cat": "PHYSICAL"},
    "thunderbolt": {"bp": 90, "cat": "SPECIAL"}, "triattack": {"bp": 80, "cat": "SPECIAL"},
    "uturn": {"bp": 70, "cat": "PHYSICAL"}, "waterfall": {"bp": 80, "cat": "PHYSICAL"},
    "wavecrash": {"bp": 120, "cat": "PHYSICAL"}, "weatherball": {"bp": 50, "cat": "SPECIAL"},
    "wildcharge": {"bp": 90, "cat": "PHYSICAL"}, "woodhammer": {"bp": 120, "cat": "PHYSICAL"},
}
MOVE_TYPES.setdefault("makeitrain", "STEEL")


def foe_moves(foe: dict) -> list[dict]:
    """The damaging moves an opponent Pokémon can use (its fixed card set plus anything revealed), as
    move dicts the damage estimate understands."""
    names = set(CARD_MOVES.get(_key(foe.get("species") or foe.get("name")), [])) | {_key(m) for m in foe.get("moves") or []}
    out = []
    for m in names:
        d = MOVE_DATA.get(m)
        if d and MOVE_TYPES.get(m):
            out.append({"move_id": m, "base_power": d["bp"], "category": d["cat"], "move_type": MOVE_TYPES[m],
                        "spread": d.get("spread", False), "priority": d.get("priority", 0)})
    return out
