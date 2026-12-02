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

    def record(self,payload,slots):
        if not isinstance(payload,dict): return
        for i,slot in enumerate(slots):
            s=(slot.get('active') or {}).get('species'); pick=payload.get(f"slot_{slot.get('slot',i)}") or {}
            if s: self.last_move[s]=pick.get('move_id') if pick.get('type')=='move' else None

    def _candidates(self,slot,obs,index,foes):
        n=slot.get('slot',index); me=slot.get('active') or {}; species=me.get('species')
        available=obs.get('available_moves') or []
        moves={m.get('id'):m for m in (available[n] or []) if isinstance(m,dict)} if isinstance(available,list) and 0<=n<len(available) else {}
        result=[]
        for i,o in enumerate(slot.get('options') or []):
            mid=o.get('move_id'); kind=o.get('type'); info={**moves.get(mid,{}),**o}
            targets=o.get('targets') or [None]
            for t in targets:
                c={'option':i,'target':t,'kind':kind,'move':mid,'species':o.get('species'),'actor':me,'info':info,'hits':{},'accuracy':accuracy_fraction(info.get('accuracy')),'utility':0.,'notes':[]}
                if kind=='move':
                    cls=str(info.get('target','')).upper().replace('-','_'); spread=cls in SPREAD_TARGETS
                    c['ally_hit']=cls in HITS_ALLY_TOO
                    if (info.get('base_power') or 0)>0 and str(info.get('category','')).upper()!='STATUS':
                        for k,f in foes.items():
                            if spread or k==t: c['hits'][k]=damage(info,me,f,spread and len(foes)>1)
                        if isinstance(t,int) and t<0 and mid not in ALLY_FRIENDLY_DAMAGING: c['utility']-=100
                    else: c['utility']+=3
                    if mid in FIRST_TURN_ONLY and self.turns_on_field.get(species,0)>0:
                        c['hits']={}; c['utility']-=100; c['notes'].append('likely fails: not first turn (estimated memory)')
                    elif mid=='fakeout': c['utility']+=12 if c['hits'].get(t,0)>0 else 0
                    if mid in SELF_GUARDS:
                        c['utility']+= 10 if hp(me)<40 else 4
                        if self.last_move.get(species) in SELF_GUARDS: c['utility']-=18; c['notes'].append('consecutive protection risk')
                    if mid in ('tailwind','trickroom','icywind','electroweb','thunderwave'):
                        own=[speed(p) for p in obs.get('active_pokemon') or [] if isinstance(p,dict)]
                        enemy=[speed(p) for p in foes.values()]
                        if own and enemy:
                            slower=sum(own)/len(own)<sum(enemy)/len(enemy)
                            if slower: c['utility']+=12
                        c['notes'].append('verify current speed-control effects before use')
                elif kind=='switch':
                    c['utility']=-3
                    # Use replacement metadata only when supplied; do not invent a roster.
                    replacement=o.get('pokemon') or o.get('details') or o
                    if isinstance(replacement,dict) and replacement.get('types'):
                        c['replacement']=replacement
                        def exposure(p):
                            return sum(max([effectiveness(t,p.get('types')) for t in f.get('types') or []] or [1]) for f in foes.values())
                        c['utility']+=10*(exposure(me)-exposure(replacement))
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
                        if isinstance(priority,(int,float)) and (priority>0 or (priority==0 and speed(c['actor'])>speed(f))): before+=d
                expected+=prob*min(h,total)
                chance+=prob*(total>=h*1.05)
                early+=prob*(before>=h*1.05)
            score+=expected+45*chance+12*early; ko+=chance
            if chance>.01: notes.append(f"{f.get('species')}: estimated KO opportunity {chance:.0%} (hit/miss model only)")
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
        choice.prompt['joint_rankings']=[{'score':s,'choices':p,'notes':n,'estimated_KOs':k} for s,p,n,k in ranked[:8]]
        choice.prompt['target_assessments']={f"slot_{s.get('slot',i)}":[{'option':c['option'],'target':c['target'],'move':c['move'],'damage_pct':{t:round(d,1) for t,d in c['hits'].items()},'accuracy':c['accuracy'],'notes':c['notes']} for c in candidates[i]] for i,s in enumerate(slots)}
        choice.prompt['instructions']=str(choice.prompt.get('instructions',''))+' Joint rankings are advisory, not win probabilities. All original legal options remain available. Check field effects, abilities, speed order, Protect, switch-ins and uncertain damage. Use the exact original option indices and targets. Prefer a robust winning joint plan over the highest raw score.'
        build,fallback=choice.build,choice.fallback
        def build_and_record(answer):
            answer=dict(answer)
            for i,s in enumerate(slots):
                key=f"slot_{s.get('slot',i)}"; pick=answer.get(key)
                if not isinstance(pick,dict): continue
                idx=pick.get('option'); opts=s.get('options') or []
                if isinstance(idx,int) and not isinstance(idx,bool) and 0<=idx<len(opts):
                    ts=opts[idx].get('targets') or []
                    if len(ts)==1: answer[key]={**pick,'target':ts[0]}
            payload=build(answer); self.record(payload,slots); return payload
        def best_fallback():
            for _,picks,_,_ in ranked:
                try: return build_and_record(picks)
                except InvalidChoice: continue
            payload=fallback(); self.record(payload,slots); return payload
        choice.build=build_and_record; choice.fallback=best_fallback
        return choice
