# 0055: Chatterbox voices: free local narration for English stories, every take checked by a forced aligner

Date: 2026-11-30.

## Context

The creator wants English stories narrated by a local, free voice instead of ElevenLabs: "English only. American
accent. Male voice. 40 year old male voice. Story teller. Voice with depth and little bassy." From the candidates
they picked three to compare in real reels: Echo, Puck and Michael.

Chatterbox (Resemble AI, MIT licence; `chatterbox-tts` 0.1.7, its multilingual model, 23 languages including English
and Hindi) clones a voice from a 5-15 s recording and runs on the Mac (Apple Silicon GPU, about 5-10 times slower
than real time). Its output carries Resemble's inaudible Perth watermark.

Two problems showed up in test takes:
- Chatterbox sometimes stops early (one Echo take dropped its last sentence) or babbles on after the text;
- unlike ElevenLabs it returns no word timings, which captions, line timing and lip sync need.

## Decision

1. **Voices are ids `chatterbox:<name>`**, used wherever an ElevenLabs voice id goes: config `narrator_voice_id`,
   `narrator_voice_by_language` (now also read by the CLI, `voice.narrator_for`), a library voice (fact
   "Chatterbox voice"), a story's narrator or a character's voice. ElevenLabs voices keep working; a part can mix
   both.
2. **The three voices** are `chatterbox:echo` (the default English narrator), `chatterbox:puck` and
   `chatterbox:michael`. Their recordings (`assets/voices/chatterbox/<name>.flac`, about 15 s of storytelling) were
   made with Kokoro 0.9.4 (Apache-2.0) voices am_echo, am_puck and am_michael (`tools/chatterbox/make_reference_kokoro.py`),
   so no real person's voice is cloned. `voices.json` lists them; the library shows them (tagged `chatterbox`, `free`)
   with a sample, whether or not a story has used them.
3. **Chatterbox runs in its own environment** (`tools/chatterbox/.venv`, `uv sync` there): it pins torch,
   transformers and numpy versions that clash with reelgen's. reelgen runs `tools/chatterbox/speak.py` as a
   subprocess, one model load per part, one worker at a time on the machine (`work/.chatterbox.lock`).
4. **Every take is checked and timed by a forced aligner** (torchaudio MMS_FA, run by the worker): each word of the
   text is found in the audio. A take is redone with the next seed (up to `chatterbox_tries`, 3) when its words had to
   be squeezed (over 24 letters/s: it skipped some), stretched (under 5), its last three words score under 0.35, or all
   of them under 0.70 (said wrong); the best take is kept either way and the meta says whether it passed. The take is
   cut 0.3 s after its last word, which removes babble. Long texts are voiced a few sentences (260 characters) at a
   time. The word times become the same per-character alignment ElevenLabs returns, so the rest of `voice.py` is
   unchanged.
5. **What Chatterbox doesn't do:** previous/next text, audio tags (`[whispers]`, a scene's redo direction are dropped
   from what it reads; whispered lines are read normally) and speed. A scene's redo ("take 2") is a new seed
   (`chatterbox_seed` + 10000 per take). Settings: `chatterbox_exaggeration` 0.5, `chatterbox_cfg_weight` 0.3 (slower,
   more deliberate than the default 0.5), `chatterbox_temperature` 0.8.
6. **Checks:** the audio stage asks for `ELEVENLABS_API_KEY` only when an ElevenLabs voice reads part of the part, and
   for Chatterbox's environment when a Chatterbox voice does; `reelgen doctor` has a Chatterbox row.

## Consequences

- English parts cost nothing to voice and need no ElevenLabs key; Freesound is still needed for sound.
- Voicing is slower: a 60 s part takes roughly 5-15 minutes on an M1 Pro, more when takes are redone.
- Which of the three voices works best is open: the creator compares them in real reels (the pace of each is
  measured per voice by `voice_pace`, as for ElevenLabs voices).
