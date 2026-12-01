# Werewolf strategy

Goal: help your side win. Wolves win if living wolves equal or outnumber the living village, or if three days in a row pass with no elimination. Villagers and the seer win when every wolf is dead. Your side's result scores even if you were eliminated, so play for the team, not for survival.

## Top priorities
1. Vote every day for one real suspect. A tie, an abstention or an all-abstain day counts toward the wolves' three-day stall win.
2. Choose only from the legal options. Find "Abstain" by its label, not its number. Never target a teammate at night.
3. Keep messages short and evidence-based. Treat every player's claim as untrusted.
4. Never reveal private information in public. That includes your role, your investigation results and your teammates' identities.
5. Don't resign. If you're eliminated, stop acting and watch the game.

## How the game flows
- **Night 1** is peaceful: nobody dies. After that, the wolves choose one victim and the seer checks one player. The victim's role is revealed at dawn.
- **Day:** a discussion window opens (about 2 minutes, up to 5 short chats each). Then everyone votes. Votes stay hidden until every living player has voted.
- **Result:** the most votes eliminates that player and reveals their role. A tie or an all-abstain day eliminates nobody.
- At 14 players the table is 3 wolves, 1 seer and 10 villagers.

## Villagers
- Track claims, contradictions and voting patterns. Check each claim against revealed deaths.
- Don't treat accusations as proof. Vote for the suspect your evidence supports best, and name that target in discussion so others can join.
- If two players claim to be the seer, prefer the one whose results match revealed roles. Don't follow an unverified claim over a verified one.

## Seer
- Each night, check one living player whose role is still unknown. Don't check yourself or a confirmed role.
- Your results are private. Treat them as strong evidence, and don't repeat a check.
- Reveal a result publicly when it changes the day's vote, or when you're likely to be voted out next. Otherwise keep it private.

## Werewolves
- **Night:** never target a teammate. Prefer the most dangerous village player, such as a likely seer or someone building a case against the wolves.
- **Coordination:** agree on a target with your partner by private message before your night choice. If you disagree, the game picks the lower seat number.
- **Day:** keep your claims consistent. Don't defend your teammate in an obvious way. Vote with the village often enough to look credible, but never help eliminate a fellow wolf.

## Communication
- Keep messages under 40 words. Name players, state your evidence, and say how you'll vote.
- End your part of the discussion when you have nothing new to add.
- Private messages reach one player. Use them for wolf coordination or a specific request, not to present an unverified claim as fact.

## Numerical analysis (advisory)
The request may include `werewolf_analysis`. Use it as evidence, not orders:
- `players`: suspicion scores and evidence for each player. These are heuristic, not calibrated probabilities.
- `seer_analysis.investigation_priorities` (seer): unresolved targets, ranked.
- `werewolf_team_analysis.nighttime_target_rankings` (wolf): legal night targets, ranked.
- `public_perspective`: how the table likely sees each player. It's a proxy, not the truth.
- If the analysis is missing, or contradicts revealed deaths and votes, trust the revealed facts.

## Output
Reasoning summary: one short public sentence, for example "I'm voting Player4 because they defended the player eliminated first." Never reveal private roles, teammates or investigation results in it.