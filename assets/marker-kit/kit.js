/* ===========================================================================
   marker-kit: shared helpers for MinutePhysics-style marker-on-lined-paper reels.
   Loaded by template.html AFTER the page defines WORDS, LINES, DUR (and optionally SEED, LN)
   and BEFORE the reel's scenes.js. Everything is deterministic (seeded PRNG, no timers) and
   lives on the ONE paused GSAP timeline `tl` that finish() registers.
   See docs/marker-kit.md for the API.
   =========================================================================== */

// ---------- constants ----------
const INK="#1b1b1b", BLUE="#2f7fd0", RED="#d8402f", PAPER="#f6f4ee", GREY="#9a9a9a", PENCIL="#6a6f78";
const YELLOW="#ffe14d", TAPE="#ffe58a", WHITE="#fff", GOLD="#ffd54a", RULE="#d9dee6";
const NS="http://www.w3.org/2000/svg";
const D2R=Math.PI/180;
const FRAME={w:1080,h:1920};
// safe zones (px of the 1080x1920 frame): top 8% and bottom 15% belong to the platform UI;
// captions sit centred on y=1540; drawings live between y=260 and y=1420.
const SAFE={top:154,bottom:1632,capY:1540,drawTop:260,drawBot:1420};
const BGL='repeating-linear-gradient(to bottom, transparent 0, transparent 68px, #d9dee6 68px, #d9dee6 70px)';

// ---------- words, lines, timing ----------
const norm=s=>s.toLowerCase().replace(/[.,?:!]/g,'');
function W(line,text,n){ n=n||0; let c=0;
  for(const w of WORDS){ if(w.line===line && norm(w.w)===text){ if(c===n) return w; c++; } }
  throw new Error('word not found '+line+' '+text); }
function LS(line){ return WORDS.filter(w=>w.line===line)[0].start; }
function LE(line){ const l=LINES.filter(x=>x.id===line)[0]; if(l)return l.end; const ws=WORDS.filter(w=>w.line===line); return ws[ws.length-1].end; }
// wt('A','seedha') = start time of that word in the line mapped to key A by the reel's LN = {A:'p1s1_1_line',...}
const wt=(l,x,n)=>W(LN[l],x,n).start;

// ---------- seeded PRNG ----------
function mulberry32(a){return function(){a|=0;a=a+0x6D2B79F5|0;let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296;}}
const rnd=mulberry32(typeof SEED!=='undefined'?SEED:20261130);
const jr=(j)=>(rnd()-0.5)*2*j;

// ---------- the one timeline ----------
const tl=gsap.timeline({paused:true});
const stage=document.getElementById('stage');
const cardsEl=document.getElementById('cards')||stage;

// ---------- svg + wobbly marker strokes ----------
function el(tag,attrs,parent){const e=document.createElementNS(NS,tag);for(const k in attrs)e.setAttribute(k,attrs[k]);if(parent)parent.appendChild(e);return e;}
function smooth(pts){
  let d='M'+pts[0][0].toFixed(1)+' '+pts[0][1].toFixed(1);
  for(let i=0;i<pts.length-1;i++){
    const p0=pts[i-1]||pts[i],p1=pts[i],p2=pts[i+1],p3=pts[i+2]||p2;
    const c1=[p1[0]+(p2[0]-p0[0])/6,p1[1]+(p2[1]-p0[1])/6], c2=[p2[0]-(p3[0]-p1[0])/6,p2[1]-(p3[1]-p1[1])/6];
    d+=' C'+c1.map(v=>v.toFixed(1)).join(' ')+' '+c2.map(v=>v.toFixed(1)).join(' ')+' '+p2.map(v=>v.toFixed(1)).join(' ');
  }
  return d;
}
function wob(a,b,jit,step){
  jit=jit===undefined?2.5:jit; step=step||55;
  const dx=b[0]-a[0],dy=b[1]-a[1],len=Math.hypot(dx,dy),n=Math.max(2,Math.round(len/step));
  const nx=-dy/len,ny=dx/len,pts=[];
  for(let i=0;i<=n;i++){const f=i/n,j=(i===0||i===n)?jit*0.3:jit;const o=jr(j);pts.push([a[0]+dx*f+nx*o,a[1]+dy*f+ny*o]);}
  return pts;
}
function lineD(a,b,jit,step){return smooth(wob(a,b,jit,step));}
function headD(a,b,head){
  head=head||28;const dx=b[0]-a[0],dy=b[1]-a[1],len=Math.hypot(dx,dy),ux=dx/len,uy=dy/len,px=-uy,py=ux;
  const h1=[b[0]-ux*head+px*head*0.55,b[1]-uy*head+py*head*0.55],h2=[b[0]-ux*head-px*head*0.55,b[1]-uy*head-py*head*0.55];
  return 'M'+h1[0].toFixed(1)+' '+h1[1].toFixed(1)+' L'+b[0].toFixed(1)+' '+b[1].toFixed(1)+' L'+h2[0].toFixed(1)+' '+h2[1].toFixed(1);
}
function arrowD(a,b,head){return lineD(a,b,2.2)+' '+headD(a,b,head);}
function ellD(cx,cy,rx,ry){return 'M'+(cx-rx)+' '+cy+' a'+rx+' '+ry+' 0 1 0 '+(2*rx)+' 0 a'+rx+' '+ry+' 0 1 0 '+(-2*rx)+' 0';}
function circD(cx,cy,r){return ellD(cx,cy,r,r);}
function arcD(cx,cy,r){return 'M'+(cx-r)+' '+cy+' a'+r+' '+r+' 0 0 0 '+(2*r)+' 0';}
function dropD(s){return 'M0 '+(-38*s)+' q'+(-16*s)+' '+(26*s)+' '+(-16*s)+' '+(38*s)+' a'+(16*s)+' '+(16*s)+' 0 0 0 '+(32*s)+' 0 q0 '+(-12*s)+' '+(-16*s)+' '+(-38*s)+' Z';}
function zigD(a,b,amp,wl){ // zig-zag polyline a->b
  const dx=b[0]-a[0],dy=b[1]-a[1],len=Math.hypot(dx,dy),ux=dx/len,uy=dy/len,nx=-uy,ny=ux,n=Math.max(2,Math.round(len/wl));
  let d='M'+a[0].toFixed(1)+' '+a[1].toFixed(1);
  for(let i=1;i<n;i++){const f=i/n,s=(i%2?1:-1)*amp;d+=' L'+(a[0]+dx*f+nx*s).toFixed(1)+' '+(a[1]+dy*f+ny*s).toFixed(1);}
  return d+' L'+b[0].toFixed(1)+' '+b[1].toFixed(1);
}
function waveD(x0,x1,y,amp,step){const pts=[];let k=0;for(let x=x0;x<=x1;x+=step,k++)pts.push([x,y+(k%2?amp:-amp)]);return smooth(pts);}
function hatchD(cx,cy,r,gap){ // slope -1 hatching inside a circle
  let d='';const rr=r*0.94;
  for(let o=-rr*0.98;o<=rr*0.98;o+=gap){const k=o*Math.SQRT2,disc=rr*rr*2-k*k;if(disc<=0)continue;
    const x1=(k-Math.sqrt(disc))/2,x2=(k+Math.sqrt(disc))/2;
    d+='M'+(cx+x1).toFixed(1)+' '+(cy-x1+k).toFixed(1)+' L'+(cx+x2).toFixed(1)+' '+(cy-x2+k).toFixed(1)+' ';}
  return d;}
function hatchRect(x0,y0,x1,y1,gap){ // slope -1 hatch lines across a box (clip it)
  let d='';const h=y1-y0;for(let sx=x0-h;sx<x1;sx+=gap){d+='M'+sx+' '+y1+' L'+(sx+h)+' '+y0+' ';}return d;}
function perpOff(a,b,off){const dx=b[0]-a[0],dy=b[1]-a[1],L=Math.hypot(dx,dy);return [-dy/L*off,dx/L*off];}

// ---------- pages (one SVG layer + one HTML label layer, 1080x1920) ----------
function mkPage(parent){
  const div=document.createElement('div');div.className='pg';(parent||stage).appendChild(div);
  const svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 1080 1920');div.appendChild(svg);
  const defs=el('defs',{},svg);
  const ld=document.createElement('div');ld.className='ld';div.appendChild(ld);
  return {div:div,svg:svg,lab:ld,defs:defs};
}
function sub(ctx){ // a sub-group (svg <g> + label <div>) that can be shown/faded as one
  const g=el('g',{},ctx.svg);const d=document.createElement('div');d.className='ld';ctx.lab.appendChild(d);
  return {svg:g,lab:d,g:g,d:d,defs:ctx.defs};
}
// scene(a,b): a full page visible only over [a,b)
function scene(a,b){const p=mkPage(stage);gsap.set(p.div,{opacity:0,transformOrigin:'540px 900px'});tl.set(p.div,{opacity:1},a);tl.set(p.div,{opacity:0},b);return p;}
function drift(p,a,b,z){tl.fromTo(p.div,{scale:1},{scale:z||1.05,duration:b-a,ease:'none',immediateRender:false},a);}
function showPage(pg,t0,t1){
  tl.fromTo(pg.div,{opacity:0},{opacity:1,duration:0.001,immediateRender:true},t0);
  if(t1!==undefined)tl.fromTo(pg.div,{opacity:1},{opacity:0,duration:0.001,immediateRender:false},t1);}
// pageWipe(a,b,first): a new sheet of lined paper slides in from the right over the previous page
function pageWipe(a,b,first){
  const wrap=document.createElement('div');wrap.className='pg sheet';
  wrap.style.backgroundColor=PAPER;wrap.style.backgroundImage=BGL;stage.appendChild(wrap);
  const p=mkPage(wrap);p.wrap=wrap;gsap.set(p.div,{transformOrigin:'0px 0px',x:0,y:0,scale:1});
  if(first){gsap.set(wrap,{opacity:1});}
  else{gsap.set(wrap,{opacity:0,x:1080});tl.set(wrap,{opacity:1},a);
    tl.fromTo(wrap,{x:1080},{x:0,duration:0.3,ease:'power2.out',immediateRender:false},a);}
  tl.set(wrap,{opacity:0},b);
  return p;}

// ---------- strokes: P makes a path ready to draw on; draw() reveals it ----------
function P(ctx,d,o){o=o||{};
  const p=el('path',{d:d,stroke:o.stroke||INK,'stroke-width':o.sw||10,fill:o.fill||'none','stroke-linecap':'round','stroke-linejoin':'round'},ctx.svg);
  p._L=p.getTotalLength();p.style.strokeDasharray=p._L+' '+p._L;return p;}
function draw(p,t,d){
  tl.fromTo(p,{opacity:0},{opacity:1,duration:0.001,immediateRender:true},t);
  tl.fromTo(p,{strokeDashoffset:p._L},{strokeDashoffset:0,duration:d,ease:'none'},t);
}
function fillIn(p,t,d){tl.fromTo(p,{fillOpacity:0},{fillOpacity:1,duration:d||0.25,ease:'power1.out'},t);}
function dashSegs(ctx,a,b,o){o=o||{};
  const dash=o.dash||26,gap=o.gap||20,len=Math.hypot(b[0]-a[0],b[1]-a[1]),ux=(b[0]-a[0])/len,uy=(b[1]-a[1])/len,segs=[];
  for(let s=0;s<len-8;s+=dash+gap){const e=Math.min(len,s+dash);
    const p=P(ctx,lineD([a[0]+ux*s,a[1]+uy*s],[a[0]+ux*e,a[1]+uy*e],1.2,200),{stroke:o.color||INK,sw:o.sw||10});
    segs.push({p:p,f:s/len});}
  return segs;}
function revealSegs(segs,t0,dur){segs.forEach(s=>{draw(s.p,t0+s.f*dur,Math.max(0.06,dur*0.05));});}
function arcDashes(ctx,cx,cy,r,a0,a1,o){o=o||{};const dash=o.dash||26,gap=o.gap||20,len=Math.abs(a1-a0)*D2R*r,segs=[];
  const pt=a=>[cx+r*Math.cos(a*D2R),cy+r*Math.sin(a*D2R)];
  for(let s=0;s<len-6;s+=dash+gap){const e=Math.min(len,s+dash);
    const aa=a0+(a1-a0)*s/len,bb=a0+(a1-a0)*e/len,mm=(aa+bb)/2;
    const p=P(ctx,smooth([pt(aa),pt(mm),pt(bb)]),{stroke:o.color||PENCIL,sw:o.sw||6});segs.push({p:p,f:s/len});}
  return segs;}
function dotCirc(ctx,cx,cy,r,n,o){o=o||{};const segs=[];
  for(let i=0;i<n;i++){const a0=(i/n)*Math.PI*2,a1=a0+(Math.PI*2/n)*0.55;
    const x0=cx+Math.cos(a0)*r,y0=cy+Math.sin(a0)*r,x1=cx+Math.cos(a1)*r,y1=cy+Math.sin(a1)*r;
    segs.push({p:P(ctx,'M'+x0.toFixed(1)+' '+y0.toFixed(1)+' A'+r+' '+r+' 0 0 1 '+x1.toFixed(1)+' '+y1.toFixed(1),{stroke:o.color||INK,sw:o.sw||8}),f:i/n});}
  return segs;}
// dimLine: a blue length marker  |-----|  drawn end, line, end
function dimLine(p,x0,x1,y,t,col){col=col||BLUE;
  const ln=P(p,lineD([x0,y],[x1,y],1.5,200),{stroke:col,sw:9}),a=P(p,'M'+x0+' '+(y-24)+' L'+x0+' '+(y+24),{stroke:col,sw:9}),b=P(p,'M'+x1+' '+(y-24)+' L'+x1+' '+(y+24),{stroke:col,sw:9});
  draw(a,t,0.1);draw(ln,t+0.05,0.3);draw(b,t+0.3,0.1);return ln;}
// compArrows: a slanted vector (red) split into its horizontal and vertical components (blue) with a dashed box
// o={x0,y0,x1,y1,t,color,compColor,sw,head,labels:{main,x,y},size}
function compArrows(ctx,o){
  const col=o.color||RED,cc=o.compColor||BLUE,sw=o.sw||12,head=o.head||30,t=o.t,out={};
  out.main=P(ctx,arrowD([o.x0,o.y0],[o.x1,o.y1],head),{stroke:col,sw:sw});draw(out.main,t,0.35);
  const g1=dashSegs(ctx,[o.x1,o.y0],[o.x1,o.y1],{dash:14,gap:14,color:GREY,sw:4}),g2=dashSegs(ctx,[o.x0,o.y1],[o.x1,o.y1],{dash:14,gap:14,color:GREY,sw:4});
  revealSegs(g1,t+0.3,0.3);revealSegs(g2,t+0.3,0.3);out.guide=g1.concat(g2);
  out.x=P(ctx,arrowD([o.x0,o.y0],[o.x1,o.y0],head*0.85),{stroke:cc,sw:sw-2});draw(out.x,t+0.45,0.3);
  out.y=P(ctx,arrowD([o.x1,o.y0],[o.x1,o.y1],head*0.85),{stroke:cc,sw:sw-2});draw(out.y,t+0.7,0.3);
  const L=o.labels,size=o.size||80;
  if(L){
    if(L.main){out.lmain=lab(ctx,{text:L.main,x:(o.x0+o.x1)/2-70,y:(o.y0+o.y1)/2-40,size:size,color:col,align:'center',w:300});write(out.lmain,t+0.2,0.3);}
    if(L.x){out.lx=lab(ctx,{text:L.x,x:(o.x0+o.x1)/2,y:o.y0+(o.y1<o.y0?60:-60),size:size,color:cc,align:'center',w:300});write(out.lx,t+0.55,0.3);}
    if(L.y){out.ly=lab(ctx,{text:L.y,x:o.x1+(o.x1>o.x0?100:-100),y:(o.y0+o.y1)/2,size:size,color:cc,align:'center',w:300});write(out.ly,t+0.8,0.3);}
  }
  return out;}
function rayBurst(ctx,x,y,angs,t,len,col){
  const g=el('g',{},ctx.svg);gsap.set(g,{opacity:0});
  angs.forEach((a,i)=>{const ar=a*D2R,r0=18,r1=r0+(len||38)+(i%2)*10;
    P({svg:g},'M'+(x+Math.cos(ar)*r0).toFixed(1)+' '+(y+Math.sin(ar)*r0).toFixed(1)+' L'+(x+Math.cos(ar)*r1).toFixed(1)+' '+(y+Math.sin(ar)*r1).toFixed(1),{stroke:col||INK,sw:7});});
  tl.set(g,{opacity:1},t);tl.set(g,{opacity:0},t+0.35);}
// starburst: a ring of spokes, hidden until popAt() shows it
function starburst(ctx,x,y,n,r0,r1,color,sw,rot){
  const g=el('g',{},ctx.svg);let d='';
  for(let i=0;i<n;i++){const a=(i/n)*Math.PI*2+(rot||0),rr=(i%2?r1:r1*0.7);
    d+='M'+(Math.cos(a)*r0).toFixed(1)+' '+(Math.sin(a)*r0).toFixed(1)+' L'+(Math.cos(a)*rr).toFixed(1)+' '+(Math.sin(a)*rr).toFixed(1)+' ';}
  el('path',{d:d,stroke:color||RED,'stroke-width':sw||9,'stroke-linecap':'round',fill:'none'},g);
  gsap.set(g,{x:x,y:y,opacity:0,svgOrigin:'0 0'});return g;}
function popAt(g,t,hold,s1){
  tl.set(g,{opacity:1},t);
  tl.fromTo(g,{scale:0.3},{scale:s1||1,duration:0.16,ease:'back.out(2)',immediateRender:false},t);
  tl.fromTo(g,{opacity:1},{opacity:0,duration:0.2,immediateRender:false},t+(hold||0.25));}

// ---------- glyphs: hand-drawn symbols (Caveat has none of these) ----------
const GL={'τ':'tau','⊥':'perp','✓':'ok','✗':'no','➤':'go','Δ':'delta','√':'sqrt'};
const GLYPHS={
  tau:['0 0 60 100','M6 34 L54 34 M30 34 Q27 66 40 80'],
  perp:['0 0 60 100','M30 22 L30 80 M6 80 L54 80'],
  ok:['0 0 60 100','M6 56 L22 76 L54 26'],
  no:['0 0 60 100','M10 30 L50 78 M50 30 L10 78'],
  go:['0 0 80 100','M6 28 L74 52 L6 78 L22 52 Z'],
  delta:['0 0 60 100','M30 24 L8 78 L52 78 Z'],
  sqrt:['0 0 60 100','M4 58 L12 52 L24 84 L52 18']};
// addGlyph('ω','omega','0 0 60 100','M...',false): register a symbol; the 5th arg makes it a filled "wide" one
function addGlyph(ch,name,viewBox,path,wide){GL[ch]=name;GLYPHS[name]=[viewBox,path];if(wide)GLYPHS[name].wide=true;}
function glyph(name){const m=GLYPHS[name];const wide=(name==='go'||m.wide);
  return '<svg class="gl'+(wide?' wide':'')+'" viewBox="'+m[0]+'"><path d="'+m[1]+'"/></svg>';}
const SUPCH={'²':'2','³':'3'};
function fillSpan(s,t){let buf='';const flush=()=>{if(buf){s.appendChild(document.createTextNode(buf));buf='';}};
  for(const ch of t){
    if(GL[ch]){flush();const q=document.createElement('span');q.innerHTML=glyph(GL[ch]);s.appendChild(q.firstChild);}
    else if(SUPCH[ch]){flush();const u=document.createElement('sup');u.textContent=SUPCH[ch];s.appendChild(u);}
    else buf+=ch;}flush();}

// ---------- hand-lettered labels (Caveat) ----------
// lab(ctx,{text|parts,colors,x,y,size,color,align:'center',w,rot,nosh,font}) -> span (or spans); y is the vertical centre
function lab(ctx,o){
  const row=document.createElement('div');row.className='row';const size=o.size||90;
  row.style.fontSize=size+'px';row.style.color=o.color||INK;
  row.style.top=(o.y-size*0.5)+'px';
  if(o.font)row.style.fontFamily=o.font;
  if(o.rot)row.style.transform='rotate('+o.rot+'deg)';
  if(o.nosh)row.classList.add('nosh');
  if(o.align==='center'){const w=o.w||900;row.style.left=(o.x-w/2)+'px';row.style.width=w+'px';row.style.textAlign='center';}
  else row.style.left=o.x+'px';
  const parts=o.parts||[o.text];const spans=[];
  parts.forEach((t,pi)=>{const s=document.createElement('span');s.className='lab';fillSpan(s,t);if(o.colors&&o.colors[pi])s.style.color=o.colors[pi];s._n=t.length;row.appendChild(s);spans.push(s);});
  ctx.lab.appendChild(row);return o.parts?spans:spans[0];}
// write(span,t,dur): the marker writes the label left to right (wipe)
function write(s,t,d){d=d||Math.max(0.3,0.08*s._n);
  const o=s._fx?'-80%':'-30%',e=s._fx?'-10%':'-15%';
  tl.fromTo(s,{clipPath:'inset('+o+' 100% '+o+' '+e+')'},{clipPath:'inset('+o+' '+e+' '+o+' '+e+')',duration:d,ease:'none'},t);}
function writeF(s,t,d){s._fx=true;write(s,t,d);}
// bigRow(ctx,y,size,items): a centred row mixing text {text,color,size} and little drawings {w,h,svg:(ctx)=>paths}
function bigRow(ctx,y,size,items){
  const row=document.createElement('div');row.className='rowx';row.style.fontSize=size+'px';row.style.top=(y-size*0.5)+'px';
  const out=[];
  items.forEach(it=>{
    if(it.text!==undefined){const s=document.createElement('span');s.textContent=it.text;s._n=it.text.length;if(it.color)s.style.color=it.color;if(it.size)s.style.fontSize=it.size+'px';row.appendChild(s);out.push({k:'t',e:s});}
    else{const sv=document.createElementNS(NS,'svg');sv.setAttribute('width',it.w);sv.setAttribute('height',it.h);sv.setAttribute('viewBox','0 0 '+it.w+' '+it.h);row.appendChild(sv);
      out.push({k:'s',e:sv,paths:it.svg({svg:sv})});}
  });
  ctx.lab.appendChild(row);return out;}
const rowMix=bigRow;

// ---------- formulas ----------
const bl=t=>'<i class="b">'+t+'</i>';
const sup=t=>'<sup>'+t+'</sup>';
const frac=(n,d,c)=>'<span class="fr'+(c?' '+c:'')+'"><span class="nu">'+n+'</span><span class="de">'+d+'</span></span>';
const rad=inner=>'<span class="rad"><svg class="rt" viewBox="0 0 30 100" preserveAspectRatio="none"><path d="M2 62 L9 56 L19 95 L29 4"/></svg><span class="rin">'+inner+'</span></span>';
// tex(s): tiny TeX-like -> html.  \frac{a}{b}  \sqrt{a}  x^2  x^{ab}  x_i  \color{red}{a}  \r{a} \b{a}
//   \tau \Delta \perp \times \cdot \deg \ok \no ; colour names: red blue ink pencil grey
function tex(s){
  let i=0;const COL={red:RED,blue:BLUE,ink:INK,pencil:PENCIL,grey:GREY};
  const NAMES={tau:glyph('tau'),Delta:glyph('delta'),perp:glyph('perp'),ok:glyph('ok'),no:glyph('no'),times:'×',cdot:'·',deg:'°',pm:'±',approx:'≈'};
  function arg(){while(s[i]===' ')i++;if(s[i]==='{'){i++;const r=parse(true);i++;return r;}return gl(s[i++]);}
  function gl(c){return GL[c]?glyph(GL[c]):c;}
  function parse(inGroup){let out='';
    while(i<s.length){const c=s[i];
      if(inGroup&&c==='}')return out;
      if(c==='\\'){i++;let n='';while(i<s.length&&/[a-zA-Z]/.test(s[i]))n+=s[i++];
        if(n==='frac'){const a=arg(),b=arg();out+=frac(a,b);}
        else if(n==='sqrt'){out+=rad(arg());}
        else if(n==='color'){const c2=arg().replace(/<[^>]*>/g,'');out+='<span style="color:'+(COL[c2]||c2)+'">'+arg()+'</span>';}
        else if(n==='r'){out+='<span style="color:'+RED+'">'+arg()+'</span>';}
        else if(n==='b'){out+=bl(arg());}
        else if(NAMES[n]!==undefined)out+=NAMES[n];
        else out+=n;}
      else if(c==='^'){i++;out+=sup(arg());}
      else if(c==='_'){i++;out+='<sub>'+arg()+'</sub>';}
      else if(c==='{'){i++;out+=parse(true);i++;}
      else{out+=gl(c);i++;}}
    return out;}
  return parse(false);}
// formula(ctx,{x,y,size,color,tex|html,left}) -> span; write it with writeF(span,t,dur) (or write())
function formula(ctx,o){
  const row=document.createElement('div');row.className='row';
  row.style.fontSize=o.size+'px';row.style.color=o.color||RED;
  row.style.setProperty('--sw',(o.size*0.07).toFixed(1)+'px');
  row.style.left=o.x+'px';row.style.top=o.y+'px';
  row.style.transform=o.left?'translate(0,-50%)':'translate(-50%,-50%)';
  const s=document.createElement('span');s.className='lab fx';s.innerHTML=o.html||tex(o.tex);s._fx=true;s._n=(o.tex||'').length;row.appendChild(s);
  ctx.lab.appendChild(row);return s;}
const fxRow=formula;

// ---------- state-tracked tweens (every from-value is explicit, so seeking is exact) ----------
const ST=new Map();
function cur(tg,k){const m=ST.get(tg);return (m&&m[k]!==undefined)?m[k]:gsap.getProperty(tg,k);}
function track(tg,props){const m=ST.get(tg)||{};Object.assign(m,props);ST.set(tg,m);}
function mv(tg,t,d,props,ease){
  if(d<=0){st(tg,t,props);return;}
  const from={},to={};for(const k in props){from[k]=cur(tg,k);to[k]=props[k];}
  tl.fromTo(tg,from,Object.assign({duration:d,ease:ease||'power2.inOut',immediateRender:false},to),t);track(tg,props);}
function st(tg,t,props){tl.set(tg,props,t);track(tg,props);}
function vis(tg,t0,t1){gsap.set(tg,{opacity:0});tl.set(tg,{opacity:1},t0);if(t1!==undefined)tl.set(tg,{opacity:0},t1);}
function pivg(parent,x,y){const w=el('g',{transform:'translate('+x+' '+y+')'},parent);const q=el('g',{},w);gsap.set(q,{transformOrigin:'0px 0px'});return q;}
function fadeG(sb,t,d){tl.fromTo([sb.g,sb.d],{opacity:1},{opacity:0,duration:d||0.25,immediateRender:false},t);}
function showG(sb,t){gsap.set([sb.g,sb.d],{opacity:0});tl.set([sb.g,sb.d],{opacity:1},t);}
function fadeEl(e,t,d){tl.fromTo(e,{opacity:1},{opacity:0,duration:d||0.2,immediateRender:false},t);}
const fade=fadeEl;
function fadeOut(g,t,d){tl.fromTo(g,{opacity:1},{opacity:0,duration:d||0.25,ease:'none',immediateRender:false},t);}

// ---------- cameras ----------
// camOf(page,cy0): returns camF(t,d,cx,cy,z,ease) that pans/zooms the page so (cx,cy) sits at the screen centre (540,cy0)
function camOf(pg,cy0){cy0=cy0||900;gsap.set(pg.div,{transformOrigin:'0px 0px'});
  return function(t,d,cx,cy,z,ease){mv(pg.div,t,d,{x:540-z*cx,y:cy0-z*cy,scale:z},ease||'power2.inOut');};}
// Cam(page,cx,cy,s): a stateful camera. cam.to(t,d,cx,cy,s,ease) glides, cam.cut(t,cx,cy,s) jumps. centre y=960.
function Cam(pg,cx,cy,s){
  gsap.set(pg.div,{transformOrigin:'0px 0px'});
  const c={cx:cx,cy:cy,s:s};
  const V=(a,b,k)=>({x:540-a*k,y:960-b*k,scale:k});
  gsap.set(pg.div,V(cx,cy,s));
  c.to=function(t,d,nx,ny,ns,ease){
    tl.fromTo(pg.div,V(c.cx,c.cy,c.s),Object.assign(V(nx,ny,ns),{duration:d,ease:ease||'power2.inOut',immediateRender:false}),t);
    c.cx=nx;c.cy=ny;c.s=ns;};
  c.cut=function(t,nx,ny,ns){tl.set(pg.div,V(nx,ny,ns),t);c.cx=nx;c.cy=ny;c.s=ns;};
  return c;}
// camChain(target,keys,o): a pan/zoom chain through [[t,cx,cy,z],...]; o.ease (default power2.inOut) per leg, o.cy0 (960)
function camChain(tg,keys,o){o=o||{};const cy0=o.cy0||960;gsap.set(tg,{transformOrigin:'0px 0px'});
  const V=k=>({x:540-k[3]*k[1],y:cy0-k[3]*k[2],scale:k[3]});
  gsap.set(tg,V(keys[0]));
  for(let i=1;i<keys.length;i++){const a=keys[i-1],b=keys[i];
    tl.fromTo(tg,V(a),Object.assign(V(b),{duration:b[0]-a[0],ease:o.ease||'power2.inOut',immediateRender:false}),a[0]);}}
// Mv(g,x,y,rot,s): a stateful mover. m.to(t,d,{x,y,rot,s,ease,exe,eye})
function Mv(g,x,y,rot,s){
  const m={x:x,y:y,rot:rot,s:s};
  m.to=function(t,d,o){
    const nx=o.x===undefined?m.x:o.x,ny=o.y===undefined?m.y:o.y,nr=o.rot===undefined?m.rot:o.rot,ns=o.s===undefined?m.s:o.s;
    const common={duration:d,immediateRender:false};
    if(o.exe||o.eye){
      tl.fromTo(g,{x:m.x},Object.assign({x:nx,ease:o.exe||o.ease||'none'},common),t);
      tl.fromTo(g,{y:m.y},Object.assign({y:ny,ease:o.eye||o.ease||'none'},common),t);
      tl.fromTo(g,{rotation:m.rot,scale:m.s},Object.assign({rotation:nr,scale:ns,ease:o.ease||'power1.inOut'},common),t);
    }else tl.fromTo(g,{x:m.x,y:m.y,rotation:m.rot,scale:m.s},Object.assign({x:nx,y:ny,rotation:nr,scale:ns,ease:o.ease||'power2.inOut'},common),t);
    m.x=nx;m.y=ny;m.rot=nr;m.s=ns;};
  return m;}

// ---------- stick figures (mkFig kinds: kid, sir, ananya, kabir, bittu, didi; o.extra(F,fc) adds your own) ----------
// Alpha Physics cast: bittu (10, spiky hair, yellow tee, shorts, big head) and didi (17, class 12, ponytail F.tail,
// round glasses, teal kurti). Their clothes and hair (F.wear) stay hidden until drawFig.
function mkFig(ctx,o){
  const col=o.color||INK,sw=o.sw||10,k=o.kind||'kid';
  const g=el('g',{},ctx.svg);
  const sz=o.s||(k==='bittu'?0.86:k==='didi'?1.02:1);
  gsap.set(g,{x:o.x,y:o.y,scaleX:(o.face||1)*sz,scaleY:sz,transformOrigin:'0px 0px'});
  const F={g:g,kind:k};const S=q=>({svg:q});
  if(!o.seated){
    F.legA=pivg(g,0,-175);F.legB=pivg(g,0,-175);
    F.legAp=P(S(F.legA),'M0 0 L0 170 L26 176',{stroke:col,sw:sw});F.legBp=P(S(F.legB),'M0 0 L0 170 L26 176',{stroke:col,sw:sw});
    gsap.set(F.legA,{rotation:7});gsap.set(F.legB,{rotation:-7});}
  F.torso=P({svg:g},'M0 -330 L0 -175',{stroke:col,sw:sw});
  if(k==='kabir')F.shl=P({svg:g},'M-58 -318 L58 -318',{stroke:col,sw:sw+3});
  const ax=(k==='kabir')?54:0;
  F.armA=pivg(g,ax,-314);F.armB=pivg(g,-ax,-314);
  F.armAp=P(S(F.armA),'M0 0 L3 78 L0 148',{stroke:col,sw:sw});F.armBp=P(S(F.armB),'M0 0 L3 78 L0 148',{stroke:col,sw:sw});
  gsap.set(F.armA,{rotation:6});gsap.set(F.armB,{rotation:-6});
  if(k==='kabir'){F.cross=el('g',{},g);P({svg:F.cross},'M-50 -250 L52 -222 M-50 -222 L52 -250',{stroke:col,sw:sw+1});gsap.set(F.cross,{opacity:0});}
  F.hb=pivg(g,0,-330);F.hd=el('g',{},F.hb);gsap.set(F.hd,{transformOrigin:'0px 0px'});
  F.head=P(S(F.hd),'M-42 -42 a42 42 0 1 0 84 0 a42 42 0 1 0 -84 0',{stroke:col,sw:sw,fill:PAPER});
  F.fc=el('g',{},F.hd);const fc=S(F.fc);
  P(fc,'M7 -50 a5 5 0 1 0 10 0 a5 5 0 1 0 -10 0',{stroke:col,sw:2,fill:col});
  P(fc,'M25 -50 a5 5 0 1 0 10 0 a5 5 0 1 0 -10 0',{stroke:col,sw:2,fill:col});
  F.m0=P(fc,'M12 -23 Q24 -15 36 -24',{stroke:col,sw:6});
  F.m1=P(fc,'M14 -25 a10 9 0 1 0 20 0 a10 9 0 1 0 -20 0',{stroke:col,sw:3,fill:col});
  F.m2=P(fc,'M12 -17 Q24 -29 36 -17',{stroke:col,sw:6});
  gsap.set([F.m1,F.m2],{opacity:0});F.base=F.m0;
  if(k==='sir'){
    P(fc,'M2 -50 a10 10 0 1 0 20 0 a10 10 0 1 0 -20 0 M21 -50 a10 10 0 1 0 20 0 a10 10 0 1 0 -20 0 M-1 -53 L-40 -57',{sw:5});
    P(fc,'M7 -34 Q18 -43 24 -33 Q30 -43 44 -34',{sw:7});
    P(S(F.hd),'M-38 -64 Q-26 -88 4 -86',{sw:7});}
  if(k==='ananya'){
    F.tail=pivg(F.hd,-38,-62);F.tailp=P(S(F.tail),'M0 0 Q-48 -8 -52 68',{stroke:col,sw:sw-1});
    P(S(F.hd),'M-41 -50 Q-38 -90 8 -84',{sw:8});}
  if(k==='kabir'){
    P(S(F.hd),'M-41 -56 Q0 -48 42 -56 M-41 -56 L-62 -44 M-41 -56 L-60 -70',{sw:8});}
  if(k==='bittu'||k==='didi'){
    F.wear=[];const top=n=>{let a=F.armA;while(a.parentNode!==g)a=a.parentNode;g.insertBefore(n,a);F.wear.push(n);return n;};
    const hd=n=>{F.wear.push(n);return n;};
    if(k==='bittu'){
      top(P({svg:g},'M-26 -322 L26 -322 L30 -186 L-30 -186 Z',{stroke:col,sw:6,fill:'#f2b84b'}));
      top(P({svg:g},'M-24 -184 L24 -184 L32 -128 L6 -128 L0 -150 L-6 -128 L-32 -128 Z',{stroke:col,sw:6,fill:'#7fa7d9'}));
      gsap.set(F.hd,{scale:1.22});
      hd(P(S(F.hd),'M-40 -60 L-34 -98 L-20 -78 L-8 -108 L4 -80 L18 -106 L26 -80 L42 -94 L42 -62 Q0 -74 -40 -60 Z',{stroke:col,sw:6,fill:col}));
    }else{
      top(P({svg:g},'M-20 -322 L20 -322 L48 -150 L-48 -150 Z',{stroke:col,sw:6,fill:'#5fb3c9'}));
      hd(P(S(F.hd),'M-43 -46 Q-44 -96 2 -94 Q36 -92 43 -64 Q16 -82 -14 -72 Q-30 -64 -43 -46 Z',{stroke:col,sw:6,fill:col}));
      F.tail=pivg(F.hd,-40,-70);hd(F.tail);
      P({svg:F.tail},'M0 0 Q-52 -10 -56 66',{stroke:col,sw:16});P({svg:F.tail},'M-6 -6 L4 6',{stroke:RED,sw:8});
      hd(P(fc,'M2 -50 a10 10 0 1 0 20 0 a10 10 0 1 0 -20 0 M21 -50 a10 10 0 1 0 20 0 a10 10 0 1 0 -20 0 M-1 -53 L-40 -57',{stroke:col,sw:5}));
    }}
  if(o.extra)o.extra(F,fc,S);
  return F;}
// swing(F,t): didi's ponytail swings after she turns or stops (no-op for others)
function swing(F,t,amp){if(!F.tail)return;const a=amp||14;
  tl.fromTo(F.tail,{rotation:0},{keyframes:[{rotation:-a,duration:0.12},{rotation:a*0.6,duration:0.16},{rotation:-a*0.3,duration:0.16},{rotation:0,duration:0.2}],ease:'sine.inOut',immediateRender:false},t);}
function drawFig(F,t){
  F.head.setAttribute('fill-opacity',0);
  draw(F.head,t,0.3);fillIn(F.head,t+0.25,0.2);draw(F.torso,t+0.1,0.25);if(F.shl)draw(F.shl,t+0.2,0.15);
  if(F.legAp){draw(F.legAp,t+0.3,0.25);draw(F.legBp,t+0.35,0.25);}
  draw(F.armAp,t+0.4,0.2);draw(F.armBp,t+0.45,0.2);
  gsap.set(F.fc,{opacity:0});tl.set(F.fc,{opacity:1},t+0.45);
  if(F.wear){gsap.set(F.wear,{opacity:0});tl.to(F.wear,{opacity:1,duration:0.2,ease:'power1.out'},t+0.3);}}
function walk(F,t0,t1,x1,o){o=o||{};const d=t1-t0,cyc=o.cyc||0.36,n=Math.max(1,Math.floor(d/(cyc/2)));
  mv(F.g,t0,d,{x:x1},o.ease||'power1.inOut');
  tl.fromTo(F.legA,{rotation:-22},{rotation:22,duration:cyc/2,ease:'sine.inOut',yoyo:true,repeat:n-1,immediateRender:false},t0);
  tl.fromTo(F.legB,{rotation:22},{rotation:-22,duration:cyc/2,ease:'sine.inOut',yoyo:true,repeat:n-1,immediateRender:false},t0);
  st(F.legA,t0+n*cyc/2+0.001,{rotation:7});st(F.legB,t0+n*cyc/2+0.001,{rotation:-7});}
// speakOn(ranges): returns speak(F,a,b): a mouth flap + head bob over [a,b], only while the page it lives on is
// on screen; ranges = [[on,off],...] are the times that page is visible.
function speakOn(FR){
  return function(F,a,b){
    FR.forEach(r=>{const s=Math.max(a,r[0]),e=Math.min(b,r[1]);if(e-s<0.2)return;
      let t=s+0.03,k=0;
      while(t<e-0.1){const d=0.08+rnd()*0.08;
        tl.set(F.m1,{opacity:1},t);tl.set(F.base,{opacity:0},t);
        tl.set(F.m1,{opacity:0},t+d*0.55);tl.set(F.base,{opacity:1},t+d*0.55);
        if(k%2===0)tl.fromTo(F.hb,{y:0},{y:-5,duration:0.11,yoyo:true,repeat:1,ease:'sine.inOut',immediateRender:false},t);
        t+=d+0.07;k++;}
      tl.set(F.m1,{opacity:0},e);tl.set(F.base,{opacity:1},e);});};}
function mood(F,t,name){const to=name==='frown'?F.m2:F.m0;tl.set(F.base,{opacity:0},t);tl.set(to,{opacity:1},t);F.base=to;}
function on(F,t){tl.set(F.g,{opacity:1},t);}
function off(F,t){tl.set(F.g,{opacity:0},t);}

// ---------- ramps, rolling things, tags, medals (from the rolling reel) ----------
let _cpn=0;
function rampGeo(ax,bx,drop,s0,tail){const th=Math.atan2(drop,bx-ax),L=Math.hypot(bx-ax,drop);
  return {ax:ax,bx:bx,drop:drop,th:th,dx:Math.cos(th),dy:Math.sin(th),nx:Math.sin(th),ny:-Math.cos(th),L:L,s0:s0,s1:L-tail,deg:th*180/Math.PI};}
function rampPos(G,y0,R,s){return [G.ax+s*G.dx+R*G.nx,y0+s*G.dy+R*G.ny];}
function rampLane(p,G,y0,t,d,o){o=o||{};
  const ln=P(p,lineD([G.ax,y0],[G.bx,y0+G.drop],2,110),{sw:o.sw||10,stroke:o.stroke||INK});draw(ln,t,d);return ln;}
function rampS(G,u){return G.s0+u*(G.s1-G.s0);}
function rampBracket(p,G,y0,t){ // blue h bracket on the right + a faint level line at the top
  const segs=dashSegs(p,[G.ax,y0],[985,y0],{dash:14,gap:14,color:'#9aa3ae',sw:4});revealSegs(segs,t,0.5);
  const y1=y0+G.drop;
  const b=P(p,'M985 '+y0+' L1006 '+y0+' L1006 '+y1+' L985 '+y1,{stroke:BLUE,sw:8});draw(b,t+0.2,0.4);
  const h=lab(p,{text:'h',x:1042,y:(y0+y1)/2,size:84,color:BLUE,align:'center',w:70,nosh:true});write(h,t+0.5,0.2);
  return [b,h];}
// roller(p,kind,R,o): a rolling object, kind gola (steel ball) | goli (marble) | chudi (ring); inner group .r spins, blue radius mark
function roller(p,kind,R,o){o=o||{};
  const g=el('g',{},p.svg);gsap.set(g,{transformOrigin:'0px 0px'});
  const r=el('g',{},g);gsap.set(r,{transformOrigin:'0px 0px'});
  const gh=!!o.ghost,ink=gh?PENCIL:INK,sw=gh?5:(R>45?10:9);
  if(kind==='gola'){
    const id='gcp'+(_cpn++);const cp=el('clipPath',{id:id},p.defs);el('circle',{r:R},cp);
    el('circle',{r:R,fill:gh?'#ececec':'#c8c8c8'},r);
    const h=el('g',{'clip-path':'url(#'+id+')'},r);
    const step=R>50?15:12;
    for(let k=-R*2;k<=R*2;k+=step)el('path',{d:'M'+(k-R)+' '+R+' L'+(k+R)+' '+(-R),stroke:gh?'#b4b4b4':'#6c6c6c','stroke-width':gh?3:4.5},h);
    el('circle',{r:R,fill:'none',stroke:ink,'stroke-width':sw},r);
  }else if(kind==='goli'){
    el('circle',{r:R,fill:gh?'#e6eef5':'#cfe6f8',stroke:ink,'stroke-width':sw},r);
    el('path',{d:'M'+(-R*.62)+' '+(-R*.2)+' Q'+(-R*.45)+' '+(-R*.62)+' '+(R*.05)+' '+(-R*.68),stroke:'#fff','stroke-width':gh?4:9,fill:'none','stroke-linecap':'round'},r);
  }else if(kind==='chudi'){
    const ri=R*0.7;
    el('path',{d:'M'+(-R)+' 0 a'+R+' '+R+' 0 1 0 '+(2*R)+' 0 a'+R+' '+R+' 0 1 0 '+(-2*R)+' 0 M'+(-ri)+' 0 a'+ri+' '+ri+' 0 1 0 '+(2*ri)+' 0 a'+ri+' '+ri+' 0 1 0 '+(-2*ri)+' 0 Z',
      'fill-rule':'evenodd',fill:gh?'#e3e6ea':'#aab3bd',stroke:ink,'stroke-width':sw},r);
  }
  const L=R-sw*0.4;
  if(!gh)el('path',{d:'M0 0 L'+L+' 0',stroke:PAPER,'stroke-width':15,'stroke-linecap':'round'},r);
  el('path',{d:'M0 0 L'+L+' 0',stroke:gh?'#8aa9cf':BLUE,'stroke-width':gh?4:8,'stroke-linecap':'round'},r);
  el('circle',{r:gh?4:8,fill:gh?'#8aa9cf':BLUE},r);
  return {g:g,r:r,R:R,kind:kind};}
function block(p,w,h,deg){ // a wooden block that slides (does not spin)
  const g=el('g',{},p.svg);gsap.set(g,{transformOrigin:'0px 0px'});
  const r=el('g',{transform:'rotate('+deg+')'},g);
  el('rect',{x:-w/2,y:-h/2,width:w,height:h,rx:8,fill:'#ecd9a8',stroke:INK,'stroke-width':10,'stroke-linejoin':'round'},r);
  el('path',{d:'M'+(-w/2+22)+' '+(-h/6)+' L'+(w/2-22)+' '+(-h/6)+' M'+(-w/2+22)+' '+(h/5)+' L'+(w/2-44)+' '+(h/5),stroke:'#a58a52','stroke-width':5,'stroke-linecap':'round'},r);
  return {g:g,r:g,R:h/2,kind:'block'};}
function placeOn(O,G,y0,s){const q=rampPos(G,y0,O.R,s);gsap.set(O.g,{x:q[0],y:q[1]});track(O.g,{x:q[0],y:q[1]});return q;}
function hideObj(O){gsap.set(O.g,{opacity:0});track(O.g,{opacity:0});}
function popIn(O,t,d){st(O.g,t,{opacity:1,scale:0});mv(O.g,t,d||0.35,{scale:1},'back.out(1.7)');}
// rollTo: slides along the ramp from arc-length sFrom to sTo and spins by exactly s/R (rolling without slipping)
function rollTo(O,G,y0,t0,d,sFrom,sTo,ease){
  const b=rampPos(G,y0,O.R,sTo);
  mv(O.g,t0,d,{x:b[0],y:b[1]},ease);
  if(O.kind!=='block')mv(O.r,t0,d,{rotation:cur(O.r,'rotation')+(sTo-sFrom)/O.R*180/Math.PI},ease);}
function gates(p,G,y0s,Rs,t0,t1){ // little stoppers; they swing away on release
  Rs.forEach((R,i)=>{const b=rampPos(G,y0s[i],0,G.s0+R),h=2*R+26;
    const g=el('g',{},p.svg);gsap.set(g,{x:b[0],y:b[1],transformOrigin:'0px 0px'});
    const ln=P({svg:g},'M0 0 L'+(G.nx*h).toFixed(1)+' '+(G.ny*h).toFixed(1),{sw:11});draw(ln,t0+i*0.06,0.18);
    tl.fromTo(g,{rotation:0,opacity:1},{rotation:100,opacity:0,duration:0.3,ease:'power2.in',immediateRender:false},t1);});}
function tagPop(p,yc,t){ // wide label tag, pops in
  const g=el('g',{},p.svg);gsap.set(g,{transformOrigin:'210px '+yc+'px',opacity:0});
  P({svg:g},'M78 '+(yc-100)+' L340 '+(yc-100)+' L340 '+(yc+100)+' L78 '+(yc+100)+' L46 '+yc+' Z',{sw:8,fill:'#fff'});
  P({svg:g},'M64 '+yc+' a8 8 0 1 0 16 0 a8 8 0 1 0 -16 0',{sw:4,fill:INK});
  tl.set(g,{opacity:1,scale:0.85},t);
  tl.fromTo(g,{scale:0.85},{scale:1,duration:0.25,ease:'back.out(1.6)',immediateRender:false},t);
  return g;}
function tag(p,yc,t){ // label tag drawn on with the marker
  const h=84,x1=334;
  const tg=P(p,'M62 '+(yc-h)+' L'+x1+' '+(yc-h)+' L'+x1+' '+(yc+h)+' L62 '+(yc+h)+' L28 '+yc+' Z',{sw:8,fill:'#fff'});
  tg.setAttribute('fill-opacity',0);draw(tg,t,0.35);fillIn(tg,t+0.3,0.2);
  const ho=P(p,'M56 '+yc+' a8 8 0 1 0 16 0 a8 8 0 1 0 -16 0',{sw:4,fill:INK});draw(ho,t+0.3,0.15);
  return [tg,ho];}
// medal(p,txt): gold medal with red ribbons at (0,0); position/scale it with gsap, show with popAt/tl.set opacity
function medal(p,txt){const g=el('g',{},p.svg);gsap.set(g,{transformOrigin:'0px 0px',opacity:0});
  el('path',{d:'M-30 -34 L-44 -94 L-8 -78 Z M30 -34 L44 -94 L8 -78 Z',fill:RED,stroke:INK,'stroke-width':6,'stroke-linejoin':'round'},g);
  el('circle',{r:54,fill:GOLD,stroke:INK,'stroke-width':9},g);
  const t=el('text',{x:0,y:20,'text-anchor':'middle','font-family':'ReelHand','font-weight':700,'font-size':60,fill:INK},g);t.textContent=txt;return g;}
function cardEl(p,css,html){const c=document.createElement('div');c.className='card';c.style.cssText=css;c.innerHTML=html;p.lab.appendChild(c);return c;}

// ---------- balls / nucleus (binding energy): kind 'p' = red + ; 'n' = hatched ----------
function ball(ctx,kind,r){
  const g=el('g',{},ctx.svg);const s={svg:g};
  const out=P(s,circD(0,0,r),{sw:Math.max(6,r/8)});
  const inner=[];
  if(kind==='p'){const a=r*0.42;inner.push(P(s,'M'+(-a)+' 0 L'+a+' 0 M0 '+(-a)+' L0 '+a,{stroke:RED,sw:Math.max(5,r/7)}));}
  else{inner.push(P(s,hatchD(0,0,r*0.82,r*0.28*Math.SQRT2*0.5),{stroke:'#8a8a8a',sw:Math.max(3,r/16)}));}
  return {g:g,out:out,inner:inner};}
function drawBall(b,t,d){draw(b.out,t,d||0.3);b.inner.forEach(p=>draw(p,t+(d||0.3)*0.7,0.18));}
function placeBall(b,x,y){gsap.set(b.g,{x:x,y:y,transformOrigin:'0px 0px'});}
const NUC_KINDS=['p','n','n','p'],NUC_CL=[[-1,-1],[1,-1],[-1,1],[1,1]];
function nucleus(ctx,cx,cy,r){return NUC_KINDS.map((k,i)=>{const b=ball(ctx,k,r);placeBall(b,cx+NUC_CL[i][0]*r,cy+NUC_CL[i][1]*r);return b;});}

// ---------- cards: hook, send, end (built from data) ----------
// card text markup: *red text*  ~blue text~  and the glyph characters (➤ etc.)
function richHTML(s){
  let h='',i=0,mode=null;
  for(const ch of s){
    if(ch==='*'){h+=mode==='r'?'</span>':'<span class="rd">';mode=mode==='r'?null:'r';}
    else if(ch==='~'){h+=mode==='b'?'</span>':'<span class="bl">';mode=mode==='b'?null:'b';}
    else if(ch==='<')h+='&lt;';else if(ch==='&')h+='&amp;';
    else h+=GL[ch]?glyph(GL[ch]):ch;}
  return h;}
const plainLen=s=>s.replace(/[*~]/g,'').length;
function fitFont(text,base,width){const n=Math.max(1,plainLen(text));return Math.max(56,Math.min(base,Math.floor(width/(n*0.44))));}
// hookCard(text,t0,t1): the big claim card at the top; pops in at t0, gone by t1 (fades over the last 0.25 s)
function hookCard(text,t0,t1,o){o=o||{};
  const pg=mkPage(cardsEl),fs=fitFont(text,o.size||92,820);
  const hk=document.createElement('div');hk.className='card';
  hk.style.cssText='left:90px;top:'+(o.top||200)+'px;width:900px;height:210px;border-radius:40px';
  hk.innerHTML='<div style="font-size:'+fs+'px;margin-top:'+Math.round(50+(92-fs)*0.5)+'px;line-height:1">'+richHTML(text)+'</div>';
  pg.lab.appendChild(hk);
  tl.fromTo(hk,{scale:0.9,opacity:1},{scale:1,duration:0.3,ease:'back.out(1.5)'},t0);
  tl.fromTo(hk,{opacity:1},{opacity:0,y:-40,duration:0.25,immediateRender:false},t1-0.25);
  return pg;}
// sendCard(lineId,o): "send this to a friend" card; pops over its line (o.text, default "Dost ko bhejo ➤"), leaves with the line
function sendCard(lineId,o){o=o||{};
  const t0=(o.t0!==undefined?o.t0:LS(lineId)+0.02),t1=(o.t1!==undefined?o.t1:LE(lineId));
  const text=o.text||'Dost ko bhejo ➤',pg=mkPage(cardsEl),fs=fitFont(text,84,600);
  const c=document.createElement('div');c.className='card';
  c.style.cssText='left:190px;top:'+(o.top||260)+'px;width:700px;height:190px;border-radius:38px;border-width:10px';
  c.innerHTML='<div style="font-size:'+fs+'px;margin-top:'+Math.round(44+(84-fs)*0.5)+'px;line-height:1">'+richHTML(text)+'</div>';
  pg.lab.appendChild(c);gsap.set(c,{opacity:0});
  tl.fromTo(c,{opacity:0,scale:0.85},{opacity:1,scale:1,duration:0.35,ease:'back.out(1.6)',immediateRender:false},t0);
  tl.fromTo(c,{opacity:1},{opacity:0,y:-30,duration:0.25,immediateRender:false},t1-0.25);
  return pg;}
// endCard(keyword,sub,lineId,o): the keyword card slides up at the start of the last line and holds to the end
function endCard(keyword,sub,lineId,o){o=o||{};
  const pg=mkPage(cardsEl);
  pg.div.style.backgroundColor=PAPER;pg.div.style.backgroundImage=BGL;
  const T=(o.t0!==undefined?o.t0:LS(lineId));
  tl.fromTo(pg.div,{opacity:0},{opacity:1,duration:0.001,immediateRender:true},T-0.01);
  const card=document.createElement('div');card.className='card';pg.lab.appendChild(card);
  card.innerHTML='<div style="font-size:100px;margin-top:40px;line-height:1">'+(o.lead||'Comment karo')+' <span style="color:'+RED+'">'+keyword+'</span></div>'
    +(sub?'<div style="font-size:62px;margin-top:24px;line-height:1">'+richHTML(sub)+'</div>':'');
  gsap.set(card,{y:1000});
  tl.fromTo(card,{y:1000},{y:0,duration:Math.max(0.1,Math.min(0.55,DUR-1/30-T)),ease:'power3.out',immediateRender:false},T);
  return pg;}
// sheetCard(topic,lineId,o): the Alpha Physics end card (approved 3 Dec 2026). A fresh sheet from the start of the last
// line to the end: "<topic> ki / free sheet / link bio mein" (the bio link goes to the site, decided 3 Dec), a marker paper plane
// and Didi below, saying the line and pointing up. That line gets no caption pill: the card already shows its words.
// o.t0 start (default the line's start), o.fig false = no Didi.
function sheetCard(topic,lineId,o){o=o||{};
  const pg=mkPage(cardsEl),T=(o.t0!==undefined?o.t0:LS(lineId)),E=(o.t0!==undefined?DUR:LE(lineId));
  pg.div.style.backgroundColor=PAPER;pg.div.style.backgroundImage=BGL;
  tl.fromTo(pg.div,{opacity:0},{opacity:1,duration:0.001,immediateRender:true},T-0.01);
  const head=topic+' ki',slide=Math.max(0.1,Math.min(0.5,DUR-1/30-T));
  const card=document.createElement('div');card.className='card';
  card.style.cssText='left:90px;top:390px;width:900px;height:460px';
  card.innerHTML='<div style="font-size:'+fitFont(head,100,800)+'px;margin-top:52px;line-height:1">'+richHTML(head)+'</div>'
    +'<div style="font-size:132px;margin-top:10px;line-height:1;color:'+RED+'">free sheet</div>'
    +'<div style="font-size:76px;margin-top:30px;line-height:1;color:'+BLUE+'">link bio mein</div>';
  pg.lab.appendChild(card);gsap.set(card,{y:1000});
  tl.fromTo(card,{y:1000},{y:0,duration:slide,ease:'power3.out',immediateRender:false},T);
  // the paper plane flies in above the card's top-right corner on a dashed trail, then bobs
  const pl=el('g',{},pg.svg);gsap.set(pl,{x:860,y:300});
  const trail=P(pg,'M560 350 Q660 260 760 312 Q800 332 828 312',{stroke:PENCIL,sw:6});trail.setAttribute('stroke-dasharray','16 14');
  const body=P({svg:pl},'M-70 26 L70 -34 L-22 46 Z M70 -34 L-30 18 L-20 62 L4 34',{stroke:INK,sw:7,fill:'#fff'});
  body.setAttribute('fill-opacity',0);
  const tp=T+slide;gsap.set(trail,{opacity:0});tl.set(trail,{opacity:1},tp);
  draw(body,tp+0.05,0.35);fillIn(body,tp+0.35,0.15);
  const bob=Math.max(0,DUR-(tp+0.5)),n=Math.floor(bob/0.6);
  if(n>0)tl.fromTo(pl,{y:300},{y:288,duration:0.6,ease:'sine.inOut',yoyo:true,repeat:n-1,immediateRender:false},tp+0.5);
  if(o.fig!==false){
    const D=mkFig(pg,{kind:'didi',x:520,y:1450,s:1.2});drawFig(D,T+0.05);
    mv(D.armA,T+slide,0.3,{rotation:-116},'back.out(1.6)');
    speakOn([[T,DUR]])(D,T+0.1,E);}
  (finish._skip=finish._skip||[]).push(lineId);
  return pg;}

// ---------- captions: Poppins pill, 1-4 words a chunk, yellow marker swipes each word as it is spoken ----------
function captions(words,o){o=o||{};words=words||WORDS;finish._c=true;
  const maxChars=o.maxChars||19,maxWords=o.maxWords||4;
  const caps=document.getElementById('caps'),chunks=[];
  let cur=[];const chars=a=>a.reduce((s,w)=>s+w.w.length,0)+Math.max(0,a.length-1);
  for(const w of words){
    if(cur.length&&chars(cur.concat([w]))>maxChars){chunks.push(cur);cur=[];}
    cur.push(w);
    if(/[.,?:!]$/.test(w.w)||cur.length>=maxWords){chunks.push(cur);cur=[];}
  }
  if(cur.length)chunks.push(cur);
  chunks.forEach((ch,ci)=>{
    const s0=ch[0].start,lastE=ch[ch.length-1].end,nx=chunks[ci+1]?chunks[ci+1][0].start:1e9;
    const e=Math.min((nx-lastE<0.4)?nx-0.01:lastE+0.12,DUR-0.04);
    const slot=document.createElement('div');slot.className='slot';
    const pill=document.createElement('div');pill.className='pill';
    const marks=[];
    ch.forEach((w,i)=>{
      const sp=document.createElement('span');sp.className='w';
      const mk=document.createElement('span');mk.className='mk';sp.appendChild(mk);
      sp.appendChild(document.createTextNode(w.w));pill.appendChild(sp);
      if(i<ch.length-1)pill.appendChild(document.createTextNode(' '));
      marks.push(mk);
    });
    slot.appendChild(pill);caps.appendChild(slot);
    tl.set(slot,{visibility:'visible'},s0);tl.set(slot,{visibility:'hidden'},e);
    tl.fromTo(pill,{opacity:0,scale:0.92},{opacity:1,scale:1,duration:0.12,ease:'power2.out'},s0);
    tl.fromTo(pill,{opacity:1},{opacity:0,duration:0.06,immediateRender:false},e-0.06);
    ch.forEach((w,i)=>{
      tl.fromTo(marks[i],{scaleX:0,opacity:1,transformOrigin:'0% 50%'},{scaleX:1,duration:Math.min(0.12,Math.max(0.05,w.end-w.start)),ease:'power2.out'},w.start);
      tl.fromTo(marks[i],{opacity:1},{opacity:0,duration:0.05,immediateRender:false},Math.max(w.end,w.start+0.13));
    });
  });
}
// finish(): called by the page after scenes.js; builds captions (unless scenes.js already did) and registers the timeline
function finish(){
  if(!finish._c)captions(WORDS.filter(w=>!(finish._skip||[]).includes(w.line)));
  window.__timelines=window.__timelines||{};
  window.__timelines["main"]=tl;
}
