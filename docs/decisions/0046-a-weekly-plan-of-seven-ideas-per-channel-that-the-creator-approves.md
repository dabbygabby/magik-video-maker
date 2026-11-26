## Context

The creator runs a daily format test on every channel (`docs/channels-and-sharing.md`). Starting a story by hand every
day doesn't scale, and the test only means something when each format gets enough reels. The creator decided that:
- once a week Claude proposes 7 ideas per channel;
- the creator approves or edits them;
- approved ideas become stories ready to make.

The ideas come from four sources:
- reel-study winners, retold as our own and never copied;
- the creator's sources;
- viewers' stories;
- web research.

## Decision

`reelgen/weekly_plan.py` and the prompt `prompts/plan_week.md` make one Claude call with web search per channel and
week.

**Its inputs:**
- the channel;
- up to 8 study reels of the channel's genre, by share rate;
- the newest unused transcripts in `input/`;
- viewers' stories the creator pasted in;
- every reel already made. That covers the channel's studio stories and the terminal series (`work/<story>/script.json`): their titles and loglines go on the do-not-repeat list, and their sources aren't offered again.

**The week's format slots** are data per genre:
- horror: story, folklore rules list, your-choice POV, spot it, comments decide;
- tech: story, "things I'd never do", guess or what-would-you-do, comments decide;
- any other genre: a generic mix.

Every format appears once, none more than twice, and the formats least used in earlier weeks come first.

**The prompt** carries the sharing psychology:
- people send for a reason: shared fear, a dare, "this is us", a protective rule, useful, "so you";
- no begging and no keyword votes;
- the question is asked the way a person would ask a friend.

**Each idea:** title, premise, format, mechanic, hook line, twist, end question, who it's sent to, source, a 120-500-word brief, and why it should be shared.

**Storage:** plans are kept in `library/channel_plans/<channel>/<monday>.json`, viewers' stories in `viewer_stories.json` beside them.

**Approving** an idea creates a story through `create_story` with the channel's defaults and the idea's format, mechanic and brief. Nothing is run.

**The studio:**
- the Weekly plan page (`/plan`), a tab per channel;
- "Make this week's plan" and Replace run as tasks;
- Approve, Edit and Reject on each idea;
- the week's format mix;
- a Viewers' stories panel.

## Checked

Real plans for the week of 23 Nov:
- **The Red Riverr's first plan** retold two posted series (Nainital Horror's three friends, Jungle Ki Awaaz's Mohit) and asked keyword votes ("Comment karo DELETE ya DEKHO"). Fixed by `made_before()` and a prompt line. The three affected ideas were replaced, giving new premises and natural questions.
- **SpeakEZ's plan:** seven everyday-AI ideas covering its four formats.

## Consequences

- Each week starts from a plan the creator approves.
- Still to come:
  - feeding viewers' comments back, via the comments-decide follow-up;
  - weighting next week's formats by the scoreboard's results, not just by how often each was used.
