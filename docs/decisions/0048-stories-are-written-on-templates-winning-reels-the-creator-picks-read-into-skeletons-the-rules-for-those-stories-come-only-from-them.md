## Context

On 26 Nov 2026 the creator judged the latest TheRedRiverr script ("Aadhi Raat Ke 5 Pahadi Niyam") weak. It had passed every check: five folklore rules read out as a list, 112 s, and two spoken asks at the end. The creator then picked six reels that worked and asked for the rules to come from them. The six were Tower 11, the lonely dhaba, The missing girl, Laal Choodiyan, Naam Mat Lena and Granite Waves, from 44K to 4.6M likes (`reports/reel-breakdowns/six-horror-winners.md`).

Read frame by frame, the winners contradict our script, hook and ask rules:
- **They hook on a premise that raises one question,** not a summary of the event (`room.open-on-what-happened`). The one reel that opened on a summary did worst.
- **They open on the threat or the odd thing,** not a face close-up. `room.face-first` and the faces-in-the-first-20-s storyboard rules came from SpeakEZ tech data.
- **Their endings turn the hook and stop.**
- **They ask nothing, or show a send line as text after the end, or speak a yes/no vote that decides Part 2.** None puts a card at the twist. A spoken follow ask was the weakest.
- **They speak at about 2 words a second,** with fragments as beats. Our cap on fragments and our 2.55 words-a-second budget run against that.
- **None is a list of rules read out.** The weekly plan's forced "list" format gave us exactly that.

The animation rules hold up: the winners' animation is simpler than ours.

## Decision

1. **Templates.** A template is a winning reel read once into its skeleton (`reelgen/templates.py`, `prompts/template_read.md`, one Opus vision call over the transcript and 1 fps contact sheets). It records:
   - hook type and shape, the first picture, the want;
   - beats with times, roles and what's on screen;
   - open loops, climax, ending type, ask kind;
   - on-screen devices, humour;
   - measured pace, sentence length and fragment share;
   - why it works, and lessons.

   Templates live in `library/templates/<id>/` per channel. The creator adds reel links on the studio's Templates page or with `reelgen template add`.
2. **Stories on templates.** A writers'-room story whose channel has templates is written on them (`from_templates`, default on; `template` may force one). The stages work like this:
   - the model step ranks the channel's templates and gives three;
   - each take is the story poured into one skeleton, so picking a take picks its template;
   - the writer follows that skeleton beat by beat with an original world, characters and lines;
   - the judge compares the draft with the template's reel and lists anything copied;
   - direction gets the template's first picture and on-screen devices.

   The writer's checks follow the template:
   - its ask kind;
   - 3 openings in its hook shape;
   - a length from 0.6x to 1.4x the template's;
   - words at the template's measured pace;
   - no fragment cap;
   - a caption with a title hook;
   - no twist card or end question.
3. **Asks where the winners put them.** On a template part:
   - no black follow outro, no twist card, only the base platform cut;
   - a send line is a `send_after` card over the held last frame;
   - a vote is a split `vote` card (question, yes on green, no on red, COMMENT KARO), spoken only when the next part follows it;
   - the voice pads silence for the card's read time.
4. **Rules from the reels, not before them.** A new kind dimension `writer` (classic | room | template) lets rules be tied to stories on templates. Rulebook v24:
   - adds 11 `tpl.*` rules (source "Your picked reels"), each citing the six;
   - ties `room.face-first`, `storyboard.faces-and-motion`, `study.e08` and `storyboard.beat-reveal` to the other writers.
5. **The weekly plan** of a channel with templates pitches each idea on a named template (at most 2 a week each, at least 4 different) instead of forcing test formats. An approved idea becomes a story forced onto its template. A comment vote is allowed when the next part follows it.

Channels without templates (SpeakEZ today) are unchanged until the creator picks reels for them.

## Consequences

- The creator steers taste by choosing reels, not by editing rules. Adding a reel changes what every later story of that channel can be built on.
- The "test formats" of ADR 0046 no longer drive a template channel's week. The scoreboard compares the templates that stories were built on instead (each story records `room.template`).
- A text-only template (no voice) is kept but not offered to the writer: our reels are voiced.
- Copying is the main risk. The writer never sees the template's words, pictures or quotes; the judge sees them and must list copied lines and names, and a round with copied words doesn't pass. Retelling the template's events and twist in our own world is allowed: on 26 Nov 2026 the creator judged the first test's takes (each a close retelling of its reel) "fine".
