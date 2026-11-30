# Chatterbox voices

Recordings that Chatterbox clones for the `chatterbox:<name>` voices (decision 0055), listed in `voices.json`.

| Voice | Recording | Made from | Sample |
|---|---|---|---|
| `chatterbox:echo` | `echo.flac` (15 s) | Kokoro 0.9.4 voice `am_echo` (Apache-2.0) | `echo.sample.mp3` |
| `chatterbox:puck` | `puck.flac` (16 s) | Kokoro 0.9.4 voice `am_puck` (Apache-2.0) | `puck.sample.mp3` |
| `chatterbox:michael` | `michael.flac` (19 s) | Kokoro 0.9.4 voice `am_michael` (Apache-2.0) | `michael.sample.mp3` |

The recordings are synthetic, made with `tools/chatterbox/make_reference_kokoro.py` reading: "Some stories begin with
a knock at the door. This one began with silence. The kind of silence that settles over a small town at midnight, when
every porch light is off, and the only sound is the wind, moving through the old pines, like it's looking for
something it lost." (speed 0.92).

The samples are Chatterbox reading "My grandfather kept one rule in that house. Never open the cellar door after dark.
For forty years, nobody did. Then, on the night of his funeral, we heard knocking. From the inside." in each voice
(exaggeration 0.5, cfg_weight 0.3).
