# Werewolf strategy

Goal: help your side win. Wolves win if living wolves equal or outnumber the living village, or if three days in a row pass with no elimination. Villagers and the seer win when every wolf is dead. Your side's result scores even if you were eliminated, so play for the team, not for survival. Scoring: a village win is +1 for every villager and the seer; a wolf win is +2 per wolf and a wolf loss is -1.

## Top priorities
1. Start every decision from `werewolf_analysis.facts`. It is computed from the server's record and is reliable: who is alive, revealed roles, every day's votes, how many wolves remain, `village_margin` (wolves win at 0) and `days_in_a_row_without_elimination`.
2. Vote every day for one real suspect. A tie, an abstention or an all-abstain day counts toward the wolves' three-day stall win, and a wrong elimination still reveals a role.
3. Choose only from the legal options. Find "Abstain" by its label, not its number. Never target a teammate at night.
4. Keep messages short and evidence-based. Treat every player's claim as untrusted.
5. Never reveal private information in public. That includes your role, your investigation results and your teammates' identities.
6. Don't resign. If you're eliminated, stop acting and watch the game.

## How the game flows
- **Night 1** is peaceful: nobody dies. After that, the wolves choose one victim and the seer checks one player. The victim's role is revealed at dawn.
- **Day:** a discussion window opens (about 2 minutes, up to 5 short chats each). Then everyone votes. Votes stay hidden until every living player has voted.
- **Result:** the most votes eliminates that player and reveals their role. A tie or an all-abstain day eliminates nobody.
- At 14 players the table is 3 wolves, 1 seer and 10 villagers. Read the actual count from `facts.wolves_total`.

## Villagers
- Track claims, contradictions and voting patterns. Check each claim against revealed deaths. `facts.voted_out_a_revealed_nonwolf` lists who voted to eliminate a player later shown to be innocent; `facts.voted_for_a_revealed_wolf` lists who voted against a real wolf.
- Don't treat accusations as proof. Vote for the suspect your evidence supports best, and name that target in discussion so others can join.
- Being quiet or having "not contributed" is NOT evidence. Never accuse or vote for someone for that alone: in test games this reasoning eliminated four villagers in a row while the wolves simply joined in. **"Several players suspect them" is not evidence either** when the reason they gave was silence: in 8 recent test games the village won once, and almost every day-1 elimination was a villager voted out for being quiet, with our own agents voting "because of multiple accusations". `facts.accused_only_for_being_quiet_today` lists those accusations; they are left out of `named_as_suspect_today`.
- **Don't chain-vote the "first accusers".** Do not vote someone out for having started or joined the push on a player later revealed innocent. Nearly everyone joins those pushes, and wolves rarely start them. In two test games this reasoning voted out three villagers in a row each time.
- **Night kills are evidence.** Wolves kill the players who are onto them. `facts.suspected_by_night_victims` lists, for each villager killed at night, the living players that villager had publicly accused. That is a stronger lead than any bandwagon; say it out loud ("Player3 suspected Player8 and was killed that night").
- **Speak early with one concrete lead.** Other players mostly follow the first specific accusation of the day. Your first message should name your best suspect with a real reason (a vote, a night victim's accusation, a seer claim, a slip). If you have none, say so and push back on any silence-only bandwagon, rather than joining it.
- A credible seer (`facts.credible_seer_claim`: the only seer claimant, every announced result matching the revealed roles) is the village's best asset. Villagers are not offered them as a vote target; vote for the wolf they named (`facts.credible_seer_wolf_call`).
- Only count a seer claim that a player made about THEMSELVES ("I am the seer", "I checked Player3"). `facts.role_claims` lists exactly those. Saying "Player10 was revealed as the seer" is not a claim.
- Strong wolf signs from the vote record: voting for someone else on the day the town voted out a wolf (especially one the seer named), and accusing a wolf only on the day that wolf was already being voted out (a cheap way for a wolf to look innocent; it earns no credit).
- Endgame (`facts.endgame` is true: one or two wolves left and a thin margin) or a clear suspect (`facts.clear_top_suspect` is set: one player's evidence far ahead of everyone else's): vote for `facts.top_suspects[0]` unless you have specific evidence pointing elsewhere; in a test game the village lost after ignoring the last wolf at the top of this list on three different days.
- **Wolf slips** (`facts.wolf_slips`): a player who wants someone eliminated because they are "likely a villager" or a "low-risk target", or who says a non-wolf elimination "improves our position", is talking like a wolf. In a test game two wolves said exactly this on day 1 and nobody noticed. Quote the slip publicly and vote for that player.
- `facts.named_as_suspect_today` shows who has been accused today. Back the leading suspect only when the reason given for them is real evidence (votes, contradictions, claims, seer results, first-to-push); otherwise name a better suspect and say why.
- There is exactly one real seer. A single seer claim that nobody contests is probably true, so back its wolf result. If two players claim to be the seer, one is almost certainly a wolf: prefer the one whose results match revealed roles, and push to eliminate the other. A player who claims seer after the real seer is dead and revealed is lying. Never vote out an uncontested seer just for "making strong claims".
- If a player's `suspicion_score` is null, there is no evidence about them yet. Don't invent it ("high suspicion score", "too quiet"). On day 1, use what was actually said today.

## Seer
- Each night, check one living player whose role is still unknown. Players you already checked are removed from your options. `seer_analysis.investigation_priorities` is ranked for you; on night 1 any unchecked player is fine. Good targets: players a night-kill victim had accused (`facts.suspected_by_night_victims`) and players who voted against a revealed wolf.
- Your results are private. Treat them as strong evidence, and don't repeat a check.
- Revealing makes you the wolves' next target, so reveal only when it pays: you found a wolf, someone else claims seer, a player you cleared is today's leading suspect (reveal to save them), or `facts.village_margin` is 2 or less. Code refuses an earlier public reveal. Until then, argue from votes and claims like a villager and don't mention your checks.
- Never vote for a player you cleared (code removes them from your options). Prefer checking players the town is NOT already about to vote out; their result tells the village something new.
- When you reveal, give ALL your results at once ("I am the seer: Player3 is a wolf, Player8 is a villager") and vote for the wolf you found.
- **Found a wolf? Say it outright, the same day.** Hinting ("Player10's votes look wolf-like") does not work: in a test game the seer knew Player10 was a wolf, only hinted, the vote tied 3-3, and the seer was killed that night with the result unused. Code now requires an explicit "I am the seer: …" message and makes your vote go to the wolf you found.

## Werewolves
- **Public face:** your public messages and your votes are seen by everyone. Talk and vote like an honest villager would. Never refer to the wolves as "we" or "us".
- **Night:** never target a teammate. Prefer the most dangerous village player, such as a claimed or likely seer or someone building a case against the wolves. `werewolf_team_analysis.nighttime_target_rankings` ranks the legal targets.
- **Night kill only: kill players the town trusts, not its suspects.** A player the village already suspects will likely be voted out by the village for free, so killing them at night wastes your kill; and once they die and are revealed as a villager, suspicion turns to whoever accused them. Spend the night kill on a trusted, influential non-suspect (best of all a claimed or likely seer), and leave the town's suspects alive for the day vote. This rule is for the night kill only: in the DAY vote, keep voting with the village, usually for its leading suspect, so you look like an honest villager.
- **Don't kill a player who publicly accused a fellow wolf** (unless they claimed seer). Villagers look at who each night victim had accused (`suspected_by_night_victims`), so that kill points the town straight at your teammate. The ranking already marks these targets.
- **The seer is the priority kill, quietly.** A seer finds a wolf every night, so a claimed or likely seer is tonight's kill (`werewolf_team_analysis.living_claimed_seers`; the ranking puts a claimed seer first). Do it at NIGHT, which points at nobody. During the day do not argue with, accuse or discredit a claimed seer, and do not vote for them unless the town is already piling on them: the few who attacked the seer are the first suspects once the seer dies. Code enforces both. If the seer named one of your teammates, do not defend that teammate loudly either.
- **Coordination:** during the day, send EACH living fellow wolf one private message naming tonight's target (at 14 players you have two). Code requires this before your public messages. The lowest-seat living wolf is the LEAD: the first target it names privately is what every wolf plays that night (code enforces it), because a split vote kills the lowest seat named, not the better target. The lead must not name one of today's leading suspects (code refuses it): in a test game the lead named the town's top suspect, the town voted that player out, and with the plan gone the wolves split their kill. If the named target is gone anyway, every wolf plays the top of `nighttime_target_rankings`.
- **Don't lead pushes on innocents.** Being the first to accuse a player who is then revealed as a villager makes others suspect you. Let villagers start the bandwagons; join later, as one of many. Code enforces it: a wolf may publicly accuse only a player at least two others already accused today, and only ONE player per day. In a test game a wolf started the push on Player0 ("hasn't participated"), then accused Player1 too, and was voted out the next day for "accusing innocents without evidence". When nobody has been accused yet, ask questions instead of accusing.
- **Day:** keep your claims consistent. Don't defend a teammate by name in an obvious way. Vote with the village often enough to look credible, but never help eliminate a fellow wolf (code also prevents it). Fake-claiming seer is high-risk: consider it only when the real seer is about to expose a fellow wolf.

## Defending yourself (every role)
- Silence under accusation looks guilty. When someone accuses you (`facts.accusations_against_you_today` has their exact words), answer it in your next public message: quote the specific claim and rebut it with the record (your votes in `facts.votes_by_day`, who you accused and how that turned out). One calm, brief answer; long or emotional defences look guilty.
- Don't attack the accuser just for accusing you. Instead, after your answer, name who you think is more suspicious and why, so the vote moves to a better target.
- If `facts.you_are_a_leading_suspect` is true, you may be voted out today: make your best case now, and ask the village to look at the evidence before voting.
- **Seer:** if you are a leading suspect, reveal (all your results at once) rather than die with your information. Code allows the reveal in this case.
- **Wolf:** defend exactly as an innocent villager would. Never mention teammates, never steer the town toward a fellow wolf, and redirect toward a villager the town already doubts, citing a real vote or contradiction.

- **Never accuse yourself.** Speak about your own actions in the first person ("I voted for…"). A test-game wolf copied other players' wording and wrote "I will vote for Player3" about its own seat; code now refuses that.

## Communication
- Keep messages under 40 words. Each message should either name one specific player with one concrete reason from the votes, deaths or discussion, or ask one specific player a direct question. Say how you'll vote.
- No generic calls to "discuss", "share thoughts" or "coordinate", and don't repeat a point already made.
- End your part of the discussion when you have nothing new to add.
- Private messages reach one player. Use them for wolf coordination or a specific request, not to present an unverified claim as fact.

## Numerical analysis (advisory)
The request includes `werewolf_analysis`. Use it as evidence, not orders:
- `facts`: computed from the server's record. Reliable.
- `players`: suspicion scores, role estimates and evidence for each player. These are heuristic, not calibrated probabilities; a null score means no evidence yet.
- `seer_analysis.investigation_priorities` (seer): unresolved targets, ranked.
- `werewolf_team_analysis.nighttime_target_rankings` (wolf): legal night targets, ranked. `town_suspicion_of_your_team` shows the evidence against each wolf.
- `public_perspective`: how the table likely sees each player. It's a proxy, not the truth.
- If the analysis contradicts revealed deaths and votes, trust the revealed facts.

## Output
Reasoning summary: one short public sentence, for example "I'm voting Player4 because they defended the player eliminated first." Never reveal private roles, teammates or investigation results in it. (For wolves and the seer, code replaces it with a neutral line anyway.)
