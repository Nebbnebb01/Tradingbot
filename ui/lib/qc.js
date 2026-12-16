/* ===== QUANT CORE – felles rendering-bibliotek ===== */
const QC = (() => {

/* deterministisk random slik at hvert bilde ser likt ut hver gang */
let _s = 1337;
function rnd(){ _s = (_s*1664525 + 1013904223) % 4294967296; return _s/4294967296; }
function seed(n){ _s = n>>>0; }

function rgba(hex,a){
  const n = parseInt(hex.slice(1),16);
  return `rgba(${n>>16&255},${n>>8&255},${n&255},${a})`;
}

/* ---------- implisitt hjerneform (metaballs + gyri-folder) ---------- */
function ell(x,y,z,cx,cy,cz,rx,ry,rz){
  const a=(x-cx)/rx, b=(y-cy)/ry, c=(z-cz)/rz;
  return Math.sqrt(a*a+b*b+c*c)-1;
}
function smin(a,b,k){
  const h=Math.max(0,Math.min(1,0.5+0.5*(b-a)/k));
  return b*(1-h)+a*h - k*h*(1-h);
}
function foldField(x,y,z){
  const fold = 0.050*Math.sin(9.1*x+0.4)*Math.sin(7.8*y+0.7)*Math.sin(7.1*z)
             + 0.030*Math.sin(14.5*y+2.1)*Math.cos(12.2*z+0.6)
             + 0.020*Math.cos(16.0*x+1.3)*Math.sin(11.0*z);
  // longitudinell fissur langs midtlinjen
  const crease = 0.115*Math.exp(-(x*x)/0.0085)*Math.max(0,Math.min(1,(y+0.15)*2.2));
  return fold + crease;
}
function brainField(x,y,z){
  // to avlange hemisfærer
  const L = ell(x,y,z,-0.38,0.06,0.00, 0.46,0.60,0.98);
  const R = ell(x,y,z, 0.38,0.06,0.00, 0.46,0.60,0.98);
  // tinninglapper
  const TL= ell(x,y,z,-0.50,-0.40,0.18, 0.28,0.26,0.56);
  const TR= ell(x,y,z, 0.50,-0.40,0.18, 0.28,0.26,0.56);
  // lillehjerne
  const C = ell(x,y,z, 0.0,-0.54,-0.66, 0.50,0.26,0.34);
  // hjernestamme
  const S = ell(x,y,z, 0.0,-0.80,-0.30, 0.16,0.40,0.18);
  let d = smin(L,R,0.16);
  d = smin(d,TL,0.16); d = smin(d,TR,0.16);
  d = smin(d,C,0.09);
  d = smin(d,S,0.08);
  // gyri / furer
  return d + foldField(x,y,z);
}
function makeBrain(n, shell){
  shell = shell||0.022;
  const pts=[]; let guard=0;
  while(pts.length<n && guard<n*120){
    guard++;
    const x=(rnd()*2-1)*1.35, y=(rnd()*2-1)*1.35, z=(rnd()*2-1)*1.35;
    const d=brainField(x,y,z);
    if(Math.abs(d)<shell){
      pts.push({x,y,z,
        k: rnd(),                       // fargevariasjon
        p: rnd()*Math.PI*2});           // pulsfase
    }
  }
  return pts;
}


/* ---------- fiberkurver som følger hjerneoverflaten ---------- */
function grad(x,y,z){
  const e=0.012, f=brainField;
  return [ (f(x+e,y,z)-f(x-e,y,z))/(2*e),
           (f(x,y+e,z)-f(x,y-e,z))/(2*e),
           (f(x,y,z+e)-f(x,y,z-e))/(2*e) ];
}
function snap(p){
  for(let k=0;k<5;k++){
    const v=brainField(p[0],p[1],p[2]);
    const g=grad(p[0],p[1],p[2]);
    const m=g[0]*g[0]+g[1]*g[1]+g[2]*g[2];
    if(m<1e-5) break;
    let sx=g[0]*v/m, sy=g[1]*v/m, sz=g[2]*v/m;
    const sl=Math.hypot(sx,sy,sz), cap=0.05;
    if(sl>cap){ sx*=cap/sl; sy*=cap/sl; sz*=cap/sl; }
    p[0]-=sx; p[1]-=sy; p[2]-=sz;
  }
  return p;
}
function makeFibers(nCurves, steps, stepLen){
  steps=steps||44; stepLen=stepLen||0.042;
  const curves=[]; let guard=0;
  while(curves.length<nCurves && guard<nCurves*40){
    guard++;
    let p=[(rnd()*2-1)*1.3,(rnd()*2-1)*1.1,(rnd()*2-1)*1.3];
    if(Math.abs(brainField(p[0],p[1],p[2]))>0.35) continue;
    p=snap(p);
    if(Math.abs(brainField(p[0],p[1],p[2]))>0.02) continue;
    // starttangent
    const g=grad(p[0],p[1],p[2]);
    const gl=Math.hypot(g[0],g[1],g[2])||1;
    const n=[g[0]/gl,g[1]/gl,g[2]/gl];
    let d=[rnd()*2-1,rnd()*2-1,rnd()*2-1];
    let dn=d[0]*n[0]+d[1]*n[1]+d[2]*n[2];
    d=[d[0]-n[0]*dn,d[1]-n[1]*dn,d[2]-n[2]*dn];
    let dl=Math.hypot(d[0],d[1],d[2])||1; d=[d[0]/dl,d[1]/dl,d[2]/dl];
    const sgn = rnd()<0.5?-1:1;
    const jit = 0.055;
    const pts=[];
    for(let i=0;i<steps;i++){
      pts.push({x:p[0],y:p[1],z:p[2]});
      // flaten sin normal
      const g2=grad(p[0],p[1],p[2]);
      const l2=Math.hypot(g2[0],g2[1],g2[2])||1;
      const nn=[g2[0]/l2,g2[1]/l2,g2[2]/l2];
      // gradient til foldefeltet, projisert ned i flaten
      const e=0.014;
      let gf=[(foldField(p[0]+e,p[1],p[2])-foldField(p[0]-e,p[1],p[2])),
              (foldField(p[0],p[1]+e,p[2])-foldField(p[0],p[1]-e,p[2])),
              (foldField(p[0],p[1],p[2]+e)-foldField(p[0],p[1],p[2]-e))];
      const gn=gf[0]*nn[0]+gf[1]*nn[1]+gf[2]*nn[2];
      gf=[gf[0]-nn[0]*gn, gf[1]-nn[1]*gn, gf[2]-nn[2]*gn];
      const gl2=Math.hypot(gf[0],gf[1],gf[2]);
      if(gl2>1e-5){
        // langs furen = på tvers av gradienten
        let cand=[nn[1]*gf[2]-nn[2]*gf[1], nn[2]*gf[0]-nn[0]*gf[2], nn[0]*gf[1]-nn[1]*gf[0]];
        const cl=Math.hypot(cand[0],cand[1],cand[2])||1;
        cand=[cand[0]/cl*sgn,cand[1]/cl*sgn,cand[2]/cl*sgn];
        if(cand[0]*d[0]+cand[1]*d[1]+cand[2]*d[2] < 0) cand=[-cand[0],-cand[1],-cand[2]];
        d=[d[0]*0.25+cand[0]*0.75+(rnd()-0.5)*jit,
           d[1]*0.25+cand[1]*0.75+(rnd()-0.5)*jit,
           d[2]*0.25+cand[2]*0.75+(rnd()-0.5)*jit];
      }
      let pr=d[0]*nn[0]+d[1]*nn[1]+d[2]*nn[2];
      d=[d[0]-nn[0]*pr,d[1]-nn[1]*pr,d[2]-nn[2]*pr];
      const dl2=Math.hypot(d[0],d[1],d[2])||1; d=[d[0]/dl2,d[1]/dl2,d[2]/dl2];
      const prev=[p[0],p[1],p[2]];
      p=snap([p[0]+d[0]*stepLen, p[1]+d[1]*stepLen, p[2]+d[2]*stepLen]);
      const jump=Math.hypot(p[0]-prev[0],p[1]-prev[1],p[2]-prev[2]);
      if(jump>stepLen*2.2) break;
      if(Math.abs(brainField(p[0],p[1],p[2]))>0.03) break;
      if(Math.hypot(p[0],p[1],p[2])>1.9) break;
    }
    if(pts.length>7) curves.push({pts, k:rnd(), ph:rnd()*6.2832});
  }
  return curves;
}
function drawFibers(ctx, curves, o){
  const {cx,cy,scale,rotY,rotX,dist=3.2,palette,alpha=1,t=0,active=[]} = o;
  const focal=scale;
  const prepared = curves.map(c=>{
    const pr=c.pts.map(p=>project(p,rotY,rotX,dist,focal,cx,cy));
    let mz=0; for(const q of pr) mz+=q.z; mz/=pr.length;
    return {pr,mz,k:c.k,ph:c.ph};
  }).sort((a,b)=>b.mz-a.mz);
  for(const c of prepared){
    const dn = Math.max(0,Math.min(1,(1.25-c.mz)/2.5));
    const br = Math.pow(dn,2.0);
    let col=palette.base;
    if(c.k>0.955) col=palette.hot; else if(c.k>0.84) col=palette.alt;
    // linje
    ctx.lineWidth=0.5+1.0*br;
    ctx.strokeStyle=rgba(col,(0.05+0.42*br)*alpha);
    ctx.beginPath();
    c.pr.forEach((q,i)=> i?ctx.lineTo(q.sx,q.sy):ctx.moveTo(q.sx,q.sy));
    ctx.stroke();
    // noder
    const pulse = 0.5+0.5*Math.sin(t*1.6+c.ph);
    for(let i=0;i<c.pr.length;i+=3){
      const q=c.pr[i];
      ctx.fillStyle=rgba(col,(0.06+0.60*br)*alpha);
      ctx.beginPath(); ctx.arc(q.sx,q.sy,0.35+0.85*br,0,6.2832); ctx.fill();
    }
    if(c.k>0.972 && br>0.45){
      const i=Math.floor(pulse*(c.pr.length-1)), q=c.pr[i];
      ctx.fillStyle=rgba('#ffffff',0.85*alpha*br);
      ctx.beginPath(); ctx.arc(q.sx,q.sy,1.5,0,6.2832); ctx.fill();
      ctx.fillStyle=rgba(palette.hot,0.22*alpha*br);
      ctx.beginPath(); ctx.arc(q.sx,q.sy,6,0,6.2832); ctx.fill();
    }
  }
}

/* ---------- 3D-projeksjon ---------- */
function project(p, rotY, rotX, dist, focal, cx, cy){
  const cy1=Math.cos(rotY), sy1=Math.sin(rotY);
  let x=p.x*cy1 - p.z*sy1;
  let z=p.x*sy1 + p.z*cy1;
  const my=-p.y;
  const cx1=Math.cos(rotX), sx1=Math.sin(rotX);
  let y=my*cx1 - z*sx1;
  z = my*sx1 + z*cx1;
  const s = focal/(dist+z);
  return {sx:cx+x*s, sy:cy+y*s, s, z};
}

/* ---------- hjerne-renderer ---------- */
function drawBrain(ctx, pts, links, o){
  const {cx,cy,scale,rotY,rotX,dist=3.4,alpha=1,palette} = o;
  const focal = scale;
  const proj = pts.map(p=>project(p,rotY,rotX,dist,focal,cx,cy));
  // forbindelser
  if(links){
    ctx.lineWidth=0.55;
    for(const [i,j,w] of links){
      const a=proj[i], b=proj[j];
      if(a.z>0.35||b.z>0.35) continue;
      ctx.strokeStyle=rgba(palette.link, 0.055*w*alpha);
      ctx.beginPath(); ctx.moveTo(a.sx,a.sy); ctx.lineTo(b.sx,b.sy); ctx.stroke();
    }
  }
  // punkter: bakerst først
  const idx = proj.map((p,i)=>i).sort((a,b)=>proj[b].z-proj[a].z);
  for(const i of idx){
    const p=proj[i], src=pts[i];
    const depth = (p.s - focal/(dist+1.3)) / (focal/(dist-1.3) - focal/(dist+1.3));
    const d = Math.max(0.05,Math.min(1,depth));
    let col = palette.base;
    if(src.k>0.972) col=palette.hot;
    else if(src.k>0.900) col=palette.alt;
    const r = (0.32+0.85*d) * (src.k>0.972?1.7:1);
    const a = alpha*(0.10+0.85*d*d)*(src.k>0.972?1.5:1);
    ctx.fillStyle=rgba(col,Math.min(1,a));
    ctx.beginPath(); ctx.arc(p.sx,p.sy,r,0,6.2832); ctx.fill();
    if(src.k>0.9935){
      ctx.fillStyle=rgba(col,0.07*alpha*d);
      ctx.beginPath(); ctx.arc(p.sx,p.sy,r*3.4,0,6.2832); ctx.fill();
    }
  }
  return proj;
}
function makeLinks(pts, count, maxd){
  maxd=maxd||0.3;
  const links=[]; let g=0;
  while(links.length<count && g<count*60){
    g++;
    const i=(rnd()*pts.length)|0, j=(rnd()*pts.length)|0;
    if(i===j) continue;
    const a=pts[i],b=pts[j];
    const d=Math.hypot(a.x-b.x,a.y-b.y,a.z-b.z);
    if(d<maxd) links.push([i,j,1-d/maxd]);
  }
  return links;
}

/* ---------- holografisk ATLAS-figur ---------- */
/* tilspisset kapsel: lem med runde ender */
function capsule(p,x1,y1,r1,x2,y2,r2){
  const dx=x2-x1, dy=y2-y1, L=Math.hypot(dx,dy);
  const ang=Math.atan2(dy,dx), a=ang+Math.PI/2;
  p.moveTo(x1+Math.cos(a)*r1, y1+Math.sin(a)*r1);
  p.lineTo(x2+Math.cos(a)*r2, y2+Math.sin(a)*r2);
  p.arc(x2,y2,r2,a,a+Math.PI);
  p.lineTo(x1-Math.cos(a)*r1, y1-Math.sin(a)*r1);
  p.arc(x1,y1,r1,a+Math.PI,a+Math.PI*2);
  p.closePath();
  return p;
}

function atlasParts(W,H){
  const cx=W/2, u=H/100;
  const A={
    cx, u,
    headY:14*u, headRx:6.0*u, headRy:7.4*u,
    shY:30*u, shW:12.6*u,
    chestY:40*u, waistY:58*u, waistW:7.0*u,
    hipY:71*u, hipW:9.2*u, fadeY:84*u,
    elbow:[17.0*u,51*u], hand:[16.0*u,70*u]
  };
  // hode
  const head=new Path2D();
  head.ellipse(cx,A.headY,A.headRx,A.headRy,0,0,6.2832);
  // hals
  const neck=new Path2D();
  capsule(neck,cx,A.headY+5.6*u,2.5*u,cx,A.shY-1.5*u,3.4*u);
  // torso
  const torso=new Path2D();
  torso.moveTo(cx-A.shW*0.86, A.shY-1.2*u);
  torso.quadraticCurveTo(cx-A.shW, A.shY+1.0*u, cx-A.shW*0.80, A.shY+6.0*u);
  torso.quadraticCurveTo(cx-10.2*u, A.chestY+4*u, cx-A.waistW, A.waistY);
  torso.quadraticCurveTo(cx-A.hipW*0.96, A.hipY-5*u, cx-A.hipW, A.hipY);
  torso.lineTo(cx-A.hipW*0.80, A.fadeY);
  torso.lineTo(cx+A.hipW*0.80, A.fadeY);
  torso.lineTo(cx+A.hipW, A.hipY);
  torso.quadraticCurveTo(cx+A.hipW*0.96, A.hipY-5*u, cx+A.waistW, A.waistY);
  torso.quadraticCurveTo(cx+10.2*u, A.chestY+4*u, cx+A.shW*0.80, A.shY+6.0*u);
  torso.quadraticCurveTo(cx+A.shW, A.shY+1.0*u, cx+A.shW*0.86, A.shY-1.2*u);
  torso.quadraticCurveTo(cx, A.shY-4.6*u, cx-A.shW*0.86, A.shY-1.2*u);
  torso.closePath();
  // armer
  const arms=new Path2D();
  for(const s of [-1,1]){
    capsule(arms, cx+s*A.shW*0.90, A.shY+1.6*u, 3.5*u, cx+s*A.elbow[0], A.elbow[1], 2.5*u);
    capsule(arms, cx+s*A.elbow[0], A.elbow[1], 2.5*u, cx+s*A.hand[0], A.hand[1], 1.8*u);
  }
  return {head,neck,torso,arms,A};
}

function drawAtlas(ctx,W,H,o){
  const {t,col,glow,scan=true,dim=1} = o;
  const P=atlasParts(W,H), A=P.A, u=A.u;
  const body=new Path2D();
  body.addPath(P.torso); body.addPath(P.arms); body.addPath(P.neck);
  const full=new Path2D(); full.addPath(body); full.addPath(P.head);

  ctx.save();
  // aura
  const g=ctx.createRadialGradient(A.cx,H*0.40,8,A.cx,H*0.40,H*0.60);
  g.addColorStop(0,rgba(glow,0.20*dim)); g.addColorStop(0.55,rgba(glow,0.05*dim)); g.addColorStop(1,rgba(glow,0));
  ctx.fillStyle=g; ctx.fillRect(0,0,W,H);

  // kropp: fyll + skanlinjer
  ctx.save(); ctx.clip(full);
  const fg=ctx.createLinearGradient(0,H*0.10,0,H*0.88);
  fg.addColorStop(0,rgba(col,0.34*dim)); fg.addColorStop(0.5,rgba(col,0.17*dim)); fg.addColorStop(1,rgba(col,0.02*dim));
  ctx.fillStyle=fg; ctx.fillRect(0,0,W,H);
  if(scan){
    ctx.lineWidth=1;
    for(let y=0;y<H;y+=3){
      const w=0.13+0.15*Math.sin(y*0.07+t*1.3);
      ctx.strokeStyle=rgba(col,w*0.62*dim);
      ctx.beginPath(); ctx.moveTo(0,y+0.5); ctx.lineTo(W,y+0.5); ctx.stroke();
    }
    const by=((t*0.14)%1)*H;
    const bg=ctx.createLinearGradient(0,by-H*0.06,0,by+H*0.06);
    bg.addColorStop(0,rgba(col,0)); bg.addColorStop(0.5,rgba(col,0.26*dim)); bg.addColorStop(1,rgba(col,0));
    ctx.fillStyle=bg; ctx.fillRect(0,by-H*0.06,W,H*0.12);
  }
  // indre struktur: ryggsøyle + ribber av lys
  ctx.strokeStyle=rgba(col,0.30*dim); ctx.lineWidth=1.2;
  ctx.beginPath(); ctx.moveTo(A.cx,A.shY); ctx.lineTo(A.cx,A.hipY); ctx.stroke();
  for(let i=0;i<6;i++){
    const y=A.shY+6*u+i*4.4*u, w=(9.6-i*0.55)*u;
    ctx.strokeStyle=rgba(col,(0.22-i*0.02)*dim); ctx.lineWidth=1;
    ctx.beginPath(); ctx.moveTo(A.cx-w,y); ctx.quadraticCurveTo(A.cx,y+2.1*u,A.cx+w,y); ctx.stroke();
  }
  ctx.restore();

  // kontur
  ctx.save();
  ctx.shadowColor=rgba(glow,0.9); ctx.shadowBlur=14;
  ctx.strokeStyle=rgba(col,0.80*dim); ctx.lineWidth=1.45;
  ctx.stroke(P.torso); ctx.stroke(P.arms); ctx.stroke(P.neck); ctx.stroke(P.head);
  ctx.shadowBlur=26; ctx.strokeStyle=rgba(glow,0.30*dim);
  ctx.stroke(P.torso); ctx.stroke(P.arms); ctx.stroke(P.head);
  ctx.restore();

  // visir
  ctx.save();
  ctx.clip(P.head);
  const vy=A.headY+0.4*u;
  const vg=ctx.createLinearGradient(A.cx-A.headRx,0,A.cx+A.headRx,0);
  vg.addColorStop(0,rgba(col,0)); vg.addColorStop(0.5,rgba('#e2fbf7',0.80*dim)); vg.addColorStop(1,rgba(col,0));
  ctx.fillStyle=vg;
  ctx.shadowColor=rgba(glow,1); ctx.shadowBlur=12;
  ctx.fillRect(A.cx-A.headRx,vy-0.55*u,A.headRx*2,1.1*u);
  ctx.restore();

  // brystkjerne
  const cg=ctx.createRadialGradient(A.cx,A.chestY,0,A.cx,A.chestY,7*u);
  cg.addColorStop(0,rgba('#ffffff',0.55*dim)); cg.addColorStop(0.25,rgba(col,0.42*dim)); cg.addColorStop(1,rgba(col,0));
  ctx.fillStyle=cg; ctx.beginPath(); ctx.arc(A.cx,A.chestY,7*u,0,6.2832); ctx.fill();

  // hologrammet løser seg opp nederst
  ctx.globalCompositeOperation='destination-out';
  const fade=ctx.createLinearGradient(0,A.hipY-3*u,0,A.fadeY+1*u);
  fade.addColorStop(0,'rgba(0,0,0,0)'); fade.addColorStop(1,'rgba(0,0,0,1)');
  ctx.fillStyle=fade; ctx.fillRect(0,A.hipY-3*u,W,H-(A.hipY-3*u));
  ctx.globalCompositeOperation='source-over';

  ctx.restore();
  return A;
}

/* energiringer rundt figuren */
function drawRings(ctx,cx,cy,rx,ry,t,col,n,alpha){
  for(let i=0;i<n;i++){
    const ph=t*0.5+i*0.9;
    const k=0.86+0.14*Math.sin(ph);
    ctx.strokeStyle=rgba(col,(0.10+0.16*(0.5+0.5*Math.sin(ph)))*(alpha||1));
    ctx.lineWidth=i===0?1.6:1;
    ctx.beginPath(); ctx.ellipse(cx,cy,rx*k,ry*k,0,0,6.2832); ctx.stroke();
  }
}

/* ---------- sparkline ---------- */
function spark(ctx,W,H,data,col,fill){
  const min=Math.min(...data), max=Math.max(...data), r=(max-min)||1;
  const px=i=>i/(data.length-1)*W, py=v=>H-6-((v-min)/r)*(H-14);
  ctx.beginPath();
  data.forEach((v,i)=> i?ctx.lineTo(px(i),py(v)):ctx.moveTo(px(i),py(v)));
  if(fill){
    ctx.save(); ctx.lineTo(W,H); ctx.lineTo(0,H); ctx.closePath();
    const g=ctx.createLinearGradient(0,0,0,H);
    g.addColorStop(0,rgba(col,0.28)); g.addColorStop(1,rgba(col,0));
    ctx.fillStyle=g; ctx.fill(); ctx.restore();
  }
  ctx.beginPath();
  data.forEach((v,i)=> i?ctx.lineTo(px(i),py(v)):ctx.moveTo(px(i),py(v)));
  ctx.strokeStyle=rgba(col,0.95); ctx.lineWidth=1.6;
  ctx.shadowColor=rgba(col,0.7); ctx.shadowBlur=7; ctx.stroke(); ctx.shadowBlur=0;
  const lx=px(data.length-1), ly=py(data[data.length-1]);
  ctx.fillStyle=rgba(col,1); ctx.beginPath(); ctx.arc(lx,ly,2.4,0,6.2832); ctx.fill();
}
function walk(n,start,vol,drift){
  const a=[]; let v=start;
  for(let i=0;i<n;i++){ v += (rnd()-0.5)*vol + (drift||0); a.push(v); }
  return a;
}

/* høy-DPI canvas */
function hidpi(cv){
  const r=cv.getBoundingClientRect();
  const d=window.devicePixelRatio||1;
  cv.width=Math.round(r.width*d); cv.height=Math.round(r.height*d);
  const c=cv.getContext('2d'); c.scale(d,d);
  return {ctx:c,W:r.width,H:r.height};
}

return {rnd,seed,rgba,project,foldField,makeFibers,drawFibers,capsule,atlasParts,makeBrain,makeLinks,drawBrain,project,drawAtlas,drawRings,spark,walk,hidpi,brainField};
})();

/* ===== MOLEKYL-RENDERER: kuler med dybdeskarphet ===== */
QC.mix=function(hex,target,amt){
  const n=parseInt(hex.slice(1),16), t=parseInt(target.slice(1),16);
  const r=Math.round((n>>16&255)*(1-amt)+(t>>16&255)*amt);
  const g=Math.round((n>>8&255)*(1-amt)+(t>>8&255)*amt);
  const b=Math.round((n&255)*(1-amt)+(t&255)*amt);
  return 'rgb('+r+','+g+','+b+')';
};
QC.ball=function(ctx,x,y,r,col,lit){
  if(r<0.3) return;
  const g=ctx.createRadialGradient(x-r*0.38,y-r*0.42,r*0.05,x,y,r*1.05);
  g.addColorStop(0, QC.mix(col,'#ffffff',0.56*lit));
  g.addColorStop(0.32, QC.mix(col,'#ffffff',0.13*lit));
  g.addColorStop(0.70, col);
  g.addColorStop(1, QC.mix(col,'#00040c',0.62));
  ctx.fillStyle=g;
  ctx.beginPath(); ctx.arc(x,y,r,0,6.2832); ctx.fill();
};

/* bygger dobbelheliksen: to ryggstrenger + fargede trinn */
QC.makeHelix=function(o){
  const {rungs, turns, radius, height, grooveDeg=136, seq} = o;
  const atoms=[];
  const aOf=t=> t*turns*Math.PI*2;
  const yOf=t=> (t-0.5)*height;
  // ryggstrenger
  const steps=rungs*9;
  for(let i=0;i<=steps;i++){
    const t=i/steps, a=aOf(t), y=yOf(t);
    const gap=o.gapAt && t>o.gapAt[0] && t<o.gapAt[1];
    const reg = o.regime ? o.regime(t) : '#13cfbb';
    atoms.push({x:Math.cos(a)*radius, y, z:Math.sin(a)*radius,
      r:0.082, col:gap?'#0e2029':reg, base:gap?'#0e2029':reg, t:t,
      kind:'bbA', lit:gap?0.3:1, baseLit:gap?0.3:1, shape:'sq'});
    const b=a+grooveDeg*Math.PI/180;
    const jx=(QC.rnd()-0.5)*0.05, jz=(QC.rnd()-0.5)*0.05;
    atoms.push({x:Math.cos(b)*radius+jx, y:y+(QC.rnd()-0.5)*0.03, z:Math.sin(b)*radius+jz,
      r:0.086*(0.80+QC.rnd()*0.46), col:gap?'#111726':QC.lerpHex(reg,'#15256e',0.52),
      base:gap?'#111726':QC.lerpHex(reg,'#15256e',0.52), t:t,
      kind:'bbB', lit:gap?0.3:1, baseLit:gap?0.3:1});
  }
  // trinn
  for(let i=0;i<rungs;i++){
    const t=(i+0.5)/rungs, a=aOf(t), y=yOf(t);
    if(o.gapAt && t>o.gapAt[0] && t<o.gapAt[1]) continue;
    const b=a+grooveDeg*Math.PI/180;
    const p1={x:Math.cos(a)*radius, z:Math.sin(a)*radius};
    const p2={x:Math.cos(b)*radius, z:Math.sin(b)*radius};
    const ev=seq[i%seq.length];
    const n=15;
    for(let k=1;k<n;k++){
      const f=k/n;
      const col = f<0.44 ? ev.src : (f>0.56 ? ev.out : '#7f94b4');
      const rr = (f<0.44||f>0.56) ? 0.058 : 0.042;
      atoms.push({x:p1.x+(p2.x-p1.x)*f, y:y+(f-0.5)*0.04, z:p1.z+(p2.z-p1.z)*f,
        r:rr, col, base:col, f:f, t:t, kind:'rung', rung:i, lit:1, baseLit:1, hot:ev.hot});
    }
  }
  return atoms;
};

/* tegner atomer med z-sortering og dybdeskarphet i lag */
QC.drawMolecule=function(ctx,W,H,atoms,o){
  const {cx,cy,scale,rotY,rotX,rotZ=0,dist=6,focusZ=0,dof=1.6,slabs=7,fit=false} = o;
  const cs=Math.cos(rotZ), sn=Math.sin(rotZ);
  const raw=atoms.map(a=>{
    const p=QC.project(a,rotY,rotX,dist,scale,0,0);
    return {rx:p.sx*cs-p.sy*sn, ry:p.sx*sn+p.sy*cs, s:p.s, z:p.z, a};
  });
  let ox=0, oy=0;
  if(fit){
    let x0=1e9,x1=-1e9,y0=1e9,y1=-1e9;
    for(const p of raw){ if(p.rx<x0)x0=p.rx; if(p.rx>x1)x1=p.rx; if(p.ry<y0)y0=p.ry; if(p.ry>y1)y1=p.ry; }
    ox=-(x0+x1)/2; oy=-(y0+y1)/2;
  }
  const pr=raw.map(p=>({sx:cx+p.rx+ox, sy:cy+p.ry+oy, s:p.s, z:p.z, a:p.a}));
  let zmin=1e9,zmax=-1e9; for(const p of pr){ if(p.z<zmin)zmin=p.z; if(p.z>zmax)zmax=p.z; }
  const layers=[];
  for(let i=0;i<slabs;i++) layers.push([]);
  for(const p of pr){
    let f=(p.z-zmin)/((zmax-zmin)||1);
    let li=Math.min(slabs-1,Math.floor(f*slabs));
    layers[li].push(p);
  }
  const cv=document.createElement('canvas');
  const dpr=window.devicePixelRatio||1;
  cv.width=W*dpr; cv.height=H*dpr;
  const lc=cv.getContext('2d');
  const bl=document.createElement('canvas');
  bl.width=cv.width; bl.height=cv.height;
  const blc=bl.getContext('2d');
  for(let i=slabs-1;i>=0;i--){            // bakerst først
    const L=layers[i]; if(!L.length) continue;
    L.sort((a,b)=>b.z-a.z);
    lc.setTransform(dpr,0,0,dpr,0,0);
    lc.clearRect(0,0,W,H);
    for(const p of L){
      const zc=(p.z-zmin)/((zmax-zmin)||1);
      const fogged=QC.mix(p.a.col,'#02050e',Math.max(0,Math.min(0.70,(p.z-focusZ)*0.26+0.12)));
      const r=p.a.r*p.s;
      if(p.a.shape==='sq') QC.square(lc,p.sx,p.sy,r,fogged.startsWith('rgb(')?fogged:p.a.col,p.a.lit);
      else QC.ball(lc,p.sx,p.sy,r,fogged.startsWith('rgb(')?fogged:p.a.col,p.a.lit);
      if(r>3.4 && Math.abs(p.z-focusZ)<0.75){
        const sx=p.sx-r*0.42, sy=p.sy-r*0.46;
        lc.fillStyle='rgba(255,255,255,'+(0.30+0.30*(1-Math.abs(p.z-focusZ)/0.75)).toFixed(2)+')';
        lc.beginPath(); lc.arc(sx,sy,Math.max(0.5,r*0.16),0,6.2832); lc.fill();
      }
      if(p.a.hot && p.a.kind==='rung' && p.z<focusZ+0.35){
        lc.fillStyle=QC.rgba(p.a.col,0.085);
        lc.beginPath(); lc.arc(p.sx,p.sy,r*2.0,0,6.2832); lc.fill();
      }
    }
    const mz=(layers[i].reduce((s,p)=>s+p.z,0)/L.length);
    const blur=Math.min(13,Math.max(0,Math.abs(mz-focusZ)-0.25)*dof);
    ctx.save();
    ctx.filter = blur>0.4 ? 'blur('+blur.toFixed(1)+'px)' : 'none';
    ctx.drawImage(cv,0,0,cv.width,cv.height,0,0,W,H);
    ctx.restore();
    // samle opp til neon-glød; det som er i fokus lyser mest
    blc.save();
    blc.globalAlpha = Math.max(0.12, 1-blur/9);
    blc.drawImage(cv,0,0);
    blc.restore();
  }
  // neon: to glødepass, ett vidt og ett stramt
  ctx.save();
  ctx.globalCompositeOperation='lighter';
  ctx.filter='blur(26px)'; ctx.globalAlpha=0.34;
  ctx.drawImage(bl,0,0,bl.width,bl.height,0,0,W,H);
  ctx.filter='blur(8px)';  ctx.globalAlpha=0.21;
  ctx.drawImage(bl,0,0,bl.width,bl.height,0,0,W,H);
  ctx.filter='blur(2px)';  ctx.globalAlpha=0.11;
  ctx.drawImage(bl,0,0,bl.width,bl.height,0,0,W,H);
  ctx.restore();
  return pr;
};

/* ===== ATMOSFÆRE: bokeh, støv, regimefarge ===== */
QC.lerpHex=function(a,b,t){
  const A=parseInt(a.slice(1),16), B=parseInt(b.slice(1),16);
  const r=Math.round((A>>16&255)+((B>>16&255)-(A>>16&255))*t);
  const g=Math.round((A>>8&255)+((B>>8&255)-(A>>8&255))*t);
  const c=Math.round((A&255)+((B&255)-(A&255))*t);
  return '#'+((1<<24)+(r<<16)+(g<<8)+c).toString(16).slice(1);
};
/* markedsregime langs tidsaksen -> farge på ryggstrengen */
QC.regime=function(t){
  const K=[[0.00,'#0fb8a8'],[0.26,'#12c2c7'],[0.46,'#19a6ff'],
           [0.66,'#7c5cff'],[0.80,'#c13cf0'],[1.00,'#19a6ff']];
  for(let i=0;i<K.length-1;i++){
    if(t>=K[i][0] && t<=K[i+1][0]){
      const f=(t-K[i][0])/(K[i+1][0]-K[i][0]);
      const s=f*f*(3-2*f);
      return QC.lerpHex(K[i][1],K[i+1][1],s);
    }
  }
  return K[K.length-1][1];
};
QC.bokeh=function(ctx,W,H,o){
  const {count=56,seedN=5,palette,minR=18,maxR=140,alpha=1,blur=0}=o;
  QC.seed(seedN);
  ctx.save();
  if(blur) ctx.filter='blur('+blur+'px)';
  for(let i=0;i<count;i++){
    const x=QC.rnd()*W, y=QC.rnd()*H;
    const r=minR+Math.pow(QC.rnd(),1.8)*(maxR-minR);
    const col=palette[(QC.rnd()*palette.length)|0];
    const a=(0.040+QC.rnd()*0.105)*alpha;
    const g=ctx.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,QC.rgba(col,a*0.50));
    g.addColorStop(0.70,QC.rgba(col,a*0.80));
    g.addColorStop(0.92,QC.rgba(col,a*1.55));
    g.addColorStop(1,QC.rgba(col,0));
    ctx.fillStyle=g; ctx.beginPath(); ctx.arc(x,y,r,0,6.2832); ctx.fill();
  }
  ctx.restore();
};
QC.dust=function(ctx,W,H,o){
  const {count=260,seedN=9,palette,alpha=1}=o;
  QC.seed(seedN);
  ctx.save(); ctx.globalCompositeOperation='lighter';
  for(let i=0;i<count;i++){
    const x=QC.rnd()*W, y=QC.rnd()*H;
    const r=0.5+Math.pow(QC.rnd(),2.6)*2.8;
    const col=palette[(QC.rnd()*palette.length)|0];
    const a=(0.14+QC.rnd()*0.55)*alpha;
    ctx.fillStyle=QC.rgba(col,a);
    ctx.beginPath(); ctx.arc(x,y,r,0,6.2832); ctx.fill();
    if(r>2.0){ ctx.fillStyle=QC.rgba(col,a*0.16);
      ctx.beginPath(); ctx.arc(x,y,r*4.5,0,6.2832); ctx.fill(); }
  }
  ctx.restore();
};

/* ===== ORGANISK × DIGITALT ===== */
/* digital atomform: avrundet kvadrat med hard kant */
QC.square=function(ctx,x,y,r,col,lit){
  if(r<0.3) return;
  const s=r*1.80;
  const g=ctx.createLinearGradient(x-s/2,y-s/2,x+s/2,y+s/2);
  g.addColorStop(0, QC.mix(col,'#ffffff',0.52*lit));
  g.addColorStop(0.46, col);
  g.addColorStop(1, QC.mix(col,'#00040c',0.66));
  ctx.fillStyle=g;
  ctx.beginPath(); ctx.roundRect(x-s/2,y-s/2,s,s,Math.max(0.4,s*0.12)); ctx.fill();
  if(r>2.2){
    ctx.strokeStyle=QC.rgba('#ffffff',0.34*lit); ctx.lineWidth=Math.max(0.4,r*0.12);
    ctx.beginPath(); ctx.moveTo(x-s*0.32,y-s*0.42); ctx.lineTo(x+s*0.22,y-s*0.42); ctx.stroke();
  }
};

/* organiske tråder som vokser ut fra heliksen */
QC.makeTendrils=function(o){
  const {count=26,turns,radius,height,grooveDeg=140,steps=34,seedN=17}=o;
  QC.seed(seedN);
  const out=[];
  for(let i=0;i<count;i++){
    const t=rndSafe(), ang=t*turns*Math.PI*2 + (rndSafe()<0.5?0:grooveDeg*Math.PI/180);
    let p=[Math.cos(ang)*radius,(t-0.5)*height,Math.sin(ang)*radius];
    let d=[Math.cos(ang)*0.9+(rndSafe()-0.5)*0.5,(rndSafe()-0.5)*0.75,Math.sin(ang)*0.9+(rndSafe()-0.5)*0.5];
    let L=Math.hypot(d[0],d[1],d[2])||1; d=[d[0]/L,d[1]/L,d[2]/L];
    const pts=[], n=14+((rndSafe()*steps)|0), step=0.020+rndSafe()*0.022;
    const curl=[(rndSafe()-0.5)*0.16,(rndSafe()-0.5)*0.16,(rndSafe()-0.5)*0.16];
    for(let k=0;k<n;k++){
      pts.push({x:p[0],y:p[1],z:p[2]});
      d=[d[0]+curl[0],d[1]+curl[1],d[2]+curl[2]];
      const l2=Math.hypot(d[0],d[1],d[2])||1; d=[d[0]/l2,d[1]/l2,d[2]/l2];
      p=[p[0]+d[0]*step,p[1]+d[1]*step,p[2]+d[2]*step];
    }
    out.push({pts,k:rndSafe()});
  }
  function rndSafe(){ return QC.rnd(); }
  return out;
};
QC.drawTendrils=function(ctx,curves,o){
  const {cx,cy,scale,rotY,rotX,rotZ=0,dist=6,focusZ=0,palette,alpha=1,offx=0,offy=0}=o;
  const cs=Math.cos(rotZ), sn=Math.sin(rotZ);
  ctx.save(); ctx.lineCap='round';
  for(const c of curves){
    const pr=c.pts.map(p=>{
      const q=QC.project(p,rotY,rotX,dist,scale,0,0);
      return {x:cx+q.sx*cs-q.sy*sn+offx, y:cy+q.sx*sn+q.sy*cs+offy, s:q.s, z:q.z};
    });
    const col = c.k>0.66?palette[2] : c.k>0.33?palette[1] : palette[0];
    for(let i=1;i<pr.length;i++){
      const f=1-i/pr.length;
      const dep=Math.max(0,1-Math.abs(pr[i].z-focusZ)/2.2);
      ctx.strokeStyle=QC.rgba(col,0.42*f*f*alpha*(0.22+0.78*dep));
      ctx.lineWidth=Math.max(0.35,(0.5+2.6*f)*(pr[i].s*dist/scale));
      ctx.beginPath(); ctx.moveTo(pr[i-1].x,pr[i-1].y); ctx.lineTo(pr[i].x,pr[i].y); ctx.stroke();
    }
    const tip=pr[pr.length-1];
    ctx.fillStyle=QC.rgba(col,0.42*alpha);
    ctx.beginPath(); ctx.arc(tip.x,tip.y,1.5,0,6.2832); ctx.fill();
  }
  ctx.restore();
};

/* digitalt sekskantnett, maskert mot en myk ellipse */
QC.hexMesh=function(ctx,W,H,o){
  const {size=30,col='#19a6ff',alpha=0.11,cx=W/2,cy=H/2,rx=W*0.48,ry=H*0.52}=o;
  const cv=document.createElement('canvas'); const dpr=window.devicePixelRatio||1;
  cv.width=W*dpr; cv.height=H*dpr; const c=cv.getContext('2d'); c.scale(dpr,dpr);
  c.strokeStyle=QC.rgba(col,alpha); c.lineWidth=1;
  const h=size*Math.sqrt(3)/2;
  for(let row=-1,y=0; y<H+size; row++, y=row*h){
    const xo=(row%2)?size*0.75:0;
    for(let x=-size;x<W+size;x+=size*1.5){
      const px=x+xo, py=y;
      c.beginPath();
      for(let i=0;i<6;i++){
        const a=Math.PI/180*(60*i);
        const vx=px+size*0.5*Math.cos(a), vy=py+size*0.5*Math.sin(a);
        i?c.lineTo(vx,vy):c.moveTo(vx,vy);
      }
      c.closePath(); c.stroke();
    }
  }
  c.globalCompositeOperation='destination-in';
  const g=c.createRadialGradient(cx,cy,10,cx,cy,Math.max(rx,ry));
  g.addColorStop(0,'rgba(0,0,0,1)'); g.addColorStop(0.55,'rgba(0,0,0,.55)'); g.addColorStop(1,'rgba(0,0,0,0)');
  c.fillStyle=g; c.fillRect(0,0,W,H);
  ctx.drawImage(cv,0,0,cv.width,cv.height,0,0,W,H);
};

/* svevende datategn */
QC.glyphs=function(ctx,W,H,o){
  const {count=70,seedN=23,col='#5de8ff',alpha=1}=o;
  QC.seed(seedN);
  const set='0123456789ABCDEF';
  ctx.save();
  for(let i=0;i<count;i++){
    const x=QC.rnd()*W, y=QC.rnd()*H;
    const n=2+((QC.rnd()*4)|0);
    let s=''; for(let k=0;k<n;k++) s+=set[(QC.rnd()*16)|0];
    const sz=7+QC.rnd()*5;
    ctx.font='500 '+sz.toFixed(1)+'px "JetBrains Mono", monospace';
    ctx.fillStyle=QC.rgba(col,(0.05+QC.rnd()*0.16)*alpha);
    ctx.fillText(s,x,y);
  }
  ctx.restore();
};

/* kretsavstikkere fra den digitale strengen */
QC.circuitStubs=function(ctx,pts,o){
  const {col='#19d8ff',alpha=1,len=58,seedN=41,count=12}=o;
  QC.seed(seedN);
  ctx.save();
  const chosen=[];
  for(let i=0;i<count && pts.length;i++) chosen.push(pts[(QC.rnd()*pts.length)|0]);
  for(const p of chosen){
    const dir=QC.rnd()<0.5?-1:1, up=QC.rnd()<0.5?-1:1;
    const l1=len*(0.4+QC.rnd()*0.7), l2=len*(0.3+QC.rnd()*0.6);
    ctx.strokeStyle=QC.rgba(col,0.52*alpha); ctx.lineWidth=1.1;
    ctx.beginPath();
    ctx.moveTo(p.x,p.y); ctx.lineTo(p.x+dir*l1,p.y);
    ctx.lineTo(p.x+dir*l1, p.y+up*l2); ctx.stroke();
    const ex=p.x+dir*l1, ey=p.y+up*l2;
    ctx.fillStyle=QC.rgba(col,0.85*alpha);
    ctx.fillRect(ex-2.6,ey-2.6,5.2,5.2);
    ctx.fillStyle=QC.rgba(col,0.20*alpha);
    ctx.fillRect(ex-7,ey-7,14,14);
  }
  ctx.restore();
};

/* kretsavstikkere som ender i en navngitt modulpad — pynt som bærer data */
QC.circuitTaps=function(ctx,taps,o){
  const O=o||{}, alpha=O.alpha==null?1:O.alpha;
  const MONO='"JetBrains Mono", monospace';
  ctx.save(); ctx.textBaseline='alphabetic'; ctx.lineJoin='miter';
  for(const t of taps){
    const dir=t.dir||1, up=t.up||-1, d=t.dim?0.45:1;
    const l1=t.l1!=null?t.l1:22, l2=t.l2!=null?t.l2:34, l3=t.l3!=null?t.l3:14;
    const kx=t.x+dir*l1, ky=t.y+up*l2, ex=kx+dir*l3;
    if(t.dim) ctx.setLineDash([3,3]);
    ctx.strokeStyle=QC.rgba(t.col,0.34*alpha*d); ctx.lineWidth=1;
    ctx.beginPath();
    ctx.moveTo(t.x,t.y); ctx.lineTo(kx,t.y); ctx.lineTo(kx,ky); ctx.lineTo(ex,ky);
    ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle=QC.rgba(t.col,0.18*alpha*d);
    ctx.beginPath(); ctx.arc(t.x,t.y,6.5,0,6.2832); ctx.fill();
    ctx.fillStyle=QC.rgba(t.col,0.92*alpha*d);
    ctx.beginPath(); ctx.arc(t.x,t.y,2.0,0,6.2832); ctx.fill();
    ctx.fillRect(ex-1.7,ky-1.7,3.4,3.4);
    ctx.textAlign=dir>0?'left':'right';
    const tx=ex+dir*6;
    ctx.font='600 9px '+MONO;
    ctx.fillStyle=QC.rgba(t.col,0.95*alpha*d);
    ctx.fillText(t.label,tx,ky-1.5);
    ctx.font='400 9px '+MONO;
    ctx.fillStyle=QC.rgba(t.dim?'#8aa0b8':'#bed6eb',0.78*alpha*d);
    ctx.fillText(t.val,tx,ky+9.5);
  }
  ctx.restore();
};
