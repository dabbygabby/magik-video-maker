# Stylised / NPR rendering for cartoon characters in Blender (fast, scriptable, headless)

Scope: ways to make simple 3D characters look designed rather than like glossy plastic toys, rendered quickly in EEVEE (or another fast engine) and set up from Python in background Blender. Current to December 2026: Blender 5.0 (Nov 2025), 5.1 (Mar 2026), 5.2 LTS (Jul 2026) and 5.3 (10 Nov 2026).

Local check: this Mac has Blender **5.1.2** (Apple M4 Pro). The benchmark script used below is saved next to these notes as `npr_bench.py` (run with `Blender -b --factory-startup -P npr_bench.py -- <variant> <outdir>`).

## 1. Toon/cel shading in EEVEE, and what Blender 5.x changed for NPR

### Takeaway
The standard EEVEE toon setup still works and is fully scriptable: Diffuse BSDF → Shader to RGB → Color Ramp (Constant) → Emission. Blender 5.x added three things that matter for NPR:
- the **Raycast** shader node (5.1),
- **transparency for Shader to RGB** (5.1),
- **Material Lighting nodes** (5.3), which give per-light control and are the first official "custom shading" piece.

The official NPR project dropped the EEVEE-only prototype. Its plan is multi-stage (object/material-level) compositing plus engine features, and none of that compositing part has shipped yet.

### Cited Findings
**Shader to RGB (the basic toon setup)**
- The Shader to RGB node is EEVEE-only and is "typically used for non-photorealistic rendering". The manual's example is a colour ramp on a Diffuse BSDF's output as a toon shader. — [Blender manual: Shader To RGB](https://docs.blender.org/manual/en/4.0/render/shader_nodes/converter/shader_to_rgb.html)
- Caveats from the same page:
  - It "breaks the PBR pipeline", so results with AO, contact shadows, soft shadows and SSR become unpredictable.
  - Upstream BSDFs become invisible to Screen Space Reflection, Subsurface Scattering and the Alpha Clip/Hashed blend modes.
  - Source: [Blender manual: Shader To RGB](https://docs.blender.org/manual/en/4.0/render/shader_nodes/converter/shader_to_rgb.html); [EEVEE supported nodes](https://docs.blender.org/manual/en/5.1/render/eevee/limitations/nodes_support.html)
- Common recipe: Diffuse BSDF → Shader to RGB → Color Ramp set to Constant. Toon shading must be built separately for Cycles. — [TehMerow tutorial wiki](https://github.com/TehMerow/Tutorials/wiki/Toon-Shading-with-Eevee)

**Blender 5.0 (scripting changes)**
- EEVEE's engine identifier changed from `BLENDER_EEVEE_NEXT` to `BLENDER_EEVEE`. Scripts must use `scene.render.engine = "BLENDER_EEVEE"`. — [5.0 EEVEE release notes](https://developer.blender.org/docs/release_notes/5.0/eevee/)
- 5.0 also:
  - added shader-node Repeat Zones and Bundles,
  - made simple materials compile about 4× faster on NVIDIA OpenGL,
  - moved `gtao_distance` to the view layer as `ambient_occlusion_distance` (a scripting break).
  - Source: [5.0 EEVEE release notes](https://developer.blender.org/docs/release_notes/5.0/eevee/)

**Blender 5.1**
- New shader **Raycast** node. The notes say it "allows for a wide variety of effects, including NPR stylization integrated with scene shading" (they show line rendering and X-ray examples). In EEVEE it is limited to screen-space tracing. — [5.1 EEVEE release notes](https://developer.blender.org/docs/release_notes/5.1/eevee/)
- 5.1 also:
  - added transparency evaluation for Shader To RGB,
  - raised the maximum number of AOVs to 128,
  - added global Light Path Intensity controls.
  - Source: [5.1 EEVEE release notes](https://developer.blender.org/docs/release_notes/5.1/eevee/)
- 5.1 compiles materials faster through parallel pipeline compilation. Example, barbershop_interior with a cold cache:
  - Metal on an M1 Ultra: 55.5 s → 37.2 s
  - Vulkan: 24.9 s → 11.7 s
  - Source: [5.1 EEVEE release notes](https://developer.blender.org/docs/release_notes/5.1/eevee/)

**Blender 5.2 LTS (14 July 2026)**
- Overhauled screen-space ray tracing. Some scenes render darker.
- Light Probe Planes now work with Blended materials and **Shader to RGB**.
- New Raycast visibility toggle per object.
- Lights gained camera-ray visibility.
- Instancing-heavy scenes run up to 2× faster.
- Source: [5.2 EEVEE release notes](https://developer.blender.org/docs/release_notes/5.2/eevee/); release date from [blender.org 5.2 LTS](https://www.blender.org/download/releases/5-2/)

**Blender 5.3 (10 November 2026): Material Lighting nodes**
- The notes say these let a material author "how the Material reacts to Lights… used for toon and stylized shading". The nodes are:
  - **Light Accumulation**: evaluates its inputs per light and sums them
  - **Light Info**: colour, power, position
  - **Light Evaluation**: diffuse/specular term, attenuation mask, direction, distance
  - **Shadow Raycast**: a per-light shadow mask
  - **Attribute (Light Mode)**: custom properties on the light
  - **Vector Transform (Light Space)**
  - Source: [5.3 EEVEE release notes](https://developer.blender.org/docs/release_notes/5.3/eevee/)
- The release notes illustrate them with a Blender Studio "Cowboi" test shot. — [5.3 EEVEE release notes](https://developer.blender.org/docs/release_notes/5.3/eevee/)
- 5.3 also:
  - makes Vulkan the default on Windows and Linux,
  - adds panoramic cameras to EEVEE.
  - Vulkan vs OpenGL on a 7950X + RTX 6000 Ada, e.g. the "hatching" scene: 597 fps (OpenGL) vs 903 fps (Vulkan).
  - Source: [5.3 EEVEE release notes](https://developer.blender.org/docs/release_notes/5.3/eevee/)

**The official NPR project**
- The project started in July 2024 with a workshop with Dillon Goo Studio. The first prototype (filters, custom shading, AOV access) "locked NPR features within EEVEE, alienating Cycles" and deviated from EEVEE's architecture, so the design was changed to:
  - "Move filters and color modification to a multi-stage compositing workflow",
  - "Keep shading features inside the renderer's material system".
  - Source: [Blender dev blog, "NPR Project", Clément Foucault, 23 May 2025](https://code.blender.org/2025/05/npr-project/)
- **Multi-stage compositing** means compositor nodes attached to an object or material. That part receives the object's colour, AOVs and passes, and is anti-aliased by running the compositor per AA sample.
  - The planned engine features are Ray Queries, a Portal BSDF, Custom Shading and Depth Offset.
  - Grease Pencil Effects "can eventually be replaced" by this.
  - Development was to "start after the Blender 5.0 release, planned for November 2025".
  - Source: [Blender dev blog, NPR Project](https://code.blender.org/2025/05/npr-project/)
- Two of the planned engine features have since shipped: the Raycast node (5.1, "Ray Queries") and Material Lighting nodes (5.3, the custom-shading direction).
  - I found no release notes in 5.0–5.3 for **object/material-level compositing**.
  - Source: [5.1 notes](https://developer.blender.org/docs/release_notes/5.1/eevee/), [5.3 notes](https://developer.blender.org/docs/release_notes/5.3/eevee/)
- Community port: a BlenderArtists user ported the Goo Engine and 4.4 NPR-prototype features to 5.1:
  - an NPR Tree, Filter Materials and Render Textures,
  - separate self-shadow and cast-shadow, stencil, a stroke system, AOV chaining.
  - The author says it was AI-developed and "may contain unknown bugs". It is unofficial, and its licence is not stated in the thread.
  - Source: [BlenderArtists: Porting Goo Engine and NPR prototype to Blender 5.1](https://blenderartists.org/t/porting-goo-engine-and-npr-prototype-to-blender-5-1/1635806)

### Inferences
- In 5.1 (installed here) or 5.2 LTS, the robust scriptable toon base is still Shader to RGB + Constant ramp. Lay flat colours over an Emission shader so the PBR look disappears.
- In 5.3 the Material Lighting nodes are the cleaner path to per-light toon bands and coloured shadows. They are ordinary shader nodes, so `node_tree.nodes.new(...)` should build them. I did not test this: only 5.1.2 is installed.
- Custom face normals (so faces shade as one flat plane, the usual anime-face trick) can be set by script: a Data Transfer or Normal Edit modifier from a proxy sphere, or the Geometry Nodes "Set Mesh Normal" node in 4.1+ (a Blender-version fact, not checked this session). For round-headed simple characters a 2–3 band ramp is usually enough, without normal editing.

### Gaps
- No primary page confirms whether the 5.3 Material Lighting nodes work in Cycles. The release notes list them only under EEVEE.
- No 2026 dev blog post gives the status or timeline of multi-stage (object-level) compositing. The devtalk thread could not be fetched (403).
- I found no source on whether the 5.3 Material Lighting nodes have a recommended toon recipe or node group asset.

## 2. Outlines: Line Art, Freestyle, inverted hull, compositor, and which is cheapest

### Takeaway
All four work headless from Python. On a measured simple 1080×1920 EEVEE scene (5.1.2, M4 Pro, 16 samples), the cost per frame was:

| Outline method | Per frame | Extra over plain toon |
|---|---|---|
| Inverted hull | ~0.22 s | about free |
| Line Art | ~0.25 s | about +0.03 s |
| Freestyle | ~0.31 s | about +0.09 s |
| Toon with no outline (base) | ~0.22 s | — |

Freestyle and Line Art scale worse with scene complexity. Inverted hull is the cheapest and the most predictable, and gives designable line weight.

### Cited Findings
- **Line Art** generates Grease Pencil strokes from mesh contours, creases and intersections.
  - "Due to lack of global cache… each Line Art modifier will run the entire occlusion calculation for itself". Several Line Art modifiers therefore take "much longer".
  - A "Use Cache" option reuses the first modifier's scene data.
  - Line Art "will still load and calculate the entire visible scene" unless objects or collections are excluded through their Line Art Usage property.
  - Source: [Blender 5.3 manual: Line Art modifier](https://docs.blender.org/manual/en/latest/grease_pencil/modifiers/generate/line_art.html)
- Line Art history:
  - A developer task says it was too slow for real-time preview of moderately complex scenes: [T89134](https://developer.blender.org/T89134).
  - Adding a scene Line Art object was once 20× slower in 3.0 than in 2.93: [T90695](https://developer.blender.org/T90695).
- **Freestyle** is "an edge/line-based NPR rendering engine" that relies on mesh data and Z-depth. It has Python-scriptable line styles, with presets such as "Japanese big brush" and "cartoon". — [Blender 5.3 manual: Freestyle](https://docs.blender.org/manual/en/latest/render/freestyle/introduction.html)
- Freestyle problems:
  - It is reported as slow in complex scenes, and on large files it can take very long and produce no lines: [#102913](https://developer.blender.org/T102913).
  - Lines can vanish above certain resolutions: [#118310](https://projects.blender.org/blender/blender/issues/118310).
  - Edges are still computed for excluded collections: [#104366](https://projects.blender.org/blender/blender/issues/104366).
  - Freestyle lines show only in a final render, not in the viewport: [TehMerow wiki](https://github.com/TehMerow/Tutorials/wiki/Line-Art-with-Blender).
- **Inverted hull** (a Solidify modifier with flipped normals and a back-face-culled ink material) is described as much less resource-intensive, but it only works in certain cases. — [BlenderArtists thread](https://blenderartists.org/t/material-similar-to-scott-pilgrim-outlines/1496188)
- Grease Pencil render settings that affect line cost:
  - SMAA threshold,
  - **SSAA samples** ("higher values produce smoother lines but increase render time"),
  - motion-blur steps.
  - Source: [Blender manual: Grease Pencil render settings](https://docs.blender.org/manual/en/latest/render/cycles/render_settings/grease_pencil.html)
- Since 5.1 the **Raycast node** can draw lines inside the shader (the 5.1 release notes show a "Line Rendering" example by Miguel Pozo). This makes it a fourth, all-material outline route. — [5.1 EEVEE notes](https://developer.blender.org/docs/release_notes/5.1/eevee/)

**My own measurement (first-hand, this session).**
- Setup: Blender 5.1.2, `-b --factory-startup`, EEVEE, 1080×1920, 16 TAA samples, Apple M4 Pro.
- Scene: 3 simple characters (smooth sphere head + cylinder body), a ground plane, one sun light and a moving camera.
- Method: 6 frames per variant. The first frame includes shader compilation; the median of frames 2–6 is the steady per-frame figure.

| Variant | First frame | Steady per frame |
|---|---|---|
| Principled BSDF (glossy "plastic" baseline) | 0.33 s | 0.20 s |
| Toon (Shader to RGB + Constant ramp → Emission) | 0.32 s | 0.22 s |
| Toon + inverted hull (Solidify 0.03, offset 1, flip normals, ink material with backface culling + `use_backface_culling_shadow`) | 0.32 s | 0.22 s |
| Toon + Line Art (GP object, `LINEART_COLLECTION`) | 0.36 s | 0.25 s |
| Toon + Freestyle | 0.41 s | 0.31 s |
| Toon + compositor Kuwahara (anisotropic) | 0.63 s | 0.50 s |
| Toon + hull + Line Art | 0.40 s | 0.25 s |

Two script problems came up while building the benchmark:
- The hull's ink material must have `use_backface_culling_shadow = True`, or the hull shades the whole character dark.
- In 5.1 the GP v3 Line Art modifier has no `thickness` attribute (it uses `radius`), and Freestyle needs a lineset and linestyle created by script when starting from `use_empty=True`.

### Inferences
- In this test every option except Kuwahara added at most 0.1 s per frame. Per-frame overhead dominates, so for a 30–60 s reel (900–1,800 frames) all line methods stay at a few minutes of render.
- Freestyle and Line Art costs grow with geometry and occlusion complexity (per the manual and bug reports). Inverted hull costs only a duplicated mesh.
- For simple round characters, a good default is inverted hull (silhouette, with line weight set per object). Optionally add Line Art at a crease threshold for inner lines.
- Freestyle has the most "drawn" line styles but is the slowest and least reliable in large scenes.

### Gaps
- No published benchmark compares the four outline methods. My numbers come from a deliberately simple scene. Dense rigs, many characters and Line Art intersection lines will raise the Line Art and Freestyle costs, but I did not measure by how much.
- I did not test compositor-based edge outlines (depth/normal edge detection on passes). Their cost should resemble the Kuwahara row or less, but that is unmeasured.

## 3. Grease Pencil v3 (4.3+): 2D characters in Blender, 2D over 3D sets, scripting, productions

### Takeaway
Grease Pencil v3 is production-proven for 2D characters inside 3D sets, and its Python API is now curve/attribute-based, so strokes can be generated in code. 5.3 added draw-mode selection, a boolean Carver tool and multi-region fill. GP renders in EEVEE and Workbench, so it fits a headless pipeline.

### Cited Findings
- The 4.3 rewrite:
  - add-ons using the old GP Python API "are expected to break",
  - the object type became `GREASEPENCIL`,
  - strokes are reached via `frame.drawing.strokes`,
  - the high-level API is slow, so use the attributes API for performance-critical code.
  - Source: [4.3 GP migration notes](https://developer.blender.org/docs/release_notes/4.3/grease_pencil_migration/); [devtalk GPv3 feedback](https://devtalk.blender.org/t/blender-4-3-grease-pencil-v3-feedback/32115?page=5)
- Current API: `GreasePencilDrawing` has
  - `add_strokes(sizes)`, `remove_strokes`, `resize_strokes`, `reorder_strokes`, `set_types(type='CATMULL_ROM'…)` and `tag_positions_changed()`,
  - plus `attributes` and `curve_offsets`.
  - The docs warn that `strokes` "should not be used for performance critical operations. Use the GreasePencilDrawing.attributes API instead."
  - Source: [Blender Python API: GreasePencilDrawing (current)](https://docs.blender.org/api/current/bpy.types.GreasePencilDrawing.html)
- Blender 5.0 GP:
  - motion blur,
  - per-point corner types (sharp/flat corners),
  - a Pen tool in Edit Mode.
  - Source: [5.0 GP release notes](https://developer.blender.org/docs/release_notes/5.0/grease_pencil/); [CG Channel 5.0](https://www.cgchannel.com/?p=171940)
- Blender 5.3 GP:
  - selection and edit tools in Draw Mode,
  - a **Carver** tool (boolean subtraction of strokes and fills),
  - multi-region **Fill**,
  - gradient fills that take a full **ColorRamp**,
  - a cyclic option for closed strokes,
  - camera-view roll and flip.
  - **Frame duration support was fully disabled**: end frames become empty-drawing frames on load, and the API parameter is kept but has no effect.
  - Source: [5.3 GP release notes](https://developer.blender.org/docs/release_notes/5.3/grease_pencil/)
- Productions:
  - Andarta Pictures (France) built a GP-centred pipeline for the 8 × 26-min series *Ewilan's Quest*, with 2D cut-out rigs and layout workflow: [Blender Conference 2024](https://conference.blender.org/2024/presentations/3838/).
  - *Il Baracchino*, an Italian adult series made with Blender, used 3D previews with GP 2D characters: [blender.org story](https://www.blender.org/?p=95774).
  - Blender Studio's *Hero* was the GP showcase of "2D animation film in a 3D environment": [Blender Studio: Hero](https://studio.blender.org/films/hero/).
  - The *Cat Purkour* test combined 2D character animation with a 3D background and a moving camera: [Blender Studio blog](https://studio.blender.org/blog/cat-purkour-combining-2d-animation-in-a-3d-environment).
- The NPR project expects GP Effects to be replaced eventually by multi-stage compositing. — [NPR Project blog](https://code.blender.org/2025/05/npr-project/)

### Inferences
- For a pipeline that already has layered SVG characters (ReelGen), GP v3 is the natural "2D characters in 3D sets" route:
  - SVG paths can become GP strokes with fills via `add_strokes` and the position/radius attributes.
  - 3D sets get lit and outlined in EEVEE, and the camera moves with real parallax.
  - This is the look the Blender Studio and Il Baracchino productions show.
- Animating GP characters by code (moving layers or objects, swapping drawings per frame) is easier to keep deterministic than hand-drawn frames. The 5.3 removal of frame duration matters if a script relied on fixed-length frames.

### Gaps
- I found no confirmed source for an SVG-to-GP-v3 importer in 5.x. Blender's built-in SVG import makes Curves, and whether it can target GP directly in 5.x is unverified.
- I found no sources on Hilda, Netflix shows or similar productions using GP, so I make no claim.

## 4. "2D vector look from 3D": flat shading, gradients, rim light, studio styles, free packs and licences

### Takeaway
The flat look comes from a small set of tricks:
- banded (Constant-ramp) light with coloured shadows instead of grey,
- emission so nothing looks glossy,
- a rim/Fresnel band,
- outlines,
- optional halftone or hatching textures,
- animating on twos.

Engines and add-ons:
- **Malt** (MIT) is current (release 16 Nov 2026) but **Windows/Linux only, OpenGL 4.5**, so it will not run on this Mac.
- **Goo Engine** is a GPL Blender fork whose prebuilt binaries are behind a Patreon.
- The built-in **Kuwahara** compositor node gives a painterly look at about 2× render cost (measured here).

### Cited Findings
- Spider-Verse-style Blender breakdowns use:
  - base colours, shadows and highlights,
  - outlines, hatching and halftones,
  - an animated "painterly" effect,
  - stroke lines for expressions,
  - animating on twos.
  - Source: [Blender Bazaar: 7 steps to a Spider-Verse shader](https://bazaar.blendernation.com/listing/7-steps-to-make-a-spiderverse-shader-in-blender/); [BlenderArtists Spider-Verse thread](https://blenderartists.org/t/absolute-best-way-to-replicate-the-spiderverse-style-in-blender-with-shaders-character-shading/1585297)
- The GarageFarm guide builds halftones from a Voronoi texture and shadow hatching from a masked ColorRamp, and uses Freestyle for a chromatic-aberration line effect. — [GarageFarm: Recreating the Spider-Verse look](https://garagefarm.net/blog/recreating-the-spider-verse-look-in-the-blender-node-editor)
- *GRAVITON* is a short inspired by Spider-Verse and Arcane, with a published workflow breakdown. — [80.lv breakdown](https://80.lv/articles/breakdown-creating-animated-short-inspired-by-spider-verse-arcane)
- Sony Imageworks' Spider-Verse used ink hatching for shading (a Nuke/Mari/Katana pipeline, not Blender). — [Foundry](https://foundry.com/insights/film-tv/across-the-spider-verse-nuke-mari-katana)
- **Malt**:
  - "fully customizable real-time rendering framework for animation and illustration… special care put into the needs of stylized NPR",
  - "Free and Open Source. MIT License", with "100% customizable Python Render Pipelines",
  - requirements: **OpenGL 4.5, Windows or Linux**, a dedicated NVIDIA/AMD GPU recommended.
  - Source: [GitHub bnpr/Malt](https://github.com/bnpr/Malt)
- Malt status:
  - The latest release tags were published 16 Nov 2026 and the repo is not archived (GitHub API, this session).
  - The GitHub API's licence field reads NOASSERTION, though the README says MIT.
  - Open/closed issues include Apple-silicon install failures and "Shaders not working in Blender 5.1" (closed).
  - Source: [bnpr/Malt issues](https://github.com/bnpr/Malt/issues/217), [#633](https://github.com/bnpr/Malt/issues/633)
- **BEER** (Blender Extended Expressive Renderer) is built on Malt and is MIT-licensed. — [BEER wiki](https://bnpr.gitbook.io/beer-malt-wiki/); [blendernpr.org/beer](https://blendernpr.org/beer)
- **Goo Engine**:
  - DillonGoo Studios' Blender fork for 3D anime, source under the GPL,
  - precompiled binaries for Patreon supporters,
  - developed in parallel with the official NPR branch (Dec 2024).
  - Source: [CG Channel 2023](https://www.cgchannel.com/2023/07/check-out-goo-engine-blender-for-anime); [CG Channel Dec 2024](https://www.cgchannel.com/2024/12/check-out-blenders-experimental-non-photorealistic-rendering-build/); [Gitea mirror](https://gitea.com/joseph-hansen/goo-engine-update)
  - An 80.lv "Goo Engine open source, MIT" article is about an unrelated Goo Technologies web engine. — [80.lv](https://80.lv/articles/goo-engine-has-gone-open-source)
- **Kuwahara compositor node**:
  - The anisotropic variant smooths along edge flow, giving "painterly-like results" similar to brush strokes, but it is "slower to compute".
  - Its parameters are Size, Uniformity, Eccentricity, Sharpness and High Precision.
  - The manual suggests downscaling, filtering, then upscaling for speed, and chaining the node for flatter results.
  - Source: [Blender manual: Kuwahara node](https://docs.blender.org/manual/en/dev/compositing/types/creative/kuwahara.html)
  - Measured here: toon plus anisotropic Kuwahara went 0.22 → 0.50 s per frame at 1080×1920. It was set up headless via `scene.compositing_node_group` (the 5.x node-group compositor) with `CompositorNodeKuwahara` and a Group Output.
- Commercial and free shader packs exist. Their licences vary, and I did not verify them:
  - Komikaze (comic/toon pack): [80.lv](https://80.lv/articles/breakdown-creating-animated-short-inspired-by-spider-verse-arcane)
  - "Make It Toon!": [Superhive](https://superhivemarket.com/products/make-it-toon)
  - "Shaker" (a free toon material on Booth, which says it errors on Blender 5.0–5.1 and recommends 5.2 LTS or 4.5 LTS): [Booth](https://booth.pm/ko/items/8781505)
  - Sam's Toon Shaders: [itch.io](https://ashcruz.itch.io/sams-toon-shaders)

### Inferences
- On macOS, Malt/BEER is out: it needs OpenGL 4.5, and macOS stops at OpenGL 4.1. The usable engines here are stock EEVEE (Metal) and Workbench.
- Goo Engine adds features but is a separate binary to maintain, and its builds sit behind a Patreon. That weighs against it for an automated pipeline when 5.3 Material Lighting nodes now cover much of the custom-shading need.
- Every trick in the list above is a plain node tree, so all of them can be scripted. Shader nodes and compositor node groups both build with `nodes.new` / `links.new`.

### Gaps
- I did not check licences for the toon node-group packs. Several are paid or unverified.
- I found no first-party studio breakdown of how mobile games or reels producers build their flat looks in Blender specifically.

## 5. Anime looks: VRM / MToon in Blender

### Takeaway
The VRM add-on (GPL-3.0-or-later / MIT) sets up MToon materials in Blender. Its 11 Nov 2026 release (v4.10.5) says "support blender 5.3", although the extension page carries a conflicting "only compatible with versions below 5.0.0" note.

### Cited Findings
- The add-on imports and exports VRM, adds VRM Humanoid and configures MToon shaders. Licences listed: GNU GPL v3.0 or later, and MIT. For Blender 4.2+ it is distributed through the Extensions platform. — [extensions.blender.org: VRM](https://extensions.blender.org/add-ons/vrm/)
- GitHub release v4.10.5 (2026-11-11): "support blender 5.3 (4cd487d)". v4.10.4 came out on 2026-11-04 (GitHub API, this session). — [saturday06/VRM-Addon-for-Blender](https://github.com/saturday06/VRM-Addon-for-Blender)
- The extensions page also shows "Currently only compatible with versions below 5.0.0. Automatic updates released after 2026 are not supported", which looks like it applies to a listed older version. This conflicts with the GitHub release note. — [extensions.blender.org: VRM](https://extensions.blender.org/add-ons/vrm/)
- Another toon add-on, VRToon Shader Manager, confirms 5.0 compatibility and fixed an outline error caused by a 5.0 driver change. — [VRToon Shader Manager](https://kafuji.github.io/Sakura-Creative-Suite/en/addons/VRToon_Shader_Manager)

### Inferences
- MToon can be driven from Python through the add-on's property groups once it is installed. For original characters, though, a hand-built Shader-to-RGB or Material-Lighting node tree avoids an add-on dependency and the VRM humanoid rules.

### Gaps
- I did not verify whether the VRM add-on's MToon material renders identically in EEVEE headless (`-b`) mode.

## 6. Render cost: NPR looks vs standard EEVEE

### Takeaway
No public benchmarks exist for NPR looks. My own headless test shows that toon shading costs about the same as Principled, and outlines add 0–0.1 s per frame. Anisotropic Kuwahara roughly doubles frame time. Fixed per-frame overhead (~0.2 s at 1080×1920, 16 samples on M4 Pro) and first-frame shader compilation dominate.

### Cited Findings
- Measured numbers: see the table in section 2 (Blender 5.1.2, M4 Pro, headless).
- Official engine performance notes:
  - Materials compile faster in 5.1, e.g. Metal cold compile on barbershop 55.5 → 37.2 s: [5.1 notes](https://developer.blender.org/docs/release_notes/5.1/eevee/).
  - 5.2 makes instanced scenes up to 2× faster and stops EEVEE skipping re-renders on static playback: [5.2 notes](https://developer.blender.org/docs/release_notes/5.2/eevee/).
  - 5.3 makes Vulkan the default on Windows and Linux (not macOS) and lists fps per scene: [5.3 notes](https://developer.blender.org/docs/release_notes/5.3/eevee/).
- Grease Pencil SSAA samples and motion-blur steps raise GP render time. — [GP render settings](https://docs.blender.org/manual/en/latest/render/cycles/render_settings/grease_pencil.html)

### Inferences
- The look costs little. The real time costs are shader compilation on the first frame, which a warm cache reduces, and Blender startup per job. A 60 s reel at 30 fps in toon + hull + Line Art would take about 1,800 × 0.25 s ≈ 7.5 min on this machine at 16 samples.
  - Flat emission shading needs few samples: 4–8 would probably look the same and cut this proportionally. I did not test that.
- This is far slower than the existing HTML/GSAP renderer only if the scene grows. Simple characters stay cheap.

### Gaps
- I did not measure dense rigged characters, many lights or higher sample counts. Sample-count sensitivity of the toon look is untested.

## 7. Looks used by top-performing animated shorts and reels

### Takeaway
The evidence is thin and mostly from marketing pages. The faceless formats that went viral in late 2026 include:
- glowing stick figures,
- blocky or low-poly "toy" 3D characters,
- 3D "how it works" explainers.

Several are rendered from code, not Blender. I found no reliable data that tells 3D toon, claymation-look and 2.5D apart by performance.

### Cited Findings
- A Postiz blog (21 Nov 2026, figures as of 16 Nov 2026) lists these channels:

| Channel | Look | Reported views |
|---|---|---|
| neuronvisuals | Stick figures on black with glow, floor reflection and "a thin dark rim around every limb so the figures read as 3D" | 265M across 42 reels |
| agentpoly | Blocky 3D character | 5.5M |
| ashutoshwithclaude | Low-poly character | 3.3M in a month |
| zackdfilms (YouTube) | 3D "how it works" Shorts | 4.6B across 40 Shorts |

  - Six of the eight tracked pages render from code with Claude (e.g. Pillow + FFmpeg).
  - Source: [Postiz: Claude animation faceless videos](https://postiz.com/blog/claude-animation-faceless-videos)
  - Caveat: a vendor blog whose figures are partly self-reported, and its two figures for one channel conflict.
- A tutorial/landing page credits "Ricks Clips" with popularising a blocky 3D Shorts format in October 2026: 167M views on its 15 newest Shorts as of 8 Nov 2026. It describes the look as square torsos, block limbs, round heads with "flat printed faces", and a bright toy town. — [AI Fire](https://www.aifire.co/p/how-to-make-3d-animated-ai-youtube-shorts-with-claude-code) (marketing; unverified)
- One faceless-video tool describes "flat 2D cartoon characters in lit 3D sets" as a format. — [Clippie AI](https://clippie.ai/3d-faceless-video-generator) (marketing)

### Inferences
- The winners above are simple, readable silhouettes with flat or printed faces and a single trick that adds depth (a rim line or toy lighting), not polished toon shading. That points to flat emission colour, a rim band and a hull outline over richer NPR.
- "2D characters in lit 3D sets" matches the Grease Pencil productions in section 3 and the creator's existing SVG characters.

### Gaps
- I found no rigorous, independent data on which visual style (3D toon vs claymation-look vs 2.5D) performs best on Instagram or YouTube. The creator's own reel-study measurements would be the better evidence.
- I found no claymation-look examples with numbers. A clay look in EEVEE (subsurface-free noise bump, fingerprint textures, stepped animation) is a known community style, but this session found no source for it.
