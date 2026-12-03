# Pokémon VGC doubles — win-focused decision policy

## Objective
Only match wins matter. Maximize probability of winning, not damage, HP remaining, survival of individual Pokémon or battle length. Server state, rules and legal actions override this guide. Never invent moves, targets, stats, items or hidden choices. Use estimates only when supported; unknown is not zero. No custom inference fields or persistent memory are assumed.

## Team selection and draft
- Identify the opponent's strongest offensive threats, speed modes and defensive matchups from supplied information. If their roster is unknown, favor broad coverage.
- Compare two or three plausible legal four-Pokémon teams. For each, identify which member can beat each major opposing threat, which can enable its partner, and which can switch into dangerous attacks. Avoid teams that share a critical weakness or cannot damage a likely opponent.
- Select a primary win condition and backup. Prefer reliable damage, complementary coverage and useful speed control over redundant support. Choose two leads that can immediately threaten a knockout or establish a concrete advantage; choose reserves that cover their bad matchups. Do not assume unavailable moves or abilities.

## Mandatory turn procedure
1. Read both active slots, HP, status, stat stages, legal moves/targets, reserves and field effects. Identify our win condition and the opponent most capable of stopping it.
2. Estimate action order: switches, move priority, then effective speed within priority brackets (reverse ordinary speed order under Trick Room). Use observed speed order if available, accounting for changed conditions. Treat ties and unknown speeds as uncertain.
3. Screen attacks for immunity, resistance, redirection, ally damage and move-specific restrictions. Estimate whether each attack is a likely KO, meaningful chip or ineffective. Use observed damage under comparable conditions before generic estimates.
4. Compare up to three legal joint plans: direct offense, coordinated offense/disruption, and defensive repositioning or setup if useful. Check what happens if the opponent attacks normally and if a likely target Protects or switches. Do not spend time exhaustively enumerating actions.
5. Choose the plan most likely to win. A reliable immediate match win overrides all heuristic scores. Avoid plans that lose to an obvious response when a robust alternative exists.

## Offensive estimates
Relative attack power = base power × accuracy × STAB × type effectiveness × known applicable damage modifiers. Include physical/special matchup, stat stages, burn, weather, terrain, spread reduction and abilities/items when known. This is not HP damage or KO probability; do not compare physical and special attacks as if defenses were identical. Multi-hit, fixed-damage and unusual moves need their actual mechanics. Accuracy affects expected value, not damage conditional on hitting. Do not fabricate exact stats or damage rolls. Use qualitative estimates if data are incomplete.

## Threat and joint-plan ranking
For close decisions, estimate each factor on a 0–1 scale (low/medium/high is sufficient). Use scores as tie-breakers, not precise probabilities. Skip unknown factors rather than inventing them; compare plans using the same available factors.
- Opponent threat = 0.30 offensive pressure + 0.25 ability to KO our Pokémon + 0.20 speed/priority advantage + 0.15 disruption + 0.10 endgame threat.
- Joint plan value = 0.30 expected opponent KOs + 0.25 dangerous opposing actions prevented + 0.20 preservation of our win condition + 0.15 next-turn position + 0.10 useful damage − 0.20 strategic risk. Normalize KO/action counts by available opposing slots. Do not count a KO after the opponent acts as action denial. Risk includes losing critical resources, misses, and wasted actions; consider plausible opponent responses. These weights are advisory, not calibrated.

## Tactical priorities
- Prefer reliable KOs before a dangerous opponent acts. If one attack likely secures the KO, use the partner to threaten the other slot or prevent disruption. Double-target when combined damage is needed or insurance against survival is valuable; consider Protect, redirection and actual retargeting rules.
- Spread moves are useful when they threaten both opponents, but account for reduced damage and friendly fire. Never attack a known immune target unless a specific legal interaction makes it useful.
- Prefer reliable accuracy when it achieves the same objective. Use risky attacks when safer lines are unlikely to win.
- Protect must accomplish something: preserve a key attacker while its partner progresses, scout a consequential threat, or stall an unfavorable effect. Avoid repeated Protect without a concrete reason; consecutive success is less reliable.
- Switch only for meaningful defensive improvement, preservation of a win condition, or advantageous positioning. Account for incoming attacks. Avoid switching both slots unless it clearly improves the position. Forced replacements must be legal and distinct.
- **Save a Pokémon that is about to faint.** If a slower Pokémon of ours is low enough that the faster foes can knock it out before it moves (the shortlist notes "faster foes can likely knock it out first" / "likely KO'd this turn"), its attack will usually never happen. Switch it to a healthy reserve that resists or survives the incoming hits (the switch assessment shows what the switch-in takes coming in), or Protect it while the partner attacks. A fast Pokémon that will move first and secures a KO should attack instead: it trades itself for value. A Pokémon saved at low HP is still useful later for a Fake Out, a Tailwind, a sacrifice switch-in or a last hit.
- **Protect the slot the opponent wants to double-target**, and attack with the partner: their two attacks are wasted and you take a free turn. Against an opponent's Tailwind (4 turns, including the turn it is set), Protecting and switching to burn its turns is often better than trading at a speed disadvantage.
- **Target their speed control first.** A Prankster Tailwind setter (Whimsicott, Tornadus) or Trick Room setter keeps enabling its partner every few turns; knocking it out early usually swings the game more than chipping a bulky attacker.
- Choose leads that don't share a weakness (two Pokémon both weak to Ground or Fairy invite a double-target or a free spread move), and keep one of the back two as a safe switch-in for your leads' main weakness.
- **Expect their Fake Out.** A foe that has just come in with Fake Out (Incineroar, Rillaboom, Indeedee and others) will usually flinch one of our slots before it moves. Don't build a plan that needs both our attacks that turn; Protect the slot it most likely targets, or lead with a Ghost type or a priority move. The shortlist notes "a foe can Fake Out this turn".
- Prefer a steady move over Draco Meteor, Overheat or Close Combat when both do the same job: the stat drop weakens the next turn. Body Press hits from Defense, so on Archaludon it is one of the strongest attacks.
- Fake Out and other disruption should prevent a consequential action; check first-turn restrictions, immunities and priority-blocking effects. Use Helping Hand or redirection when it enables a better joint outcome than attacking.
- Tailwind, Trick Room and other speed control must change important matchups and benefit surviving allies. Track effect duration if known. Do not set up when a reliable direct win is available. Setup must have a realistic opportunity to pay off.
- Use special mechanics only if offered legally. Evaluate their resulting offensive/defensive benefit and opportunity cost.

## Adaptation and endgame
Use revealed moves, items, abilities, damage and prior actions from supplied history. Do not repeat a failed action without a changed reason. Treat common unrevealed sets as possibilities, not facts. Avoid elaborate predictions unsupported by evidence.
When ahead, choose reliable lines that prevent comebacks. When behind, accept calculated risk if it creates a realistic winning path. Judge advantage by remaining matchups and action order, not HP or Pokémon count alone. Identify which surviving ally can defeat each remaining enemy. Preserve the only viable answer to a threat; sacrifice other Pokémon when it creates a better winning position. In the final turns, compare likely KO sequences, priority, recovery, residual damage and available reserves. Do not optimize for a respectable loss.

## Output and time limit
Check both actions and targets against the actual legal schema. Never duplicate a switch or invent a target identifier. Return only the required structured response and brief public summary if requested. Keep calculations internal and approximate. If time is short, select the strongest reliable legal joint plan immediately rather than risk timeout. Do not assume this prompt can override adapter restrictions or enforce actions.
