# Free and cheap stylised 3D character models for an automated Blender reel pipeline (survey, 4 Dec 2026)

Scope: ready-made stylised (cartoon, chibi, Pixar-ish, low-poly) human characters, their licences for commercial use in Instagram Reels / YouTube Shorts, and how ready they are for animation (skeleton, face shape keys / visemes, variety, formats) and for scripted customisation in headless Blender. Research method: asset sites' own product and licence pages where reachable, plus search snippets. studio.blender.org returned HTTP 403 to direct fetches, so Blender Studio facts come from search-result excerpts of its pages (marked).

## 1. Which libraries and packs exist (late 2026), and what each licence allows

### Takeaway
The truly free, commercially safe sources of stylised humans are: Quaternius (CC0; Universal Base Characters + modular outfits + two Universal Animation Libraries on one humanoid rig), Kenney (CC0, toy-like minis), KayKit (CC0, chibi-ish low-poly, rigged and animated), Blender Studio's character library (CC-BY, film-quality rigs with full face rigs, credit line required), MakeHuman/MPFB (CC0 output, realistic-leaning but parametric), and Microsoft Rocketbox (MIT, realistic, but the only free library found with ready visemes). Sketchfab, Poly Pizza, OpenGameArt, BlenderKit and itch.io are mixed-licence marketplaces where each model must be checked. Synty (paid, cheap) and Mixamo (free) are usable for video but carry generative-AI clauses; Ready Player Me is gone (shut 31 Jan 2026).

### Cited Findings

**Quaternius (quaternius.com / itch.io) — CC0**
- Universal Base Characters: base models in Superhero, Regular and Teen proportions, male and female; "Humanoid rig allowing easy retargeting in any engine"; compatible with the Universal Animation Library; licence CC0 ("Free to use in personal, educational and commercial projects") — [itch.io page](https://quaternius.itch.io/universal-base-characters)
- Same page: average ~13k tris, "topology optimized for animation"; Source version has 20 mix-and-match hairstyles (free Standard has 5), shaders for eye and skin colour, rigged .blend files and Unreal/Unity/Godot projects; Standard zip 122 MB, Source 600 MB; "Name your own price" with Source at $19.99. The page is internally inconsistent: Features says 6 base models, Source tier says "All 8 base models"; free Standard tier = 2 base models + 5 hairstyles. No mention of facial rig or shape keys — [itch.io page](https://quaternius.itch.io/universal-base-characters)
- Modular Character Outfits – Fantasy: 12 outfits from 62 modular parts, compatible with Universal Base Characters, humanoid rig, CC0 — [itch.io](https://quaternius.itch.io/modular-character-outfits-fantasy); [quaternius.com](https://quaternius.com/packs/modularcharacteroutfitsfantasy.html)
- Universal Animation Library (v1): 120+ animations (8-direction locomotion, jog, sprint, push, crawl, swim, sit, death, combat/gun, emotes) on one "universal humanoid rig"; formats FBX, GLB, .blend; root-motion and in-place exports; CC0; free Standard is a portion (search snippet says ~45), Pro = full kit, Source adds the .blend with rig — [quaternius.com](https://quaternius.com/packs/universalanimationlibrary.html); [itch.io](https://quaternius.itch.io/universal-animation-library)
- Universal Animation Library 2 (January 2026): 130+ animations (melee/armed combos, parkour, farming, fishing, zombie locomotion), same rig, free Standard ~70% of the set — [quaternius.com UAL2](https://quaternius.com/packs/universalanimationlibrary2.html); [Digital Production, Feb 2026](https://digitalproduction.com/2026/02/10/130-animations-one-rig-zero-drama/)
- Quaternius states the animations are compatible with other common rigs "(Mixamo for example)" (search-snippet summary of the itch.io page) — [itch.io UAL](https://quaternius.itch.io/universal-animation-library)
- Note: no Quaternius pack named "Ultimate Modular Characters" was found in 2026 results; older Quaternius packs (e.g. "Ultimate Modular Men/Women", "LowPoly RPG Characters") circulate on OpenGameArt under CC0 — [OpenGameArt lowpoly rpg characters](https://opengameart.org/content/lowpoly-rpg-characters) (older info)

**Kenney (kenney.nl) — CC0**
- Mini Characters 1: CC0, 25 files, tagged animated, includes disability/wheelchair tags — [kenney.nl](https://kenney.nl/assets/mini-characters-1)
- OpenGameArt mirror: 12 characters, each with 32 animations including wheelchair animations; CC0, credit optional. A commenter reports that following Kenney's import instructions deletes the animations from the FBX — [OpenGameArt](https://opengameart.org/content/mini-character-1)
- Animated Characters 1/2/3/Retro also CC0; Animated Characters 3 = one rigged and animated model with 4 skins and 3 animations — [kenney-assets itch.io](https://kenney-assets.itch.io/animated-characters-3); [kenney.nl Animated Characters 1](https://kenney.nl/assets/animated-characters-1) (page states CC0, 10 assets; it does not list formats or rig)
- Also listed: Kenney "Modular Characters" and "Toon Characters 1" — [kenney.nl modular characters](https://kenney.nl/assets/modular-characters); [OpenGameArt toon characters 1](https://opengameart.org/content/toon-characters-1)

**KayKit (Kay Lousberg, itch.io) — CC0 (verify per pack)**
- KayKit Character Pack: Adventurers: 4 (+2 in EXTRA tier) stylised low-poly characters, fully rigged and animated, 75 animations, 25+ accessories; name-your-own-price — [itch.io](https://kaylousberg.itch.io/kaykit-adventurers)
- Listed as CC0 on the Godot Asset Library, but a later edit to that entry mentions "attribution required" — check the author's page — [Godot Asset Library](https://godotengine.org/asset-library/asset/2129)
- KayKit Character Animations: separate CC0 animation set, free for commercial use — [itch.io](https://kaylousberg.itch.io/kaykit-character-animations)

**Blender Studio open-movie characters (studio.blender.org/characters) — CC-BY with credit line** (pages blocked to direct fetch; facts from search excerpts)
- "All characters are available under the permissive CC-BY license (use as you wish, just give a fair credit)" — [Blender Studio blog: the character library](https://studio.blender.org/blog/new-the-character-library)
- Credit format example: "Einar Rig © Blender Foundation | studio.blender.org"; default credit "(CC) Blender Foundation | studio.blender.org" — [Alpha page](https://studio.blender.org/characters/alpha/); [Coffee Run licensing](https://studio.blender.org/films/coffee-run/pages/licensing)
- Sprite (Sprite Fright): free download, 6.9 MB, CC-BY, includes facial poses and animation loops; "requires Blender 3.3-3.6, and may break on lower or higher versions"; uses CloudRig — [Sprite page](https://studio.blender.org/characters/sprite/)
- Sprite Fright's About page says the project is under "Creative Commons Attribution 1.0" — version discrepancy vs. pages that just say CC-BY — [Sprite Fright about](https://studio.blender.org/projects/sprite-fright/pages/about/)
- Other Sprite Fright rigs: Rex (full rig with poses and expressions bundled, Blender 3.3–3.6), Ellie, Elder Sprite, Phil, Victoria — [Rex](https://studio.blender.org/characters/rex/v1/); [Ellie](https://studio.blender.org/characters/ellie/); [Phil](https://studio.blender.org/characters/phil/v1/); [Victoria](https://studio.blender.org/characters/victoria/v1/)
- Snow: free, CC-BY, updated for Blender 4.1 (May 2025), "a character rig you can use to learn and practice your animation skills" — [Snow](https://studio.blender.org/characters/snow/); [Snow & Rain updated](https://studio.blender.org/blog/snow-rain-updated/)
- Rain: free, CC-BY, works on Blender 4.1+, credit "Rain Rig © Blender Foundation | cloud.blender.org"; facial rig controlled by rig controls; staff note "there's no one-button way" to apply the reference expressions — [Rain v2](https://studio.blender.org/characters/rain/v2/); [Rain 2 released](https://studio.blender.org/blog/rain-2-rig-released/)
- Charge: Einar and Huginn rigs, CC-BY — [Einar](https://studio.blender.org/characters/einar/); [Huginn](https://studio.blender.org/characters/huginn/)
- Gold: Mikassa, CC-BY, "requires at least Blender 4.2" — [Mikassa](https://studio.blender.org/characters/mikassa/v1/)
- Also present: Spring, Pip, Lunte (Settlers), Storm — [Spring](https://studio.blender.org/characters/spring/); [Pip](https://studio.blender.org/characters/pip/); [Lunte](https://studio.blender.org/characters/lunte/)
- No "Wing It!" character rig was found in the library — search result summary, [Blender Studio](https://studio.blender.org/characters/snow/)
- Blender's Human Base Meshes bundle (2023) is CC0 (unrigged base meshes) — [CG Channel](https://www.cgchannel.com/2023/06/download-blender-studios-free-human-base-meshes); [blender.org demo files](https://www.blender.org/download/demo-files/)
- Some Blender Studio training and film assets are behind a €11.50/month membership; individual character pages show "Free" downloads — [Settlers film page](https://studio.blender.org/films/settlers/); [Pip](https://studio.blender.org/characters/pip/)

**Sketchfab — per-model licence; filterable**
- CC licences mostly allow commercial use with credit to the author and Sketchfab; CC BY-NC does not allow commercial use; CC0 needs no attribution; Sketchfab Standard License (store) allows all media, commercial, no credit required — [Sketchfab licenses](https://sketchfab.com/licenses); [Crediting users](https://help.sketchfab.com/en/articles/16152215-crediting-users-for-3d-model-downloads); [license filters blog](https://sketchfab.com/blogs/community/refine-downloadable-model-searches-with-new-license-filters)
- NoAI tag: bars use in generative-AI datasets/inputs on Standard-licensed models; Sketchfab no longer allows the NoAI tag on new CC uploads because it may not be enforceable off-platform — [Restricting Generative AI Use of Free Models](https://sketchfab.com/blogs/community/restricting-generative-ai-use-of-free-models); [CG Channel 2023](https://www.cgchannel.com/2023/02/sketchfab-introduces-noai-and-createdwithai-tags/)

**Poly Pizza — mixed CC-BY / CC0**
- ~10,600 free models including the archived Google Poly collection (~2,294); "mostly CC-BY, some CC0", shown per model — [Cinevva guide 2026](https://app.cinevva.com/guides/free-3d-model-sites) (aggregator, not primary)

**Poly Haven** — no source found that it offers characters (its catalogue is HDRIs, textures, models of props). Gap.

**OpenGameArt / itch.io — mixed**
- Many CC0 rigged character packs, e.g. System G6's modular RPG characters: 2–3k tris, 512–1024 px textures, ~45 animations each, credit optional — [OpenGameArt](https://opengameart.org/content/modular-rpg-characters)
- itch.io has a filterable CC0 3D-models listing — [itch.io CC0 models](https://itch.io/game-assets/assets-cc0/tag-models)
- VRoid Studio CC0 models collection exists on OGA — [OpenGameArt](https://opengameart.org/content/vroid-studio-cc0-models)

**BlenderKit — Royalty Free + CC0; free plan**
- "Everything you download is available for commercial use"; RF licence forbids reselling an asset in essentially the same form — [BlenderKit licences](https://www.blenderkit.com/docs/licenses/); [Licensing FAQ](https://www.blenderkit.com/docs/licenses/licensing-faq/)
- Free plan $0/month; 48,000+ free assets (Sep 2025); library strength is hard-surface and plants rather than characters — [CG Channel Sep 2025](https://www.cgchannel.com/2025/09/get-over-48000-free-3d-models-materials-and-hdris-from-blenderkit/); [itechguides review](https://www.itechguides.com/products/blendkit/)

**MakeHuman / MPFB (Blender extension) — CC0 output**
- Exported models: "You can copy, modify, distribute and perform the work, even for commercial purposes, all without asking permission"; no commercial licence needed — [MakeHuman licence](https://static.makehumancommunity.org/about/license.html); [Can I sell models](https://static.makehumancommunity.org/oldsite/faq/can_i_sell_models_created_with_makehuman.html)
- MPFB code is GPL-3.0; MPFB 2.x requires Blender ≥ 4.2; docs list "Mixamo in MPFB" and "Lip sync" pages — [extensions.blender.org MPFB](https://extensions.blender.org/add-ons/mpfb/); [GitHub mpfb2](https://github.com/makehumancommunity/mpfb2)

**Microsoft Rocketbox — MIT**
- 115 rigged avatars released under MIT (Nov/Dec 2020); facial blendshapes added 2022: 15 visemes (Oculus set), 48 FACS, 30 Vive tracker; ARKit-compatible blendshapes added June 2022 — [GitHub](https://github.com/microsoft/Microsoft-Rocketbox); [HeadBox](https://www.microsoft.com/en-us/research/?p=843265)
- Style is realistic (Frontiers paper describes "freely available rigged avatars" for VR research), not cartoon — [Frontiers 2020](https://www.frontiersin.org/journals/virtual-reality/articles/10.3389/frvir.2020.561558/full)

**VRoid Studio (anime) — commercial OK by default, check per-model VRM metadata**
- "Any individual or corporation may sell or use for commercial purposes any mesh, texture, or preset item provided by VRoid Studio", unless special clauses; sample models have their own terms — [VRoid guidelines](https://vroid.com/en/studio/guidelines)
- VRM files carry per-model licence fields (commercial use: corporation / individual / non-profit) — [VRM Public License 1.0](https://vrm.dev/en/licenses/1.0/); VRM add-on for Blender is GPL-3 — [extensions.blender.org approval queue](https://extensions.blender.org/approval-queue/vrm)

**Mixamo (Adobe) — free, royalty-free, no attribution; AI clause**
- Community/FAQ: characters and animations usable in personal, academic or commercial projects without attribution; cannot redistribute or sell them as standalone assets — [Adobe Community Mixamo FAQ](https://community.adobe.com/questions-696/mixamo-faq-licensing-royalties-ownership-eula-and-tos-589400) (forum, not official legal text)
- Mixamo Additional Terms (23 Jun 2021) forbid using Mixamo to "create, train, test, or otherwise improve any machine learning algorithms or artificial intelligence systems" — [Mixamo Additional Terms PDF](https://wwwimages2.adobe.com/content/dam/cc/en/legal/servicetou/Mixamo-Addl-Terms-en_US-20210623.pdf)
- A Nov 2026 forum thread on using Mixamo renders as input to an AI video generator got only an unofficial "could constitute a violation" reply — [Adobe Community](https://community.adobe.com/questions-696/commercial-use-of-mixamo-characters-in-ai-generated-videos-grok-imagine-1656292)

**Synty (paid, cheap) — One Time Purchase Licence**
- Perpetual, worldwide, royalty-free; no attribution; 5 seats per purchase (Humble Bundle: 1 seat) — [Synty One Time Purchase Licence](https://syntystore.com/pages/one-time-purchase-licence)
- Videos allowed only as "promotional graphics, videos and print media for Products under your direct control", where "Product" = a videogame or another product Synty agrees to in writing — same page. The Standard Subscription Licence lists "video media, content creation, marketing media" among permitted products — [Synty subscription licence](https://syntystore.com/pages/standard-subscription-licence)
- Prohibited: generative-AI datasets/development/3D generation, uploading source files to AI 3D-generation services, NFTs/blockchain, metaverse products, redistribution, stock art — [Synty One Time Purchase Licence](https://syntystore.com/pages/one-time-purchase-licence); [Synty FAQ](https://syntystore.com/community/faq)

**Fab (Epic) — free bi-weekly/monthly assets under Fab Standard License**
- Epic: free Fab content is under the Standard License, permitting commercial use in games, animations, VFX and motion graphics "created in any CG application or game engine" — [Unreal Engine free content](https://www.unrealengine.com/fabfreecontent); [Fab licences docs](https://dev.epicgames.com/documentation/fab/licenses-and-pricing-in-fab?lang=en-US)
- Caveat: some items migrated from the UE Marketplace may still carry the legacy UE-only licence — [Unreal forums](https://forums.unrealengine.com/t/all-free-assets-including-ue-ones-are-now-standard-license-on-fab-meaning-no-commercial-use/2080626)
- Fab lists stylised cartoon human packs (e.g. Samuel Briskar "Humanz"/"Adultz" modular cartoon characters with ARKit-style shape keys; licence and price not confirmed) — [Unreal forums Adultz](https://forums.unrealengine.com/t/samuel-briskar-adultz-rigged-modular-male-female-cartoon-character-generator/2840253); [Humanz](https://forums.unrealengine.com/t/samuel-briskar-humanz-rigged-modular-male-female-cartoon-character-pack/2833979)

**Superhive (Blender Market) — paid stylised creators**
- "Classic Stylized Male & Female Bundle Character Creator" rigged with 90+ blendshapes each (paid; licence not read) — [Superhive](https://superhivemarket.com/products/stylized-male--female-basemesh-bundle-duo--rigged-with-90-blendshapes)

**Ready Player Me — gone**
- Acquired by Netflix 19 Dec 2025; public service, API and SDKs shut down 31 Jan 2026; already-exported GLBs still work — [TechCrunch](https://techcrunch.com/2025/12/19/netflix-acquires-gaming-avatar-maker-ready-player-me/); [Genies shutdown note](https://genies.com/blog/ready-player-me-shutdown)

### Inferences
- For a hands-off commercial pipeline, CC0 (Quaternius, Kenney, KayKit, MPFB output) is the lowest-risk tier: no credit line to manage. CC-BY (Blender Studio, most Poly Pizza, many Sketchfab models) is fine for reels if the credit goes in the caption/description; CC-BY-SA and CC-BY-NC models on Sketchfab/OGA should be filtered out (SA is awkward for derivative video; NC forbids monetised use).
- Synty's licence ties video use to "Products" (videogames) unless Synty agrees in writing; a standalone reel channel is arguably outside the one-time-purchase licence. The subscription licence's wording ("content creation") is friendlier. Ask Synty before relying on it.
- Generative-AI clauses (Synty, Mixamo, Sketchfab NoAI on Standard licence) matter only if renders are fed into AI video/image models or used to train; a pure Blender render pipeline with an LLM writing scripts does not appear to touch them, but feeding Synty/Mixamo renders to an AI video tool would.
- India-specific licence differences: none found; CC0/CC-BY/MIT are global licences.

### Gaps
- Exact current Blender Studio licence version per character (CC-BY 1.0 vs 4.0) could not be confirmed: the site blocked direct fetches.
- Full Fab Standard License EULA text, and whether the free monthly packs include stylised humans this month, were not checked.
- Poly Haven: no evidence either way on characters.
- Kenney packs' exact formats/rig were not listed on the fetched page.

## 2. Animation readiness: skeleton, face rig / visemes, variety, formats, polycount

### Takeaway
Free game packs (Quaternius, Kenney, KayKit, OGA) give humanoid body rigs and lots of body animation but no evidence of face shape keys or visemes — lip sync would need added mouth shapes or texture-swap mouths. The only free sources with real face rigs are Blender Studio's film rigs (bone/CloudRig face controls, pose libraries, but locked to specific Blender versions and one character each) and Rocketbox (15 visemes + ARKit, MIT, but realistic). MPFB is the main parametric generator with a documented lip-sync path.

### Cited Findings
- Quaternius UBC: humanoid rig, ~13k tris, rigged .blend in Source tier, 20 hairstyles, eye/skin shaders; facial rig/shape keys not mentioned — [itch.io](https://quaternius.itch.io/universal-base-characters)
- Quaternius UAL: FBX, GLB, .blend; root motion and in-place versions; 120+ (v1) and 130+ (v2) animations on the same rig — [quaternius.com](https://quaternius.com/packs/universalanimationlibrary.html); [UAL2](https://quaternius.com/packs/universalanimationlibrary2.html)
- No Quaternius CC0 facial shape keys found in 2026 searches; the ARKit/blendshape stylised packs found were third-party paid (Superhive, Fab) — search summary of [quaternius.com UBC](https://quaternius.com/packs/universalbasecharacters.html) and [Superhive](https://superhivemarket.com/products/stylized-male--female-basemesh-bundle-duo--rigged-with-90-blendshapes)
- Kenney Mini Characters: 12 characters × 32 animations; FBX animation import issue reported — [OpenGameArt](https://opengameart.org/content/mini-character-1)
- KayKit Adventurers: rigged, 75 animations, 25+ accessories — [itch.io](https://kaylousberg.itch.io/kaykit-adventurers)
- OGA System G6 pack: 2–3k tris, ~45 animations each — [OpenGameArt](https://opengameart.org/content/modular-rpg-characters)
- Blender Studio Sprite: facial poses + animation loops included; Blender 3.3–3.6 only — [Sprite](https://studio.blender.org/characters/sprite/); Rex has "poses and expressions bundled" — [Rex](https://studio.blender.org/characters/rex/v1/); Rain: face posed with rig controls, CloudRig IK/FK — [Rain v2](https://studio.blender.org/characters/rain/v2/); Mikassa needs Blender ≥ 4.2 — [Mikassa](https://studio.blender.org/characters/mikassa/v1/)
- Rocketbox: 115 avatars; 15 visemes, 48 FACS, ARKit blendshapes — [GitHub](https://github.com/microsoft/Microsoft-Rocketbox)
- MPFB docs list "Mixamo in MPFB" and "Lip sync" — [GitHub mpfb2](https://github.com/makehumancommunity/mpfb2)
- VRoid/VRM models carry standard expression blendshapes in the VRM spec (A/I/U/E/O mouth presets are part of VRM; not verified from a fetched page in this session) — gap, see below.

### Inferences
- Rig standardisation: Quaternius (UBC + outfits + UAL v1/v2) is the one free ecosystem where characters, clothes and animations share a single rig — the best fit for automation. Kenney/KayKit have their own rigs; Mixamo-skeleton retargeting is the common bridge.
- For "talking character" reels, expect to build a mouth system yourself on game-pack characters: either add 3–8 mouth shape keys per head (cheap on low-poly heads) or use texture/2D-plane mouths (consistent with this project's existing 3-state envelope lip sync).
- Blender Studio rigs give the best acting quality but each is a single specific character tied to a Blender version range — poor for a varied cast, good as a quality benchmark or hero character.

### Gaps
- Polycounts and face construction for Kenney, KayKit and Blender Studio rigs not confirmed from primary pages.
- VRM's viseme/expression preset list not fetched this session.
- Whether Quaternius Source .blend files include any shape keys (e.g. blink) — unknown without downloading.

## 3. Professional enough for a 3D cartoon reel? Evidence

### Takeaway
Little direct evidence was found of named channels using these specific free packs in reels. Blender Studio characters are film-proven (they starred in Blender's open movies); Quaternius/Kenney/KayKit are proven in indie games and game jams, and their look is "low-poly game" rather than Pixar-ish.

### Cited Findings
- Blender Studio rigs are the actual characters from the open movies Sprite Fright, Charge, Gold, Spring, Settlers — [Sprite](https://studio.blender.org/characters/sprite/); [Einar/Charge](https://studio.blender.org/characters/einar/); [Mikassa/Gold](https://studio.blender.org/characters/mikassa/v1/)
- Rain and Snow are explicitly positioned as practice rigs ("free high-quality rig") — [Rain v2](https://studio.blender.org/characters/rain/v2/); [Snow](https://studio.blender.org/characters/snow/)
- Quaternius UBC rated 5.0/5 from 27 ratings on itch.io — [itch.io](https://quaternius.itch.io/universal-base-characters); UAL covered by 80.lv and Digital Production — [80.lv](https://80.lv/articles/get-your-hands-on-over-120-ready-to-use-game-animations); [Digital Production](https://digitalproduction.com/2026/02/10/130-animations-one-rig-zero-drama/)
- KayKit and Kenney are distributed via Godot Asset Library / GDevelop asset store (game-engine use) — [Godot Asset Library](https://godotengine.org/asset-library/asset/2129); [GDevelop](https://gdevelop.io/asset-store/kaykit-adventurers-character-0ddf088a-5dd9-4f9e-94a0-cf44b33e7f35)

### Inferences
- Look quality depends more on shading, lighting and animation than on the base mesh: a toon/cel shader + good lighting can lift Quaternius-class meshes to a clean "stylised" reel look, but they will not read as Pixar-style without face rigs and appeal-oriented heads.
- Blender Studio characters are recognisable as Blender open-movie characters; using them as a recurring channel cast could look derivative and the CC-BY credit is required each time.

### Gaps
- No sourced examples found of Instagram/YouTube Shorts channels built on Quaternius, Kenney, KayKit or Blender Studio rigs. Would need a dedicated search of YouTube/Reddit showcases.
- No Reddit/BlenderArtists comparison thread of free character packs was retrieved.

## 4. Customising from Python in headless Blender

### Takeaway
All the CC0 game packs ship as FBX/GLB (and Quaternius Source as .blend), which Blender's bundled importers load from a script; customisation is then plain bpy work: toggle modular mesh parts (outfits, hair), set Principled BSDF base colours or swap textures, and drive shape keys. Quaternius's design (modular outfit parts, 20 hairstyles, eye/skin shaders, one rig) is the most script-friendly. MPFB is a parametric generator with a Python codebase but is GPL code.

### Cited Findings
- Blender's glTF importer recreates each glTF material as Blender nodes; base colour lives on the Principled BSDF Base Color input — [Blender manual glTF](https://docs.blender.org/manual/en/4.4/addons/import_export/scene_gltf2.html)
- The glTF importer duplicates materials on re-import even if identical ones exist (Blender 3.5.1-era report), needing a remap script — [Simplygon blog](https://simplygon.com/posts/66264733-4302-45f8-894e-a0c9fd20a1d3)
- The glTF add-on does not manage material variants (KHR variants) — [Blender 5.2 manual glTF](https://docs.blender.org/manual/en/5.2/addons/scene_gltf2.html)
- Quaternius outfits are separate modular parts (62 parts → 12 outfits) on the shared rig; UBC Source has eye/skin colour shaders and 20 hairstyles — [itch.io outfits](https://quaternius.itch.io/modular-character-outfits-fantasy); [itch.io UBC](https://quaternius.itch.io/universal-base-characters)
- KayKit includes 25+ accessories — [itch.io](https://kaylousberg.itch.io/kaykit-adventurers)
- MPFB is a Blender extension (GPL-3.0, Blender ≥ 4.2) for generating MakeHuman characters inside Blender — [extensions.blender.org](https://extensions.blender.org/add-ons/mpfb/)
- Blender Studio rigs are meant to be File > Link'ed with the cursor at origin and need CloudRig — [Sprite](https://studio.blender.org/characters/sprite/); [Sprite Fright CloudRig](https://studio.blender.org/films/sprite-fright/cloudrig)

### Inferences
- A practical scripted cast generator: Quaternius UBC (body + head) + outfit parts + hairstyles, recoloured per character (skin tones suited to Indian characters via the skin shader), animated by UAL clips, with a custom mouth/eye shape-key set added once to each base head and reused. Kenney/KayKit suit a chibi/toy look.
- Linked Blender Studio rigs with library overrides are harder to drive headlessly and break across Blender versions (3.3–3.6 for Sprite Fright); pin Blender per rig if used.

### Gaps
- No public script or tutorial found for headless customisation of Quaternius/Kenney characters specifically; object/bone naming conventions not verified without downloading the packs.
- MPFB's Python API for headless generation and its lip-sync feature were not read in detail.
