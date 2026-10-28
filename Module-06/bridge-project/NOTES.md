# Module 6 Bridge Project Notes

**a. Your fold.**
My fold prompt instructs the model to retain critical state: 1) the player's name, tone, and companion, 2) exact inventory, 3) NPC status (alive/dead), and 4) open/fulfilled promises, capping at ~120 words. My token budget is 1200. Without explicit instructions, the model tended to drop the inventory (like the amulet and feverleaf) in favor of narrative flavor, causing earlier quiz failures.
* Max prompt Night 1: 2,437
* Max prompt Night 2: 2,779
* Max prompt Night 3: 2,932 (Demonstrating the budget cap is working)

**b. Marra and Mirra.**
The line that keeps them apart is the identity check in `recall()`:
`hits = [h for h in hits if h["type"] != "npc" or mentions(query, h["subject"])]`
Without this check, the semantic similarity between "Marra" and "Mirra" would cause queries about Mirra's wellbeing to retrieve the fact that Marra died in the fire, leading the GM to incorrectly hallucinate that Mirra was dead.

**c. The retcon.**
* `7 rows deleted, 0 remaining; summary mentions it after re-fold: no; GM's next answer mentions it: no`
The hardest part to get to 'no' was the summary mention, because rewriting an existing summary requires a very explicit prompt directive to actively erase the dropped subject without discarding the rest of the established context. The order of checking is important because you must purge the long-term database first, then rewrite the short-term prompt summary, before the GM can generate a clean subsequent answer.