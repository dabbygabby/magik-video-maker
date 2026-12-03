# Marker-explainer kit

For physics reels in the MinutePhysics style: marker on lined paper, Caveat lettering, a Poppins caption pill. The kit holds
everything that was copy-pasted across the torque, rolling, binding and river/rain reels, so a new reel is only its own
`scenes.js`. Proof: `work/torque-kit/` is the torque reel ported onto it (check 0 errors; frames match the original at
PSNR 43-46 dB). Files: `assets/marker-kit/{kit.js,kit.css,template.html}`, `scripts/marker_reel.py`.

## Folder a reel needs (`work/<name>/`)
`lines.json` ({lines:[{id,speaker,text,start,end}],duration}), `words.json` ({words:[{w,start,end,line}]}), `audio.wav` (voice),
`scenes.js` (the only code you write), `shots.md` (shot list, not read by code), `cues.json` + `mix.wav` (sound, used by the mix
and `final`). `build` writes `composition/` (index.html + assets/: gsap, fonts, audio).

## Commands
```
python3 scripts/marker_reel.py new work/<name>      # starter scenes.js with LN from lines.json
python3 scripts/marker_reel.py build work/<name>    # composition/index.html
python3 scripts/marker_reel.py check work/<name>    # HyperFrames check (fix every error)
python3 scripts/marker_reel.py snap work/<name> 3 12.5 40   # stills + snap/contact-sheet.jpg (default 12 evenly spaced)
python3 scripts/marker_reel.py render work/<name>   # work/<name>/<name>.mp4
python3 scripts/marker_reel.py final work/<name>    # mix.wav -> <name>-sound.mp4
```

## API (kit.js; globals available in scenes.js)
Constants: `INK RED BLUE PAPER GREY PENCIL YELLOW TAPE GOLD`, `SAFE {top:154,bottom:1632,capY:1540,drawTop:260,drawBot:1420}`, `tl`, `stage`, `WORDS`, `LINES`, `DUR`, `rnd`/`jr` (seeded).
Timing: `W(line,word,n)` word object; `LS(line)` / `LE(line)` line start/end; `wt(key,word,n)` word start via your `LN` map.
Strokes: `P(ctx,d,{stroke,sw,fill})` path; `draw(p,t,d)` draw-on; `fillIn(p,t,d)`; `lineD/arrowD/headD/smooth/wob` wobbly paths; `ellD circD arcD dropD zigD waveD hatchD hatchRect perpOff`; `dashSegs`+`revealSegs`, `arcDashes`, `dotCirc` dashed things; `dimLine(p,x0,x1,y,t)` blue length marker; `compArrows(ctx,{x0,y0,x1,y1,t,labels})` vector split into components; `rayBurst`, `starburst`+`popAt`.
Pages: `mkPage(parent)` {div,svg,lab,defs}; `sub(ctx)`; `scene(a,b)`; `drift(p,a,b,z)`; `showPage(pg,t0,t1)`; `pageWipe(a,b,first)` new sheet slides in.
Text: `lab(ctx,{text|parts,colors,x,y,size,color,align,w,rot,nosh})`; `write(span,t,d)` marker writes it; `bigRow`; glyphs τ ⊥ Δ √ ✓ ✗ ➤ and ² ³ in any label (`addGlyph` for more).
Formulas: `formula(ctx,{x,y,size,color,tex})` + `writeF(span,t,d)`; tex-like: `\frac{a}{b} \sqrt{..} x^2 x_i \r{..} \b{..} \color{red}{..} \tau \Delta \perp \times \cdot \deg`; raw builders `frac sup rad bl`.
Motion: `mv(target,t,d,{props},ease)` state-tracked tween (exact when seeking); `st` set; `vis`; `fadeEl/fade/fadeOut/fadeG/showG`; `pivg`.
Camera: `camOf(page,cy0)` -> `camF(t,d,cx,cy,z,ease)`; `Cam(page,cx,cy,s)` with `.to/.cut`; `camChain(target,[[t,cx,cy,z],...])`; `Mv(g,x,y,rot,s)`.
Figures: `mkFig(ctx,{kind:kid|sir|ananya|kabir|bittu|didi,x,y,s,face,seated,extra})`, `drawFig`, `walk`, `speakOn(ranges)` -> `speak(F,a,b)`, `mood`, `swing(F,t)` (Didi's ponytail), `on/off`.
Alpha Physics cast (approved 3 Dec 2026): `bittu` (10, spiky hair, yellow tee, shorts, big head, default s 0.86) gets stuck; `didi` (17, class 12 JEE, ponytail, round glasses, teal kurti, default s 1.02) sees the physics. Their clothes and hair stay hidden until `drawFig`. Sheet: `work/alpha-cast-sheet/`.
Physics bits: `rampGeo rampPos rampLane rampS rampBracket roller block placeOn hideObj popIn rollTo gates tag tagPop medal cardEl`; `ball drawBall placeBall nucleus`.
Cards/captions (data-driven): `hookCard(text,t0,t1)` (`*red*`, `~blue~` markup), `sendCard(lineId,{text})` pops over its line, `endCard(keyword,sub,lineId)` slides up and holds, lands a frame early; `sheetCard(topic,lineId)` the Alpha Physics end card ("<topic> ki free sheet, link bio mein", a marker paper plane, Didi saying it and pointing up; that line gets no caption pill; see `docs/alpha-reels.md`); `captions(WORDS)` runs automatically at the end (chunks of 1-4 words, yellow word swipe).

## Style rules
Lined paper, black marker (INK), Caveat lettering. Red = forces and results, blue = lengths and geometry, pencil grey = helpers. Draw 0.25-0.4 s BEFORE the word is said. Something new on screen every 1-2 s. Captions at y~1540; drawings between y=260 and 1420; top 8% and bottom 15% stay clear; nothing half off-frame. Never `Math.random`, timers or CSS transforms on GSAP targets; everything on `tl`.

## Worked example
```js
const LN={A:'p1s1_0_hook',B:'p1s1_1_line'};
hookCard('Sirf *10 N* se kholo',0,LE(LN.A));
{ const a=LS(LN.B), p=scene(a,a+3); drift(p,a,a+3,1.05);
  const f=P(p,arrowD([540,1180],[540,780],36),{stroke:RED,sw:14}); draw(f,wt('B','push')-0.3,0.35);
  const eq=formula(p,{x:540,y:560,size:120,tex:'\\tau = F \\times d_\\perp',color:RED}); writeF(eq,a+1,0.8); }
sendCard(LN.B);
```
