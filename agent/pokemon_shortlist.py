"""Advisory joint-action ranking for the existing doubles adapter."""

from __future__ import annotations

import copy
from itertools import product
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
PRANKSTER_TAILWIND = {'whimsicott', 'tornadus', 'tornadusincarnate'}
# Always critical: a test loss's Landorus was rated ~25% to be KO'd by Urshifu's Surging Strikes; one hit did it.
ALWAYS_CRIT = {'surgingstrikes', 'wickedblow', 'flowertrick', 'stormthrow', 'frostbreath'}
FOE_INVESTMENT = 1.3  # threat estimates only: a trained attacker hits ~30% harder than base stats suggest
# Moves that lower the user's own stats: fine for a KO, a cost when a steadier move does the same job.
SELF_DROP = {'dracometeor': 10, 'overheat': 10, 'leafstorm': 10, 'makeitrain': 5, 'closecombat': 4,
             'headlongrush': 4, 'superpower': 5, 'armorcannon': 5}
PIVOT_MOVES = {'uturn', 'voltswitch', 'flipturn', 'partingshot', 'teleport', 'chillyreception'}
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
    mid = str(move.get("move_id") or move.get("id") or "").lower()
    # Body Press uses the user's Defense, Foul Play the TARGET's Attack. With Attack used instead,
    # Archaludon's Body Press (230 base Def) was scored at well under half its real damage.
    a = (_stat(attacker, "def") if mid == "bodypress" else _stat(defender, "atk") if mid == "foulplay"
         else _stat(attacker, "atk" if physical else "spa"))
    d = _stat(defender, "def" if physical else "spd")
    stab = 1.5 if str(move.get("move_type", "")).upper() in [str(t).upper() for t in attacker.get("types") or []] else 1.0
    mult = effectiveness(move.get("move_type"), defender.get("types"))
    if str(move.get("move_type", "")).upper() == "GROUND" and \
            str(defender.get("ability") or "").lower().replace(" ", "") == "levitate":
        mult = 0.0  # Levitate (Cresselia and others): immune to Ground moves
    damage = ((2 * 50 / 5 + 2) * bp * a / d / 50 + 2) * stab * mult * (0.75 if spread else 1.0) * 0.925  # avg roll
    if mid in ALWAYS_CRIT:
        damage *= 1.5  # Surging Strikes, Wicked Blow, Flower Trick always land a critical hit
    max_hp = ((defender.get("base_stats") or {}).get("hp") or 80) + 75
    return 100.0 * damage / max_hp


# Keep all server options: uncertain mechanics must not become hard exclusions.
SELF_GUARDS = PROTECT_MOVES - {'wideguard', 'quickguard'}
PRIORITY = {'fakeout':3,'firstimpression':2,'extremespeed':2,'protect':4,
            'detect':4,'quickattack':1,'aquajet':1,'bulletpunch':1,'machpunch':1,
            'iceshard':1,'shadowsneak':1,'suckerpunch':1,'trickroom':-7}

def accuracy_fraction(value):
    if value is True or value is None: return 1.0
    if not isinstance(value, (int,float)): return 1.0
    return max(0., min(1., value / 100 if value > 1 else value))

def hp(mon):
    v = mon.get('current_hp_fraction')
    return 100 * max(0., min(1., v)) if isinstance(v,(int,float)) else 100.

def speed(mon):
    v = _stat(mon,'spe')
    if str(mon.get('status','')).lower() in ('par','paralysis'): v *= .5
    return v

def damage(move, attacker, defender, spread=False):
    # Average roll; uncertainty extends beyond random rolls because stats are approximate.
    v = estimate_damage_pct(move, attacker, defender, spread)
    if str(move.get('category','')).upper() == 'PHYSICAL' and str(attacker.get('status','')).lower() in ('brn','burn') and str(attacker.get('ability','')).lower() != 'guts': v *= .5
    ability = str(defender.get('ability','')).lower().replace(' ','')
    typ = str(move.get('move_type','')).upper()
    if (typ == 'GROUND' and ability == 'levitate') or (typ == 'FIRE' and ability == 'flashfire') or (typ == 'WATER' and ability in ('waterabsorb','stormdrain','dryskin')) or (typ == 'ELECTRIC' and ability in ('voltabsorb','lightningrod','motordrive')): v = 0.
    return v

class PokemonShortlist:
    def __init__(self):
        self.turns_on_field = {}
        self.last_move = {}
        self._last_active = set()
        self.foe_turns = {}
        self._last_foes = set()
        self._seen_version = None

    def _update(self,state,obs):
        if state.state_version == self._seen_version: return
        self._seen_version = state.state_version
        if any(obs.get('force_switch') or []) if isinstance(obs.get('force_switch'),list) else bool(obs.get('force_switch')): return
        active = {p.get('species') for p in obs.get('active_pokemon') or [] if isinstance(p,dict)}
        for s in active:
            self.turns_on_field[s] = self.turns_on_field.get(s,-1)+1 if s in self._last_active else 0
            if s not in self._last_active: self.last_move.pop(s,None)
        self._last_active = active
        foes = {p.get('species') for p in obs.get('opponent_active_pokemon') or [] if isinstance(p,dict)}
        for s in foes:
            self.foe_turns[s] = self.foe_turns.get(s,-1)+1 if s in self._last_foes else 0
        self._last_foes = foes

    def record(self,payload,slots):
        if not isinstance(payload,dict): return
        for i,slot in enumerate(slots):
            s=(slot.get('active') or {}).get('species'); pick=payload.get(f"slot_{slot.get('slot',i)}") or {}
            if s: self.last_move[s]=pick.get('move_id') if pick.get('type')=='move' else None

    def _acts_before(self, mine, foe):
        """Whether our Pokémon moves before this foe (same priority), counting Tailwind and Trick Room."""
        a = speed(mine) * (2 if getattr(self, '_ours_tw', False) else 1)
        b = speed(foe) * (2 if getattr(self, '_theirs_tw', False) else 1)
        return a < b if getattr(self, '_trick_room', False) else a > b

    @staticmethod
    def _acting_chance(me, obs):
        """Chance our Pokémon acts at all this turn: confusion (hits itself 1/3 of the time) and
        paralysis (fully paralysed 1/4). In a test loss a confused Tornadus's move was still counted
        as an 80% KO, which put a resisted chip attack at #1 on two turns."""
        chance, why = 1.0, []
        if str(me.get('status','')).lower() in ('par','paralysis'):
            chance *= .75; why.append('paralysed (acts 75%)')
        name = ''.join(ch for ch in str(me.get('species') or me.get('name') or '').lower() if ch.isalnum())
        log = obs.get('protocol_log')
        lines = log if isinstance(log, list) else str(log or '').splitlines()
        confused = False
        for line in lines:
            low = str(line).lower(); flat = ''.join(ch for ch in low if ch.isalnum() or ch == '|')
            if name and name in flat:
                if '|-start|' in low and 'confusion' in low: confused = True
                elif ('|-end|' in low and 'confusion' in low) or low.startswith('|switch|') or low.startswith('|faint|'): confused = False
        if confused:
            chance *= .67; why.append('confused (acts ~67%)')
        return chance, why

    @staticmethod
    def _replacement(obs, n, option):
        """Full data for a switch option's Pokémon. Options carry only the species; the server puts the
        rest (HP, types, stats) in observation.available_switches[slot]."""
        if isinstance(option.get('pokemon'), dict) and option['pokemon'].get('types'):
            return option['pokemon']
        key = lambda v: ''.join(ch for ch in str(v or '').lower() if ch.isalnum())
        want = key(option.get('species'))
        pools = obs.get('available_switches') or []
        pool = pools[n] if isinstance(pools, list) and 0 <= n < len(pools) and isinstance(pools[n], list) else \
            [p for sub in pools if isinstance(sub, list) for p in sub] if isinstance(pools, list) else []
        for p in pool:
            if isinstance(p, dict) and want and want in (key(p.get('species')), key(p.get('name'))):
                return p
        return None

    def _threat(self, mon, foes):
        """Worst damage (% of max HP) the active foes can do to this Pokémon this turn, from their fixed
        card sets: (best single hit, both foes focusing it, fastest foe's best hit lands before us)."""
        from agent.pokemon_scouting import foe_moves  # lazy: scouting imports this module
        best, total, first = 0.0, 0.0, 0.0
        for f in foes.values():
            # Opponents' attackers are trained (attack EVs, nature, boosting items): the untrained-stat
            # estimate put Great Tusk's Headlong Rush at ~80% of Iron Hands' HP; it was a one-hit KO.
            hits = [FOE_INVESTMENT * estimate_damage_pct(m, f, mon, m['spread'] and len(foes) > 1) for m in foe_moves(f)]
            top = max(hits or [0.0])
            best = max(best, top); total += top
            if not self._acts_before(mon, f): first = max(first, top)
        return best, total, first

    def _switch_value(self, me, replacement, foes):
        """Switching out a Pokémon that is about to be knocked out keeps it for later, if the incoming
        one can take the hit. Utility on the same scale as damage (a KO opportunity is worth ~45)."""
        if not foes or hp(replacement) <= 0: return -50, ['replacement has fainted']
        now_best, now_total, now_first = self._threat(me, foes)
        in_best, in_total, _ = self._threat(replacement, foes)
        h_me, h_in = hp(me), hp(replacement)
        # Chance the active is knocked out if it stays (rough: one foe alone, or both focusing it).
        p_ko = .85 if now_best >= h_me else .5 if now_total >= h_me else .15 if now_total >= .7 * h_me else 0.
        # If it moves first anyway it still gets its attack off before fainting: staying is worth more.
        if p_ko and now_first < h_me: p_ko *= .5
        survives = in_best < h_in
        notes = []
        value = 0.
        if p_ko:
            value += 55 * p_ko * (1 if survives else .3)
            notes.append(f"{me.get('species')} at {h_me:.0f}% likely KO'd this turn (~{p_ko:.0%}, foes hit up to ~{now_best:.0f}%)")
        # Taking the hit on the way in is the price; a resisting, healthy switch-in pays less.
        value -= .5 * min(in_best, h_in) + (25 if not survives else 0)
        notes.append(f"{replacement.get('species')} ({h_in:.0f}% HP) takes up to ~{in_best:.0f}% coming in"
                     + ("" if survives else " and may faint"))
        # A healthy active with no threat should stay in: switching loses a turn of damage.
        if not p_ko: value -= 10
        return round(value, 1), notes

    def _candidates(self,slot,obs,index,foes):
        n=slot.get('slot',index); me=slot.get('active') or {}; species=me.get('species')
        available=obs.get('available_moves') or []
        moves={m.get('id'):m for m in (available[n] or []) if isinstance(m,dict)} if isinstance(available,list) and 0<=n<len(available) else {}
        acts, why = self._acting_chance(me, obs)
        # A Pokémon that faster foes can knock out before it moves will usually not get its attack off;
        # without this, a dying slow attacker's move still counted in full and switching never ranked.
        _, _, hit_first = self._threat(me, foes) if foes else (0, 0, 0)
        faint_first = hit_first >= hp(me) > 0
        # A foe that has just come in with Fake Out will usually flinch one of our two slots (turn 1 of a
        # test game: Incineroar's Fake Out stopped Archaludon while the plan counted its attack in full).
        # Ghost types are immune; Protect (priority +4) goes first and blocks it.
        from agent.pokemon_scouting import CARD_MOVES
        key=lambda v:''.join(ch for ch in str(v or '').lower() if ch.isalnum())
        foe_fakeout = 'GHOST' not in [str(t).upper() for t in me.get('types') or []] and any(
            'fakeout' in CARD_MOVES.get(key(f.get('species')), []) and self.foe_turns.get(f.get('species'),0)==0
            for f in foes.values())
        result=[]
        for i,o in enumerate(slot.get('options') or []):
            mid=o.get('move_id'); kind=o.get('type'); info={**moves.get(mid,{}),**o}
            targets=o.get('targets') or [None]
            for t in targets:
                c={'option':i,'target':t,'kind':kind,'move':mid,'species':o.get('species'),'actor':me,'info':info,'hits':{},'accuracy':accuracy_fraction(info.get('accuracy'))*(acts if kind=='move' else 1.),'utility':0.,'notes':list(why) if kind=='move' else []}
                if kind=='move':
                    prio=info.get('priority',PRIORITY.get(mid,0))
                    if faint_first and not (isinstance(prio,(int,float)) and prio>0):
                        c['accuracy']*=.35; c['notes'].append(f'faster foes can likely knock it out first (~{hit_first:.0f}% vs {hp(me):.0f}% HP)')
                    if foe_fakeout and not (isinstance(prio,(int,float)) and prio>3):
                        c['accuracy']*=.6; c['notes'].append('a foe can Fake Out this turn: ~40% chance this slot flinches')
                    if mid in SELF_DROP:
                        c['utility']-=SELF_DROP[mid]; c['notes'].append('lowers its own stats')
                    cls=str(info.get('target','')).upper().replace('-','_'); spread=cls in SPREAD_TARGETS
                    c['ally_hit']=cls in HITS_ALLY_TOO
                    c['spread']=spread
                    if (info.get('base_power') or 0)>0 and str(info.get('category','')).upper()!='STATUS':
                        for k,f in foes.items():
                            if spread or k==t:
                                c['hits'][k]=damage(info,me,f,spread and len(foes)>1)
                                mult=effectiveness(info.get('move_type'),f.get('types'))
                                if 0<mult<1: c['notes'].append(f"resisted by {f.get('species')} (x{mult:g})")
                        if isinstance(t,int) and t<0 and mid not in ALLY_FRIENDLY_DAMAGING: c['utility']-=100
                    else: c['utility']+=3
                    if mid in FIRST_TURN_ONLY and self.turns_on_field.get(species,0)>0:
                        c['hits']={}; c['utility']-=100; c['notes'].append('likely fails: not first turn (estimated memory)')
                    elif mid=='fakeout': c['utility']+=12 if c['hits'].get(t,0)>0 else 0
                    if mid in SELF_GUARDS:
                        c['utility']+= 10 if hp(me)<40 else 4
                        if foe_fakeout: c['utility']+=4; c['notes'].append('Protect blocks the expected Fake Out')
                        # VGC basics: Protect the slot that is about to be knocked out (often double-targeted)
                        # while the partner attacks freely, and use Protect to burn turns of the opponent's Tailwind.
                        if faint_first:
                            c['utility']+=18; c['notes'].append('Protect: this slot would likely be knocked out before moving')
                            if getattr(self,'_theirs_tw',False) and not getattr(self,'_expected_tw',False):
                                c['utility']+=8; c['notes'].append('Protect also burns a turn of their Tailwind')
                        if self.last_move.get(species) in SELF_GUARDS: c['utility']-=18; c['notes'].append('consecutive protection risk')
                    if mid in PIVOT_MOVES:
                        # U-turn and friends switch the user OUT after hitting: chip damage for a lost
                        # position. In a test loss Landorus U-turned three turns running while Rock Slide
                        # into a Flying foe ranked just below it.
                        c['utility']-=15; c['notes'].append('switches this Pokémon out after hitting')
                    if mid in ('tailwind','trickroom') and (
                            (mid=='tailwind' and getattr(self,'_ours_tw',False)) or (mid=='trickroom' and getattr(self,'_trick_room',False))):
                        c['utility']-=25; c['notes'].append('already active')
                    if mid in ('tailwind','trickroom','icywind','electroweb','thunderwave'):
                        own=[speed(p)*(2 if getattr(self,'_ours_tw',False) else 1) for p in obs.get('active_pokemon') or [] if isinstance(p,dict)]
                        enemy=[speed(p)*(2 if getattr(self,'_theirs_tw',False) else 1) for p in foes.values()]
                        if own and enemy:
                            slower=sum(own)/len(own)<sum(enemy)/len(enemy)
                            if slower: c['utility']+=12
                        c['notes'].append('verify current speed-control effects before use')
                elif kind=='switch':
                    c['utility']=-3
                    replacement=self._replacement(obs,n,o)
                    if replacement:
                        c['replacement']=replacement
                        bonus,notes=self._switch_value(me,replacement,foes)
                        c['utility']+=bonus; c['notes']+=notes
                elif kind=='pass': c['utility']=-15
                result.append(c)
        return result

    def _joint(self, pair, foes):
        if len(pair)==2 and all(c['kind']=='switch' for c in pair) and pair[0]['species']==pair[1]['species']: return None
        score=sum(c['utility'] for c in pair); notes=[]; ko=0
        for t,f in foes.items():
            h=hp(f)
            if h<=0: continue
            # Enumerate independent hit/miss outcomes; no claim of exact damage rolls.
            attacks=[c for c in pair if c['hits'].get(t,0)>0]
            expected=0.; chance=0.; early=0.
            for hits in product((False,True),repeat=len(attacks)):
                prob=1.; total=0.; before=0.
                for c,hit in zip(attacks,hits):
                    a=c['accuracy']; prob*=a if hit else 1-a
                    if hit:
                        d=c['hits'][t]; total+=d
                        priority=c['info'].get('priority',PRIORITY.get(c['move'],0))
                        if isinstance(priority,(int,float)) and (priority>0 or (priority==0 and self._acts_before(c['actor'],f))): before+=d
                expected+=prob*min(h,total)
                chance+=prob*(total>=h*1.05)
                early+=prob*(before>=h*1.05)
            score+=expected+45*chance+12*early; ko+=chance
            # Remove their speed control first: a Prankster Tailwind setter keeps enabling its partners.
            if ''.join(ch for ch in str(f.get('species','')).lower() if ch.isalnum()) in PRANKSTER_TAILWIND:
                score+=10*chance
            if chance>.01: notes.append(f"{f.get('species')}: estimated KO opportunity {chance:.0%} (hit/miss model only)")
        for c in pair:
            # Life Orb: each damaging hit costs the user 10% of its max HP (a test-game Thundurus at 5%
            # knocked itself out this way).
            if c['hits'] and str(c['actor'].get('item','')).lower().replace(' ','') == 'lifeorb':
                score -= 10
                if hp(c['actor']) <= 10:
                    score -= 40; notes.append(f"{c['actor'].get('species')}: Life Orb recoil would likely knock it out")
        for i,c in enumerate(pair):
            if not c.get('ally_hit') or len(pair)!=2: continue
            partner=pair[1-i]; defender=partner.get('replacement') or partner['actor']
            if partner['kind']=='switch' and 'replacement' not in partner:
                score-=35; notes.append('spread attack into unknown switch-in'); continue
            d=damage(c['info'],c['actor'],defender,True)
            if partner['move'] in SELF_GUARDS and self.last_move.get(defender.get('species')) not in SELF_GUARDS: d*=.15
            score-=1.5*min(d,hp(defender))+ (65 if d>=hp(defender)>0 else 0)
            if d>0: notes.append(f'friendly-fire risk ~{d:.0f}% max HP')
        return round(score,2),notes,round(ko,2)

    def doubles_choice(self,action,state):
        obs=state.raw.get('observation'); obs=obs if isinstance(obs,dict) else {}
        self._update(state,obs)
        template=copy.deepcopy(action.input['action']); slots=template.get('slots') or []
        # Preserve starter schema, option indices and legality checks.
        choice=starter_pokemon.doubles_choice(action,state)
        # Speed modifiers on the field: Tailwind doubles a side's speed; Trick Room reverses the order.
        # A test loss: their Tailwind was up, yet plans still assumed we moved first ("KO 100%").
        self._ours_tw='TAILWIND' in (obs.get('side_conditions') or {})
        self._theirs_tw='TAILWIND' in (obs.get('opponent_side_conditions') or {})
        self._trick_room='TRICK_ROOM' in (obs.get('fields') or {})
        # Whimsicott and Tornadus (Prankster) set Tailwind with priority, before anyone else moves. Two test
        # losses opened exactly that way; expect it whenever one is active and their Tailwind isn't up yet.
        their_active={''.join(ch for ch in str(p.get('species','')).lower() if ch.isalnum())
                      for p in obs.get('opponent_active_pokemon') or [] if isinstance(p,dict) and hp(p)>0}
        self._expected_tw = not self._theirs_tw and bool(their_active & PRANKSTER_TAILWIND)
        if self._expected_tw:
            self._theirs_tw = True
        foes={i+1:p for i,p in enumerate(obs.get('opponent_active_pokemon') or []) if isinstance(p,dict) and hp(p)>0}
        candidates=[self._candidates(s,obs,i,foes) for i,s in enumerate(slots)]
        ranked=[]
        for pair in product(*candidates):
            assessment=self._joint(pair,foes)
            if assessment is None: continue
            score,notes,ko=assessment
            picks={f"slot_{s.get('slot',i)}":{'option':c['option'],'target':c['target']} for i,(s,c) in enumerate(zip(slots,pair))}
            ranked.append((score,picks,notes,ko))
        ranked.sort(key=lambda x:x[0],reverse=True)

        def describe(picks):
            # A readable line per plan, so the model need not translate option/target numbers itself.
            parts=[]
            for i,s in enumerate(slots):
                pick=picks.get(f"slot_{s.get('slot',i)}") or {}; opts=s.get('options') or []
                o=opts[pick['option']] if isinstance(pick.get('option'),int) and pick['option']<len(opts) else {}
                who=(s.get('active') or {}).get('species','?'); t=pick.get('target')
                if o.get('type')=='switch': parts.append(f"{who} switches to {o.get('species')}"); continue
                if o.get('type')=='pass': parts.append(f"{who} passes"); continue
                tgt=(f"-> OPPONENT {foes[t].get('species')}" if isinstance(t,int) and t>0 and t in foes else
                     "-> YOUR OWN SIDE" if isinstance(t,int) and t<0 else "(no target / spread)")
                parts.append(f"{who} {o.get('move_id')} {tgt}")
            return " + ".join(parts)

        choice.prompt['joint_rankings']=[{'plan':i+1,'plays':describe(p),'score':s,'choices':p,'notes':n,'estimated_KOs':k}
                                         for i,(s,p,n,k) in enumerate(ranked[:8])]
        choice.prompt['target_assessments']={f"slot_{s.get('slot',i)}":[{'option':c['option'],'target':c['target'],'move':c['move'],'damage_pct':{t:round(d,1) for t,d in c['hits'].items()},'accuracy':c['accuracy'],'notes':c['notes']} for c in candidates[i]] for i,s in enumerate(slots)}
        choice.prompt['instructions']=str(choice.prompt.get('instructions',''))+' Joint rankings are advisory, not win probabilities. All original legal options remain available. Check field effects, abilities, speed order, Protect, switch-ins and uncertain damage. Use the exact original option indices and targets. Prefer a robust winning joint plan over the highest raw score. To play a ranked plan exactly, set "plan" to its number (1-8); slot_0 and slot_1 are then ignored. Otherwise set plan to null and fill both slots yourself. Hand-typed targets caused wrong targets in test games, so prefer "plan" when you agree with one.'
        if getattr(self, '_expected_tw', False):
            choice.prompt['instructions'] += (' The opponent has a Prankster Tailwind user active (Whimsicott/Tornadus): '
                'expect Tailwind BEFORE anything else this turn, so their other Pokémon will outspeed yours. The KO '
                'estimates already assume it. Protect anything their attacks can knock out, or remove the Tailwind '
                'user if you can.')
        elif self._theirs_tw and not self._ours_tw:
            choice.prompt['instructions'] += (' The OPPONENT has Tailwind up: their Pokémon move before yours this turn '
                '(the KO estimates already account for it). Prefer plans that survive their attacks: Protect a Pokémon '
                'they can knock out, or hit with priority moves.')
        # "plan": pick a joint_rankings entry by number instead of retyping option/target numbers.
        choice.schema=copy.deepcopy(choice.schema)
        choice.schema['properties']['plan']={'type':['integer','null']}
        choice.schema['required']=list(choice.schema['required'])+['plan']
        build,fallback=choice.build,choice.fallback
        damaging={(i,j) for i,s in enumerate(slots) for j,o in enumerate(s.get('options') or [])
                  if o.get('type')=='move' and (o.get('base_power') or 0)>0 and str(o.get('category','')).upper()!='STATUS'
                  and o.get('move_id') not in ALLY_FRIENDLY_DAMAGING}
        def build_and_record(answer):
            answer=dict(answer)
            plan=answer.get('plan')
            if isinstance(plan,int) and not isinstance(plan,bool):
                if not 1<=plan<=min(8,len(ranked)):
                    raise InvalidChoice(f"plan must be null or a joint_rankings number 1-{min(8,len(ranked))}, got {plan}")
                answer={**answer,**ranked[plan-1][1]}
            for i,s in enumerate(slots):
                key=f"slot_{s.get('slot',i)}"; pick=answer.get(key)
                if not isinstance(pick,dict): continue
                idx=pick.get('option'); opts=s.get('options') or []
                if isinstance(idx,int) and not isinstance(idx,bool) and 0<=idx<len(opts):
                    ts=opts[idx].get('targets') or []
                    if len(ts)==1: answer[key]={**pick,'target':ts[0]}
            for i,s in enumerate(slots):
                pick=answer.get(f"slot_{s.get('slot',i)}")
                if isinstance(pick,dict) and (i,pick.get('option')) in damaging and isinstance(pick.get('target'),int) and pick['target']<0:
                    # Attacking our own side is never intended: in test games it knocked out our own Landorus.
                    raise InvalidChoice(f"slot_{s.get('slot',i)}: that attack is aimed at YOUR OWN side (target {pick['target']}). "
                                        "Aim it at an OPPONENT (1 or 2), or set plan to a joint_rankings number")
            payload=build(answer); self.record(payload,slots); return payload
        def best_fallback():
            for _,picks,_,_ in ranked:
                try: return build_and_record(picks)
                except InvalidChoice: continue
            payload=fallback(); self.record(payload,slots); return payload
        choice.build=build_and_record; choice.fallback=best_fallback
        return choice
