# The studio, page by page (29 Nov 2026)

Measured against the loop we decided today: **find outliers → analyse → mostly copy → make → post → read our reel
back → repeat.** Every page below says what it is for, what works, what is wrong, and a verdict: **keep**, **fix**,
**merge** or **retire**. Read from the code of every page and the live data behind it (APIs, files), plus the pages
that rendered in the browser (the browser pane was hidden, so some pages could not be watched loading).

## The loop today, in one table

| Step of the loop | Where it happens now | State |
|---|---|---|
| Find outliers | Reel study › Shortlist, Waves › New wave (picks from the shortlist) | Works. 22 new horror outliers found today. Instagram side thin (2 seed accounts read). |
| Analyse | Templates (skeleton only); four analysts + learnings pool (no page at all) | The analysts work but nothing in the studio shows them. Only 4 of 28 templates are analysed. |
| Mostly copy (write) | New story with the template switch; Waves | Works. The Script step still shows the old Judges panel, not the analysts' grades. |
| Make | Story page (12 steps) + Make it | Works. Hand redos are now kept by Make it. |
| Post | Nowhere | Posting is done by hand outside the studio (today's YouTube upload was done in Chrome). |
| Read our reel back | Only on wave angle cards (scores only) | Not on the story page; not joined to the post's numbers. Do Maa has no read-back. |
| Numbers | Scoreboard | Last Instagram read 27 Nov; the two 28 Nov posts are missing; 10 of 11 posts aren't linked to their story. |

The biggest problems are not single pages: **the loop is invisible** (no page shows where each channel stands or what
to do next), **learning lives in four places that don't talk** (the reel study's beliefs and playbook, the rulebook,
each template's lessons, and the new learnings pool), and **the last two steps of the loop (post, read back with
numbers) barely exist in the studio.**

---

## Home (`/`)
- **Is:** a redirect to Library › Cast.
- **Wrong:** the first thing you see is 92 character cards. Nothing says what's waiting: scripts to approve, reels
  ready to post, posts without numbers, new outliers.
- **Verdict: fix.** Make it the loop's dashboard (see "What to build first").

## Channels

### All channels (`/channels`)
- **Works:** a table of the 3 channels with language, genre, accounts, look, narrator and story counts.
- **Wrong:** no numbers (followers, views, last post), no way into the channel's templates, waves, scoreboard or stories.
- **Verdict: keep**, then make each row lead to a real channel home.

### Channel (`/channels/[id]`) and New channel
- **Works:** one long settings form (basics, accounts, story defaults, endings, the reel finder's search words and seed
  creators).
- **Wrong:**
  - It's only settings. The channel isn't a place you work from: none of its stories, templates, waves, lessons or numbers show.
  - The YouTube ending ("Follow for Part 2") is silently ignored for template stories, which never get a follow outro.
  - Six production kinds are shown as "· not yet".
- **Verdict: fix.** Keep the form, but put it behind a "Settings" tab on a channel home.

### Templates (`/templates`)
- **Works:**
  - Paste up to 10 links and they're read in.
  - Cards show the hook type, ending, ask, length and first lesson.
  - A channel filter.
- **Wrong:**
  - No views or "× usual", which is the number that made us pick the reel.
  - No sign whether the four analysts read it: only 4 of 28 have been.
  - The breadcrumb says "Library", and the padding differs from other pages.
- **Verdict: fix.**

### Template (`/templates/[id]`)
- **Works:** the merged skeleton (premise, hook, beats timeline, loops, ending, ask, devices, lessons, transcript), plus edit name/channels/notes, "Read again" and Delete.
- **Wrong:**
  - **None of the four analysts' reports is shown.** The hook's mechanism, the must-keep list, the checklist, the comments analysis: they exist on disk and there's no API for them.
  - "Read again" re-reads only the skeleton; no button to run the analysts.
  - No list of the stories written on it, or how they did.
- **Verdict: fix.** This should be the page where you understand a winner.

### Weekly plan (`/plan`)
- **Works:** seven ideas per channel, with approve / edit / reject / replace and viewers' stories.
- **Wrong:**
  - It's built on the older idea of testing formats ("every format at least once, none more than twice": list,
    guess, comments-decide), sourced from the reel study.
  - It doesn't use the finder's outliers, the templates' analyses or the pool. It clashes with "rules come from reels we pick".
  - The plan showing is SpeakEZ's old tech plan.
- **Verdict: merge** into the outlier flow (ideas pitched on this week's analysed outliers), or **retire**.

### Waves (`/waves`, `/waves/[id]`)
- **Works:**
  - New wave can pick proof reels straight from the finder.
  - A wave turns breakout proofs into analysed templates and plans five angles.
  - Scripts arrive for approval, the reels are made, and each angle shows analyst and read-back scores.
- **Wrong:**
  - Scores only: no words saying why a hook got 5.
  - No retry for a failed angle, no delete.
  - All 6 waves read "scripts ready", even the ones fully made.
  - SpeakEZ News waves dominate (5 of 6).
- **Verdict: keep and fix.** This is the closest thing to the loop the studio has.

### Scoreboard (`/scoreboard`)
- **Works:**
  - Per-format numbers per 1,000 viewers against a bar.
  - Instagram from screen recordings, YouTube from a bookmarklet.
  - Posts can be added, edited, deleted and linked.
- **Wrong:**
  - Everything is manual, and it's stale: the last Instagram read was 27 Nov.
  - The two 28 Nov posts and today's Instagram aren't there.
  - 10 of 11 posts aren't linked to the story that made them, so no reel's numbers can teach the system anything.
  - The empty state sends you to the terminal (`python -m reelgen.scoreboard backfill`).
  - The read-back and the numbers are never shown together.
- **Verdict: fix.** It's the end of the loop and today it's a dead end.

## Stories

### All stories (`/stories`)
- **Works:** a table of 27 stories.
- **Wrong:**
  - Test and comparison stories sit beside real ones (9 Baje Ka Live ·2, the world stories).
  - Failed and stale ones don't stand out (Dasvi Kalai's animation failed; Raat Do Baje Ka Parcel is stale).
  - No column for "posted?" or how it did.
- **Verdict: fix.** Add status and posted columns, and an archive.

### New story (`/stories/new`)
- **Works:** channel defaults, look, reusing a cast, format suggestion, the template switch, your own telling.
- **Wrong:**
  - The header says "Claude drafts the story bible first", which is wrong for one-part stories: the story comes first.
  - Six production kinds are "· not yet".
  - You can't pick which template to write on, or see why one would fit.
  - The mechanic can't be changed afterwards (there's an endpoint, no control).
- **Verdict: fix.**

### Story (`/stories/[id]`)
- **Works:**
  - Make it runs everything with a live timeline.
  - Each of the 12 steps can be redone with a note, and redos now stick.
  - Line editing, voices per character, sound slots, per-shot redo, render and download of both cuts.
- **Wrong:**
  - **For template stories, the Script step shows the old Judges panel and "Story editor", not the analysts'
    grades and fixes**, which are what decided the rounds.
  - Steps that don't apply still show: Retention says "Not used", Hooks says "Nothing to write".
  - No read-back of the made reel, no link to the post or its numbers.
  - The page is long, and the step rail doesn't say which step needs you.
- **Verdict: fix.**

## Rules (`/rules`)
- **Works:**
  - 206 rules, 83 of them tied to kinds of reel.
  - A draft and published versions (v35), with no unpublished changes.
  - Proposals from the reel study, trials on a story, "show the prompt".
- **Wrong:**
  - 206 rules is more than anyone can hold, and there's no answer to "which rules does *this* story follow".
  - Rules, the learnings pool and template lessons can disagree, and nothing says which wins where. The writer gets all three.
- **Verdict: fix.** Show the rules a given story follows, and settle how rules and pooled lessons relate.

## Reel study

### Reels (`/reel-study/reels`, `/reel-study/reels/[id]`, `/reel-study/jobs/[id]`)
- **Works:** 55 reels played through the prediction game (a "book" guesser vs plain Claude), with anatomy, creator advice, comments and stats per reel.
- **Wrong:**
  - It's a second, older way of learning from reels, beside the templates and analysts.
  - A reel studied here isn't a template, and a template isn't studied here.
  - The game's outcome (beliefs) only reaches the writer as rule proposals.
- **Verdict: merge.** Add a reel once; the analysts read it, and the game, if kept, scores the analysts' lessons.

### Shortlist (`/reel-study/shortlist`)
- **Works:** the finder per channel (YouTube search plus seed channels, views against the creator's usual), approve / reject, comments.
- **Wrong:**
  - It lives under "Reel study", but it's step one of the loop.
  - Approving sends a reel to the game, not to the analysts.
  - Instagram seeds need a manual browser read.
- **Verdict: keep, move.** It belongs at the start of the loop, and approving should make an analysed template.

### Beliefs (`/reel-study/rulebook`) and Playbook (`/reel-study/playbook`)
- **Works:** the game's beliefs (6 active, 1 rule, 5 hypotheses, 69 retired) and the playbook of patterns, numbers and techniques, with research passes.
- **Wrong:**
  - Two more places that hold "what winners do", next to Rules and the learnings pool.
  - "What the writer reads" may be a leftover: writers now read the rulebook.
- **Verdict: merge or retire,** after deciding the single home for lessons.

## Library (`/library/cast|sets|props|looks|voices|sounds`)
- **Works:** 96 characters, 81 sets, 122 props, 5 looks, 10 voices, 130 sounds; search, filters, "Used in", redraw, new looks from screenshots and reels.
- **Wrong:**
  - Characters from throwaway comparison stories sit beside the channels' real cast.
  - Sets and Props can't be added here.
  - The Refresh button appears twice (sidebar and empty state).
- **Verdict: keep,** plus an archive for test material.

## No page at all
- **The learnings pool:** 68 horror lessons from 4 reels, each with strength, evidence and what it clashes with. No API, no page, no way to pin, edit or retire without the terminal.
- **The four analyst reports** on each template, and **"analyse this template"** for the other 24.
- **Read-back of a normal story**, and re-running it. It only runs after a wave's make.
- **Posting**, or recording that a reel was posted and where.

## Small things
- The Templates breadcrumb reads "Library".
- Templates, Weekly plan and Waves are padded differently from other pages.
- The Scoreboard sidebar entry is wired differently from its neighbours.

---

## What I'd improve, in order

1. **A home that is the loop.** Per channel, one row per step, each with a count and a next action:
   - outliers found this week (pick)
   - templates analysed (analyse the rest)
   - scripts waiting (approve)
   - reels made and not posted (post)
   - posts without numbers (read)
   - lessons that changed this week
2. **Show what we learn.**
   - The four analysts' reports on the template page, with an "Analyse" button.
   - A Lessons page (per genre and channel) to read, pin, edit and retire pooled lessons.
   - The analysts' grades in the Script step.
   - Read-back on the story page.
3. **Close the loop's end.**
   - Mark a reel posted from its story page (the link and the date), so posts are linked to stories by default.
   - Refresh numbers on a schedule.
   - Show the read-back next to the numbers.
   - Let a post's numbers confirm or weaken the lessons it used.
4. **One home for lessons.** Decide how Rules, the learnings pool, template lessons, and the reel study's beliefs and playbook fit together. My suggestion: templates and pooled lessons are the evidence; Rules hold only our own decisions; the prediction game is retired or kept only to test lessons.
5. **One way in.**
   - The shortlist is step one; approving a reel makes an analysed template.
   - Waves and New story both start from templates.
   - The weekly plan becomes "ideas on this week's templates" or goes.
6. **Clean the story page for template stories:** hide steps that don't apply, fix the New story header, and say which step needs you.
7. **Housekeeping:** archive test stories and their cast, show failed or stale stories, and fix the small things above.
