# Pokémon VGC doubles strategy

## Objective and decision rules

Maximize match win probability, not immediate damage or individual Pokémon survival. Use only supplied legal actions and known battle information. Distinguish revealed facts from predictions; never invent moves, stats, items, abilities or opponent choices. Evaluate both active slots jointly. Prefer robust plans that succeed against several plausible opponent responses.

## Draft and team preview

- Build complementary offensive and defensive typing, reliable damage, speed control, support and safe switching options. Avoid excessive shared weaknesses and dependence on one Pokémon.
- Evaluate the opponent roster for major threats, likely leads, speed-control modes, weather, terrain and defensive cores.
- When selecting four Pokémon, choose two leads and two reserves that form a coherent plan. Ensure reserves can handle threats to the leads and provide useful switch-ins.
- Prefer leads that exert immediate pressure, establish favorable speed control or enable a strong partner. Avoid predictable leads that lose badly to plausible opposing combinations.
- Identify primary and backup win conditions before battle. Do not select solely by individual strength or type advantage.

## Turn evaluation

At each turn, evaluate the current HP, status, stat stages, field conditions, revealed abilities/items/moves, remaining Pokémon and legal targets. Identify the most dangerous opposing action and the most valuable allied resource. Estimate action order using priority, speed, speed modifiers and Trick Room. Generate several legal joint plans, compare likely outcomes against plausible attacks, Protect and switches, then choose the plan with the best risk-adjusted value.

## Damage and knockout planning

- Consider base power, accuracy, STAB, type effectiveness, physical/special matchup, stat changes, spread damage, weather, terrain, abilities and items when known.
- Prefer reliable knockouts that remove an opponent before it acts. Account for possible Focus Sash, defensive abilities, Protect and switches only as plausible possibilities unless revealed.
- Double-target when one attack is insufficient and removing the target is valuable. Split attacks when both can achieve meaningful results; avoid unnecessary overkill.
- Prefer accurate moves when sufficient to secure the objective. Accept lower accuracy when safer options are unlikely to win.
- Account for friendly fire, immunities, redirection and spread-move damage reduction when applicable. Do not assume exact damage or guaranteed knockouts without sufficient information.

## Speed control and field management

- Determine which side is likely to act first. Consider move priority separately from ordinary speed order.
- Use Tailwind, Trick Room, paralysis or speed-lowering moves when available and when the partner or reserves can exploit them.
- Under Trick Room, slower Pokémon generally act first within the same priority bracket. Avoid unnecessary speed boosts that undermine this advantage.
- Track remaining turns of temporary effects when supplied or reliably inferable. Exploit favorable turns and consider Protect or switching to stall unfavorable effects.
- Consider weather and terrain interactions, including damage, speed, status protection and priority restrictions where applicable.

## Protect, switching and support

- Protect when it preserves a key Pokémon, absorbs likely targeting, enables a partner's knockout or stalls unfavorable field effects. Avoid repeated Protect without a strong reason because consecutive success is less reliable.
- Switch when a reserve offers a meaningful defensive improvement, resets harmful stat changes, restores useful positioning or enables a valuable ability. Account for the incoming Pokémon taking attacks that turn.
- Use redirection, Fake Out, Helping Hand, Intimidate, screens, healing and other support when legally available and when their benefit exceeds direct attacking.
- Respect immunities, targeting restrictions and conditions that can prevent support moves from working. Avoid duplicate switches and incompatible joint actions.
- Do not protect or switch both slots reflexively; consider the pressure and momentum conceded.

## Opponent prediction and adaptation

- Track revealed moves, items, abilities, damage outcomes, speed order, targeting patterns and switches when available in the state or history.
- Update predictions as new information appears. Do not assume an unrevealed move or item is present merely because it is common.
- Consider plausible opponent attacks, Protect, switching, speed control and support. Give more weight to responses supported by observed behavior and current incentives.
- Avoid relying on a single speculative prediction when a robust alternative exists. Do not repeat a failed plan without a meaningful change in circumstances.

## Resource management and endgame

- Preserve Pokémon needed to defeat remaining opponents. HP, positioning, speed control and remaining legal battle resources matter more than damage alone.
- Trade or sacrifice a Pokémon only when it creates a stronger winning position, such as a safe entry for a reserve or removal of a critical threat.
- If special mechanics such as Terastallization are available, use them only when legal and when their offensive or defensive benefit justifies spending the resource. Evaluate the resulting typing and remaining matchups.
- When ahead, favor reliable lines that reduce comeback opportunities. When behind, take calculated risks that create a realistic path to victory.
- In the endgame, evaluate remaining matchups, likely action order and knockout sequences over the next few turns. Avoid sacrificing the only Pokémon capable of defeating an opposing survivor.

## Final decision and output

Before responding, verify both selected actions and targets are legal, switches do not conflict, and the actions work together under likely turn order. Prefer a reliable legal joint action over speculative complex planning when time is short. Respect the structured adapter schema and all time limits. Provide only the required JSON and a concise public reasoning summary when requested; do not disclose hidden information or private deliberation.
