## Context

Phases 1-5 (0030-0035) taught the picture from reference reels: angles, walks, props, the camera. The sound step
(0010, 0015, 0022) still worked from fixed numbers: one music bed at -24 dB under the voice, ducked 4 dB, a hit on every
turn and reveal line, the same fades for every reel. On Chalawa the reel study's own measure found the music under the
voice only 5% of the time: the bed was too quiet to hear. The creator chose, for phase 6: "measure the reference reel's
sound and match it with royalty-free sounds, and name the reel's track so I can add it from Instagram's library; never
copy their audio".

## Decision

**Where a reference comes from.** A story is matched to its look's own reels when the look was learnt from reels
(0029: `library/looks/<id>/sound_profile.json`, measured when the look is made, or the first time a story needs it);
else to the reel study's best reels of the story's format (same format required, then the same production and
language, then views; `match_study_reels`, 3). A look without reels and a format without measured study reels keep
today's sound step exactly. Nothing is tuned to one story: every number comes from the reels or from the rulebook.

**What is measured, locally** (`examples/reel-study/game/sound_design.py`, beside the study's `media.py`; YAMNet,
Silero VAD from faster-whisper, K-weighted loudness in numpy; no paid API). Per reel, saved as
`runs/<reel>/sound_design.json` (kept in git like media.json) or inside the look's profile:
- the voice's loudness, and the speech from the reel's words (study) or voice activity (look reels have no transcript);
- what plays under the voice (music, ambience, nothing), how loud it is between lines and under the voice (LU against
  the voice), how far it ducks while the voice speaks (read in the 40-110 Hz band, where a voice has almost no energy,
  with a confidence), its tempo and whether it has a steady beat, its mood and genre (YAMNet), its brightness and its
  level over each tenth of the reel;
- every hit (onsets and YAMNet's effect classes) with its kind (whoosh, impact, pop, ding, glitch, other), loudness
  against the voice, how far it stands out, and what it lands on: a picture cut, a new line, a pause, the hook, a turn,
  the payoff, a CTA, the start or the end; risers that lead into something, drops to silence and what follows them,
  silences;
- how it ends: a sting, a cut to silence, a fade, music running on after the voice, or the voice to the end.
Several reels are pooled into one profile (`reelgen/sound_profile.py`), weighted by length.

**Matching** (`reelgen/sound_match.py`, numbers in the rulebook's `sound.match-reference`):
- the mix levels: our bed between lines sits where theirs does, ducks as far, hits as loud (each kept inside the
  rulebook's range);
- the music bed: the plan prompt gets the measured bed in words (mood, genre, tempo or "no steady beat", ambience,
  their hit mix, the ending) and writes its Freesound queries from it; candidates are ranked by Freesound's own bpm,
  key, loop and category fields against the reference and the judge sees why; no bed when the reference has nothing
  under the voice;
- the hits: as many per 10 s as the reference, on its favourite places (the reveal first, then turns, cuts, new lines,
  the hook, a sting at the end), at least `match_hit_gap_min` apart; picture cuts and the end are new kinds of moment
  (`at: cut | end`) the plan types like lines; a riser ends on its moment when the reference's risers lead into beats;
- the bed moves: it follows the reference's level over the reel (`match_contour_max_db`), drops before the reveal when
  the reference's drops lead into hits, and stops dead after the last line when the reference cuts to silence (or
  fades as long as theirs);
- after the first mix, our mix is measured exactly like a reference reel (`sound_design.json` in the part) and levels
  further than `match_level_tolerance_lu` from the reference are corrected once (`match_correct_passes`).
Only licences we can publish are used (CC0 / CC BY with credits), as before; the reference's audio is only measured,
never put in our mix.

**Naming the track.** Instagram's media details (`fetch.py`) say whether a reel uses its own original audio or a
track from the music library, its title and artist, where in the song the reel starts, and whether others may use it;
when they are missing, the page's music attribution or yt-dlp's `track` is read. The Sound step shows "On Instagram,
add: <track> by <artist>" with the start time and a link to the reel, and offers "Leave out our music bed" so the two
don't play together. The track is never downloaded or put in our file. A reel with its own original audio is named as
such ("no library track to name").

**The Sound step shows** where the sound was learnt from (the reels, linked), what it set, the tracks to add, and per
part "Our mix next to the reference": bed level between lines and under the voice, ducking, tempo, mood, hits per 10 s,
hits on cuts and beats, hit loudness, the ending. The look page lists what its reels' sound sets.
`reelgen sound-profile --look <id> | --format <format>` prints a profile.

## Rejected

- Copying or remixing the reference's audio, or separating its stems: the creator ruled it out, and it isn't ours to
  publish.
- Asking a paid model to describe the sound: the measures are local and repeatable.
- Fixed per-genre presets ("horror = drone at -20"): they would overfit to today's stories; the reels decide.

## Consequences

- **Tested on two copies of Chalawa** (TheRedRiverr horror short; the originals untouched):
  - **Per kind.** Reference: the reel study's 3 best story reels (@dukaandidi 5.2M views, @plotshift.studios 589K,
    @guhmp4 7K). Their bed sits at −22 LU between lines, with 0.77 hits per 10 s, and they end on a sting, then
    silence. The step placed 5 hits: a whoosh, a ding, a riser building into a turn, an impact on the reveal, and an
    end sting. It dropped the bed 18 dB for 0.56 s before the reveal and stopped it 0.15 s after the last word. Our
    mix measured like theirs on hit loudness (−1 against 2 LU), hits on beats and the ending ("cuts to silence after a
    sting"). The bed read −16 against −22 LU after one correction, capped at 6 dB. What fills our pauses is the
    script's own long effects (a 5 s water drip), which the measure counts as bed, as it does on the reference.
  - **Per look.** Reference: the reel_link_test look's one reel (@plotshift.studios). It has a loud bed (−4 LU), 2.2
    hits per 10 s, 20% of them on cuts, and a 1.1 s fade. The step placed 14 hits, 5 of them on picture cuts. Our
    bed came out at −8 LU (the rulebook caps it at −6), and the fade matched.
  - **Track.** The kind reference named "Flower In A Hurricane (feat. Tame Impala, SZA, King Gizzard & the Lizard
    Wizard) [From GTAVI: Original Score]" by Justice, Tame Impala, SZA, King Gizzard & the Lizard Wizard, with the
    reel starting the song at 1:04. The other reels use their own original audio, and the step says so.
- **Before this**, Chalawa's own mix had music under the voice 5% of the time (the study's measure): the bed was too
  quiet to hear.
- **Checked on the 37 measured study reels:**
  - Voice-free pauses come from the words and VAD together. Without that, talking-head reels read an "ambience" at
    −4 LU, which is their own voice.
  - 5 of the 7 reels without music now read no bed or a bed quieter than −24 LU.
  - Drops are counted against the bed, not the voice: before, every pause between sentences counted as a drop.
  - Beat clarity separates the 5 music reels (3.46 and above) from the 7 without music (3.17 and below). The margin
    is thin and comes from only 12 reels.
- **Limits:**
  - Hits under the voice are hard to see in any mix, so both sides undercount them.
  - YAMNet hears a drone bed as ambience, not music, so the "what plays" row can disagree for a drone.
  - Our hits are peak-limited and may stay quieter than a loud reference.
  - The rulebook's ranges bound every level the reference sets.
- **Cost:** a reel is measured locally in about 1-15 s; a look's reels once, and study reels with
  `sound_design.py all`. The Sound step adds one correction mix and two measures, about 10-40 s a part. No paid API.
- **Next:** the creator's own reels as evidence, as in the rulebook's stage 5. The match rows could also become
  rulebook checks if they prove useful.
