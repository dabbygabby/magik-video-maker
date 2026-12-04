# Character generators and avatar systems for an automated, headless Blender cartoon-reel pipeline (as of Dec 2026)

Scope: tools that can produce many varied, stylised human characters, compared on what they make, how far they can be stylised, licence for commercial Instagram/YouTube video, rig and face-rig readiness, and whether Blender Python can drive them with no GUI. Research done 4 Dec 2026. About 30 searches and fetches. Several official licence pages (Epic MetaHuman EULA, Reallusion licence page, Blender extensions pages) returned 403 or 404 or needed a login, so some licence points come from press coverage or vendor FAQs and are marked as such.

## 1. MPFB2 (MakeHuman Plugin for Blender): licence, stylisation, rigs, face rig and visemes, headless Python

### Takeaway
MPFB2 is the strongest free, code-drivable base. Its core assets are CC0, so the output is safe for commercial video. The code is GPLv3. It has a Python service API (`HumanService.create_human()`), Rigify support, and loadable viseme and ARKit-style face shape-key packs. Its weakness is appeal: it is a realistic MakeHuman body. Cartoon or Pixar proportions are not a built-in mode, and pushing it there would need extreme macro targets or custom targets.

### Cited Findings
- The MPFB FAQ answers "Can I sell models made with MPFB?" with: "All core assets (the base mesh, targets, skins…) are shared under CC0." If you use a third-party asset under a different licence, you must meet that licence's terms. — [MPFB FAQ: can I sell models](https://static.makehumancommunity.org/mpfb/faq/can_i_sell_models.html)
- Source code is GPLv3 and bundled assets are CC0, so output can be used commercially, including in closed-source games. MPFB 2 was covered as a release in March 2025. — [CG Channel, 11 Mar 2025](https://www.cgchannel.com/2025/03/check-out-open-source-blender-character-generation-plugin-mpfb-2); [Blender Extensions listing (GPL-3.0-or-later)](https://extensions.blender.org/add-ons/mpfb/)
- MPFB 2.x needs Blender 4.2 or later. The repo has about 825 stars, 1,207 commits, a `script_samples` folder and a developer technical reference. — [GitHub makehumancommunity/mpfb2](https://github.com/makehumancommunity/mpfb2)
- Python entry point, from the 2.0-alpha1 release notes: `from mpfb.services.humanservice import HumanService; basemesh_object = HumanService.create_human()`. — [MPFB 2.0-alpha1 release notes](https://static.makehumancommunity.org/mpfb/releases/release_20a1.html)
- Blender's own template for headless scripts is `blender --background --factory-startup --python script.py -- args`. GarmentCode generates avatars headless with the same pattern (`--background --python create_avatar.py`). — [Blender background_job.py template](https://projects.blender.org/archive/blender-archive/raw/commit/13ae75f545c5087bc6dbe44a64763e17ad65a44c/scripts/templates_py/background_job.py); [GarmentCode createAvatars.sh](https://huggingface.co/spaces/qbhf2/GarmentCode/blob/main/VirtualCaliper-BodyMeshExporter/createAvatars.sh)
- The docs have a "Rigging, posing and animating" section covering rig helpers, Rigify, saving and loading poses, and Mixamo. — [MPFB docs index](https://static.makehumancommunity.org/mpfb/docs.html)
- MPFB 2.0.15 added a "Face operations" panel with three shape-key packs:
  - `visemes01`: 22 Microsoft-style visemes.
  - `visemes02`: 15 Meta/Oculus-style visemes.
  - `faceunits01`: 54 ARKit face-unit keys. The standard ARKit set is 52, so this count is worth checking.

  "Load face shape keys" adds the chosen pack as zero-weight shape keys, and "Assign Lip Sync shape keys" maps all 15 slots of the separate Lip Sync add-on. MPFB does not map phonemes to visemes itself. — [MPFB 2.0.15 release notes](https://static.makehumancommunity.org/mpfb/releases/release_2015.html); [MPFB lip sync docs](https://static.makehumancommunity.org/mpfb/docs/lipsync.html)
- An earlier GitHub issue asked for native ARKit and Oculus viseme blendshapes, and the author pointed to the Faceit add-on as the way to make them. — [mpfb2 issue #302](https://github.com/makehumancommunity/mpfb2/issues/302)

### Inferences
- Of all the tools here, MPFB is the best fit for "an LLM picks parameters and code builds the character". Characters come from macro sliders (gender, age, muscle, weight, height, proportions, ethnicity) plus targets, all reachable through the service layer, with CC0 output.
- Stylisation is the weak point. Getting a Pixar or cartoon look probably needs custom CC0 or own-made targets: a bigger head, larger eyes, shorter limbs. MPFB's target system supports custom targets, but I did not confirm this in the docs. A toon or NPR shader on top would help the look.
- Because ARKit and viseme packs exist, an audio-to-viseme driver can be written in Python, for example a Rhubarb-style phoneme to viseme-key weight mapping.

### Gaps
- I could not confirm from official docs that `HumanService.create_human()` and the Rigify operators run cleanly under `blender --background`. I found no headless example. A short local test is needed.
- I found no MPFB documentation on cartoon or stylised proportions. The FAQ pages on stylised bodies did not load with content.
- The exact current MPFB version and release date (late 2026) were not shown on GitHub.

## 2. Other Blender add-ons and commercial creators

### Takeaway
Among commercial tools, Reallusion Character Creator 5 (with ActorMIXER and Headshot) has the most proven route to stylised caricature characters into Blender, with a strong face rig. It is a Windows GUI app with no headless Blender path, and its export licensing has layers. Human Generator has a real Python API, but it is realistic and paid, and reviewers call its face rig limited. MetaHuman's licence now allows any DCC or engine since 5.6, but its look is photoreal. Daz renders are fine to use, but exporting Genesis meshes to Blender is a grey area. Ready Player Me shut down on 31 Jan 2026. VRoid is anime-only and GUI-only, but VRM files script well in Blender.

### Cited Findings

**Human Generator Ultimate (HumGen3D, Blender add-on, paid)**
- It has a Python API from V4: `from HumGen3D import Human`; `Human.get_preset_options("male")`; `Human.from_preset(option)` (the same as the "Generate New Human" button); `Human.from_existing(obj)`; and a `BatchHumanGenerator` class. Methods take an optional `context` and fall back to `bpy.context`. The docs say the API is still in development. — [Human Generator API overview](https://publish.obsidian.md/human-generator/API/Overview); [API: Human](https://publish.obsidian.md/human-generator/API/Human)
- Pricing on Blender Market is $128 for commercial use and $68 for personal use, both royalty-free. Superhive lists the licence as GPL, which conflicts with this. Supported Blender versions are listed as 3.6–5.0 on Superhive and 3.4–4.2 on an older Blender Market listing. — [Superhive: Human Generator Ultimate](https://superhivemarket.com/products/humgen3d); [Blender Market FAQ](https://blendermarket.com/products/humgen3d/faq)
- A user review says it works with Rigify through a button in the pose panel. Another reviewer says "the facial rig is quite limited without manually adding new bones". — [Superhive ratings](https://superhivemarket.com/products/humgen3d/ratings?page=2) (review content summarised by search; specific page not verified)
- Its launch coverage says it automates hairstyles, outfits, expressions and poses. — [BlenderNation, Mar 2021](https://www.blendernation.com/2021/03/15/human-generator-for-blender-now-available/)

**CharMorph (open-source Blender add-on, successor to MB-Lab)**
- The code is GPLv3. Base-character licences vary: the MB-Lab-derived base is AGPL, the newer "Vitruvian" base is CC0, and others are CC-BY (for example "Antonia"). The project's own wording is that content "is subject to their original Authors". Version 0.4 came out in March 2025. — [CG Channel, 24 Mar 2025](https://www.cgchannel.com/2025/03/check-out-new-open-source-3d-character-generator-charmorph/); [Digital Production, 25 Mar 2025](https://digitalproduction.com/2025/03/25/charmorph-0-4-open-source-character-creation-evolves/); [CharMorph docs](https://charmorph-docs.readthedocs.io/en/main/)
- It is designed to be modular and "support any morphology". Its predecessor, MB-Lab, offered anime characters with its own cel shader. — [CharMorph docs: Custom Characters](https://charmorph-docs.readthedocs.io/en/main/Custom%20Characters.html); [Digital Production on MB-Lab, 2019](https://digitalproduction.com/2019/07/24/open-source-character-creation-mit-mb-lab/)

**"Procedural Character Collection" / Character Creator: Rigged Character Generator by ZEG (Superhive, paid, about Nov 2026)**
- One click makes a character with body, face, hair, clothes and gear in Realistic, Stylized, Cartoon, Anime, Chibi, Low Poly or Blocky styles, all on the same rig. The deform skeleton uses Mixamo bone names. A separate control rig adds IK/FK snapping, pole targets, stretch, and head and eye aim. The face rig has 52 ARKit shape keys, 24 face poses and 15 visemes. A "Surprise Me" button randomises the character. Prices: $29 personal, $58 commercial, $290 studio. The add-on is GPL. It needs Blender 4.2+ and is tested on 4.2, 4.5 and 5.2 LTS. It was published about one month before 4 Dec 2026. — [Superhive listing](https://superhivemarket.com/products/character-creator-rigged-character-generator-for-blender)
- The listing does not mention a Python API or batch mode. — same source

**Other stylised Blender character kits (vendor claims, unverified)**
- AutoCharacters (Danil Goe): stylised male and female characters, 100 body controls, a pose-ready rig, and 180 modular variants. Tested on Blender 3.6 to 5.2 LTS. — [Unreal forum post](https://forums.unrealengine.com/t/danil-goe-autocharacters-for-blender-male-female/2833586)
- GoE Lowpoly / Blocky Character Creator: modular parts with a random generator. — [Superhive](https://superhivemarket.com/products/goe-lowpoly-character-creator---94248-modular-characters--rigged-animated--blender-add-on)
- Lollipop Characters: a library of 18 stylised character rigs. It is a fixed cast, not a generator. — [Superhive](https://superhivemarket.com/products/lollipop-characters)
- Supporting add-ons: Toon Eyes Prep / Anime Toon Eyes (procedural toon eye rigs), and toon shaders such as Make It Toon! (needs Blender 5.3+), Anime Shader Studio, and RUIDO's $3 Stylized Outline Generator. — [BlenderNation on Toon Eye Prep](https://www.blendernation.com/2024/06/03/toon-eye-prep-procedural-eye-rigging-add-on/); [Make It Toon!](https://superhivemarket.com/products/make-it-toon); [Fast Lines / outline generator, Jan 2026](https://digitalproduction.com/2026/01/09/fast-lines-for-blender-stylized-outline-generator-released/)
- Blender Studio offers free "Toon character workflow" and "Stylized character workflow" training, which can serve as a reference for building a hand-made stylised base. — [Blender Studio toon workflow](https://studio.blender.org/training/toon-character-workflow/)

**Reallusion Character Creator 4/5, ActorMIXER, Headshot, AccuRIG**
- CC5 launched in August 2025: a $299 perpetual licence (Windows), a $499 Deluxe bundle, and ActorMIXER Pro as a $199 add-on. ActorMIXER blends up to six characters, whole bodies, heads or single facial features, to make new looks. — [CG Channel, 28 Aug 2025](https://www.cgchannel.com/2025/08/reallusion-releases-character-creator-5/); [Digital Production, 28 Aug 2025](https://digitalproduction.com/2025/08/28/heres-character-creator-5-now-in-hero-quality-maya-friendly-metahuman-friendly-and-armed-with-actormixer/)
- Stylised and caricature work is documented. In "From Caricature to Mocap", a caricature was built in CC5 and taken to Blender (May 2026). 80.lv covers "Hollywood-style 3D caricatures without AI using CC5 ActorMIXER". Headshot 3 does stylised image-to-3D, with a bodybuilder caricature in CC5 and Blender (Sep 2026). — [BlenderNation, 18 May 2026](https://www.blendernation.com/2026/05/18/from-caricature-to-mocap-building-a-john-wick-3d-character-for-blender-with-cc5/); [80.lv](https://80.lv/articles/create-animated-hollywood-style-3d-caricatures-without-ai-using-cc5-actormixer); [BlenderNation, 10 Sep 2026](https://www.blendernation.com/2026/09/10/headshot-3-stylized-image-to-3d-building-a-bodybuilder-caricature-in-cc5-and-blender/)
- CC Auto Setup for Blender is free. It supports the HD profile's MetaHuman-compatible facial expression rig and wrinkle displacement maps in Eevee and Cycles. — [Reallusion Auto Setup for Blender](https://www.reallusion.com/auto-setup/blender/); [CG Channel CC5](https://www.cgchannel.com/2025/08/reallusion-releases-character-creator-5/)
- Licensing. Renders made inside iClone/CC are royalty-free for commercial use. To use store "iContent" in other 3D software, you need the Export licence version. Reallusion's own pages conflict on whether the Standard licence permits export. A forum statement says default clothing exported from CC needs no export licence. — [Reallusion content policy](https://www.reallusion.com/license/content.html); [Reallusion Content EULA](https://www.reallusion.com/Content/EULA/EULA.htm); [Forum: FBX output and export rights](https://forum.reallusion.com/290912/Forum25.aspx)
- AccuRIG 2.0 (July 2025) is a free auto-rigger that exports FBX/USD with body and finger rigs to Blender and other apps. Reallusion staff said it can be used for personal and commercial projects. Export needs a free ActorCore account. The rigged character keeps its own licence. ActorCore motions are limited to use inside AccuRIG. The free ActorCore tier is "one mesh A/T pose and does not include physics or facial rig". — [CG Channel, 17 Jul 2025](https://www.cgchannel.com/2025/07/rig-and-animate-3d-characters-for-free-with-accurig-2-0/); [Reallusion forum: AccuRig free](https://forum.reallusion.com/551972/reallusion-Accu-Rig-Free); [Reallusion discussions: AccuRIG 2 EULA](https://discussions.reallusion.com/t/question-about-accurig-2s-eula/15034)

**Daz3D Genesis 8/9**
- Rendered images and videos are allowed under the standard content licence: "the end product is a 2D render". An Interactive Licence is needed to use or distribute the 3D content in games or apps, and a character built on a Genesis base with default morphs needs the Interactive Licence of the matching Essentials product. Forum answers disagree on whether moving assets into another program (for example Blender) counts as needing it. — [Daz Interactive Licence info](https://www.daz3d.com/interactive-license-info); [Daz forum: Genesis-based characters](https://www.daz3d.com/forums/discussion/comment/8343851); [Daz forum: Daz3D to Blender licence](https://forum.daz3d.com/forums/discussion/comment/7048486/)

**Unreal MetaHuman**
- Since MetaHuman 5.6 (June 2025), Epic's licence covers use in other engines and in DCC apps, commercial projects included: "MetaHumans can be used with any engine or creative software". MetaHumans can also be sold on Fab. It is free under $1M revenue, with standard Unreal terms above that. — [CG Channel, 4 Jun 2025](https://www.cgchannel.com/2025/06/you-can-now-sell-metahumans-or-use-them-in-unity-or-godot/); [MetaHuman licence page](https://www.metahuman.com/license) (redirected to login on fetch, so wording comes from search snippets); [Digital Production, 5 Jun 2025](https://digitalproduction.com/2025/06/05/metahumans-graduate-ready-for-unity-godot-and-the-fab-cash-register/)
- Older FAQ wording said "you must render MetaHumans with Unreal Engine". The 5.6 change replaced it. Forum users still ask whether pre-5.6 MetaHumans are covered. — [Unreal forum: Licensing changes to MetaHumans](https://forums.unrealengine.com/t/licensing-changes-to-metahumans/2547356); [Unreal forum: render in 3rd-party DCC](https://forums.unrealengine.com/t/can-i-render-metahumans-in-a-3rd-party-dcc/483958)
- There are official Maya and Houdini plugins but no official Blender plugin. The third-party route is Poly Hammer's paid "DNA to Blender" plugin. — [Unreal forum: MetaHuman 5.6 to Maya](https://forums.unrealengine.com/t/metahuman-in-5-6-to-maya/2609132/7); [Creative Bloq](https://www.creativebloq.com/3d/metahuman-just-broke-free-from-unreal-engine-5-why-everyone-can-now-create-lifelike-characters)

**Ready Player Me: discontinued**
- Netflix announced the acquisition on 19 Dec 2025. The public avatar creator, PlayerZero and the developer APIs shut down on 31 Jan 2026. Only GLB files exported earlier still work, and there is no public successor. — [TechCrunch, 19 Dec 2025](https://techcrunch.com/2025/12/19/netflix-acquires-gaming-avatar-maker-ready-player-me/); [Avatar SDK: platforms 2026](https://avatarsdk.com/blog/2026/08/31/avatar-platforms-2026-whos-alive-whos-gone/) (a competitor's blog)

**Other avatar platforms (2026 status, per a competitor's blog)**
- Union Avatars: offline since July 2026 with no notice. Spatial: closure announced July 2026. MetaPerson (Avatar SDK): active, selfie to rigged full body, Pro $800/month for 1,000 avatars. Avaturn: active, selfie avatars with a more stylised look, Pro $800/month (Goodsize Inc., same company as in3D). Genies: active, stylised avatar SDK, free on the Unity Asset Store in 2026, Unity only. — [Avatar SDK blog, 31 Aug 2026](https://avatarsdk.com/blog/2026/08/31/avatar-platforms-2026-whos-alive-whos-gone/)

**VRoid Studio, VRM and the VRM Add-on for Blender**
- VRoid Studio guidelines: any individual or company may sell or use commercially the meshes, textures and presets VRoid Studio provides, unless special clauses apply. You may not build an application that generates or outputs 3D models or avatars from VRoid Studio-made meshes and textures. — [VRoid Studio Guidelines](https://vroid.com/en/studio/guidelines)
- VRM files carry licence metadata. VRM 1.0 has a `commercialUsage` field that expands to "corporate" and "personal commercial" permissions. VRM 0.0 uses `corporate_commercial_use` and `personal_commercial_use`. A VRoid Hub model's own fields decide whether it may be used. — [VRoid developer conditions of use](https://developer.vroid.com/en/guidelines/conditions_of_use.html); [VRM licence settings](https://vrm.dev/en/vrm/meta/license/); [VRM Public License 1.0](https://vrm.dev/en/licenses/1.0)
- The VRM Add-on for Blender (saturday06) is MIT/GPL-3.0, supports Blender 2.93 to 5.3, imports and exports VRM, adds the VRM Humanoid, sets up MToon toon shaders, and has "an API for automation via Python scripts" (PyPI `bpy-vrm-format`). — [GitHub saturday06/VRM-Addon-for-Blender](https://github.com/saturday06/VRM-Addon-for-Blender)
- ARKit 52 "Perfect Sync" keys can be added to VRoid models with third-party tools: FaceKeys (paid; 52 ARKit keys plus 15 VRChat visemes, with an anime mode built on the avatar's own vowel and blink keys), a free Booth add-on (VRoid-made models only), and ARKitBlendshapeHelper on GitHub. — [FaceKeys](https://superhivemarket.com/products/facekeys); [Booth: VRM 52 shape keys add-on](https://booth.pm/en/items/7938209); [ARKitBlendshapeHelper](https://github.com/elijah-atkins/ARKitBlendshapeHelper)

### Inferences
- In practice, "parameters to character" from Blender Python with no GUI comes down to three: MPFB2 (free, CC0, realistic base), Human Generator (paid, realistic, documented API with a batch generator), and possibly CharMorph (open source, licence per base mesh). CC5, MetaHuman Creator and VRoid Studio are all GUI apps. They can supply a library of pre-made characters that a script then picks from and recolours, but they cannot be driven parameter by parameter from headless Blender.
- For cartoon or Pixar-like appeal, the candidates are CC5 (caricature through ActorMIXER, proven but GUI and Windows-only), the new ZEG Superhive generator (cartoon and chibi presets, ARKit and visemes; very new, no API stated), stylised kits like AutoCharacters or Lollipop, and VRoid for an anime look. MPFB, Human Generator and MetaHuman are realistic by default.
- A workable hybrid: hand-make or buy a small set of stylised base characters, then let code vary shape keys, colours, hair and clothes. VRM files are a scriptable container for this: humanoid bones, expressions, licence fields, MToon.
- Ready Player Me, Union Avatars and Spatial should be treated as dead. Cloud selfie-avatar SaaS (MetaPerson, Avaturn) costs about $800/month and needs photos, so it fits an invented, LLM-cast cartoon cast poorly.

### Gaps
- I could not open the full current Epic MetaHuman EULA (login redirect and 403), so the exact clauses on rendered video and AI use outside Unreal are unverified beyond the press coverage and licence-page snippets.
- I could not open the Reallusion licence page (404). Whether a CC5 character built only from default or base content can be exported to Blender and rendered commercially without buying an Export licence is still unclear, and sources conflict.
- I found no evidence that the ZEG generator, AutoCharacters or Lollipop expose a Python API. Their output licence terms beyond "commercial tier" are not stated.
- No Mii-style cartoon avatar generator with a commercial 3D export licence turned up.
- I did not verify whether Human Generator's `Human.from_preset` works under `--background`.
- I did not check Avaturn's output licence terms.

## 3. Code-driven casting (parameters to character) for an LLM

### Takeaway
Only MPFB2 and Human Generator have a documented Python API for creating a human. The VRM add-on has a Python automation API for VRM files, which helps when working with a pre-made VRoid cast. Every other tool is GUI-first.

### Cited Findings
- MPFB: `HumanService.create_human()` from `mpfb.services.humanservice`. — [MPFB 2.0-alpha1 release notes](https://static.makehumancommunity.org/mpfb/releases/release_20a1.html)
- Human Generator: `Human.from_preset()` and `BatchHumanGenerator`. — [HumGen3D API overview](https://publish.obsidian.md/human-generator/API/Overview)
- VRM Add-on: a Python automation API and the `bpy-vrm-format` package. — [GitHub saturday06/VRM-Addon-for-Blender](https://github.com/saturday06/VRM-Addon-for-Blender)
- ZEG generator: has a "Surprise Me" randomise button, but no API or batch mode is mentioned. — [Superhive listing](https://superhivemarket.com/products/character-creator-rigged-character-generator-for-blender)

### Inferences
- Any add-on operator can usually be called through `bpy.ops` in background mode if it doesn't need a 3D viewport context. So the GUI-only Blender add-ons (ZEG, AutoCharacters) might still be scriptable through their operators. This needs testing per add-on.
- An LLM could output a JSON of MPFB macro and target values plus a palette, hair and clothes choice. A Blender script would then build, rig (Rigify) and load the viseme and ARKit packs.

### Gaps
- I found no published example of an LLM-driven or fully automated batch pipeline on any of these tools, apart from GarmentCode's headless avatar script.

## 4. Face rigs: ARKit 52, visemes, eyes and brows

### Takeaway
ARKit and viseme sets come built in with the ZEG generator (52 ARKit keys and 15 visemes) and are loadable in MPFB (54 face units, 22 or 15 visemes). The CC5 HD profile gives a MetaHuman-compatible facial rig through Auto Setup. VRoid models carry their own vowel, blink and brow expressions, with ARKit added by third-party tools. Human Generator's face rig is reported as limited. The free AccuRIG tier has no facial rig.

### Cited Findings
- MPFB: faceunits01 (54 ARKit-style keys), visemes01 (22) and visemes02 (15), with Lip Sync add-on integration. — [MPFB 2.0.15 release notes](https://static.makehumancommunity.org/mpfb/releases/release_2015.html)
- ZEG: 52 ARKit shape keys, 24 face poses, 15 visemes, and head and eye aim controls. — [Superhive listing](https://superhivemarket.com/products/character-creator-rigged-character-generator-for-blender)
- CC5: the HD facial expression rig (MetaHuman-compatible) and wrinkle maps are supported by the Blender Auto Setup. — [CG Channel CC5](https://www.cgchannel.com/2025/08/reallusion-releases-character-creator-5/)
- Human Generator: the face rig is "quite limited without manually adding new bones" (a user review). — [Superhive ratings](https://superhivemarket.com/products/humgen3d/ratings?page=2)
- AccuRIG free: no facial rig. — [Reallusion forum](https://forum.reallusion.com/551972/reallusion-Accu-Rig-Free)
- VRoid/VRM: FaceKeys builds 52 ARKit keys and 15 VRChat visemes, or an anime mode from the avatar's own vowel, blink and brow keys. — [FaceKeys](https://superhivemarket.com/products/facekeys)
- Lipsync Studio (Superhive) applies a rig's own viseme table on FACEIT or ARKit characters. — [Lipsync Studio docs](https://superhivemarket.com/products/lipsync-studio--audio-driven-mouth-animation-for-blender/docs)

### Inferences
- For a cartoon talking-character reel, a set of about 15 visemes plus blink, brow and eye-aim is enough. ARKit 52 is more than needed unless face capture is used. MPFB's visemes02 or ZEG's 15 visemes would plug straight into a phoneme-timed driver built from the existing word timings.

### Gaps
- I did not verify whether MPFB's face-unit and viseme keys still look good on exaggerated or stylised proportions.
- I found no source on whether CC5 ARKit or expression data export cleanly to Blender for toon bases, as opposed to the HD realistic profile.
