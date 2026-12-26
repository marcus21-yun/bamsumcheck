/* 밤숨체크 3D 침실 — 코드로 생성한 반투명 블루 글래스 실루엣 (외부 모델 없음). three.js MIT */
(function(){
if (!window.THREE || !document.getElementById('gl3d')) return;
try {
const q = new URLSearchParams(location.search);
let W = 960, H = 510;
const canvas = document.getElementById('gl3d');
const renderer = new THREE.WebGLRenderer({antialias:true, canvas, alpha:false, powerPreference:'high-performance'});
renderer.setPixelRatio(Math.min(2, window.devicePixelRatio||1));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.14;
renderer.outputColorSpace = THREE.SRGBColorSpace;

const scene = new THREE.Scene();
scene.background = new THREE.Color('#101729');
scene.fog = new THREE.Fog('#101729', 6.5, 13.5);
const camera = new THREE.PerspectiveCamera(34, W/H, 0.05, 50);

// ---------- procedural PBR textures (no external assets) ----------
function makeWoodTex(baseHex, grainHex){
  const c = document.createElement('canvas'); c.width = 256; c.height = 256;
  const ctx = c.getContext('2d');
  ctx.fillStyle = baseHex; ctx.fillRect(0,0,256,256);
  for(let y=0;y<256;y++){
    const v = Math.sin(y*0.18)*0.5 + Math.sin(y*0.07+1.7)*0.5;
    ctx.fillStyle = grainHex;
    ctx.globalAlpha = 0.06 + 0.07*Math.max(0, v);
    ctx.fillRect(0, y, 256, 1.5);
  }
  ctx.globalAlpha = 0.05;
  for(let i=0;i<60;i++){
    const x = (i*37)%256, y = (i*73)%256;
    ctx.fillRect(x, y, 42 + (i%28), 1);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function makeFabricBump(scale){
  const c = document.createElement('canvas'); c.width = 128; c.height = 128;
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#808080'; ctx.fillRect(0,0,128,128);
  for(let y=0;y<128;y+=2){
    ctx.fillStyle = (y%4===0) ? '#949494' : '#6c6c6c';
    ctx.fillRect(0, y, 128, 1);
  }
  for(let x=0;x<128;x+=2){
    ctx.fillStyle = (x%4===0) ? 'rgba(255,255,255,0.12)' : 'rgba(0,0,0,0.12)';
    ctx.fillRect(x, 0, 1, 128);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(scale||8, scale||8);
  return tex;
}

function makeSoftShadowTex(){
  const c = document.createElement('canvas'); c.width = 128; c.height = 128;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(64,64,12, 64,64,62);
  g.addColorStop(0, 'rgba(3,6,14,0.58)');
  g.addColorStop(0.55, 'rgba(3,6,14,0.26)');
  g.addColorStop(1, 'rgba(3,6,14,0)');
  ctx.fillStyle = g; ctx.fillRect(0,0,128,128);
  return new THREE.CanvasTexture(c);
}

// subtle procedural studio night environment for richer wood/fabric/glass reflections
try {
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color('#0e1526');
  const coolPanel = new THREE.Mesh(new THREE.PlaneGeometry(6,4), new THREE.MeshBasicMaterial({color:'#6ea8fe', side:THREE.DoubleSide}));
  coolPanel.position.set(3, 4, -2); coolPanel.lookAt(0,0,0); envScene.add(coolPanel);
  const warmOrb = new THREE.Mesh(new THREE.SphereGeometry(0.9, 16, 12), new THREE.MeshBasicMaterial({color:'#f7be76'}));
  warmOrb.position.set(-3.2, 1.8, -2.0); envScene.add(warmOrb);
  const fillPanel = new THREE.Mesh(new THREE.PlaneGeometry(5,3), new THREE.MeshBasicMaterial({color:'#2c3d63', side:THREE.DoubleSide}));
  fillPanel.position.set(1, 2.5, 4); fillPanel.lookAt(0,0,0); envScene.add(fillPanel);
  scene.environment = pmrem.fromScene(envScene, 0.05).texture;
  pmrem.dispose();
} catch(e){}

const woodTex = makeWoodTex('#5d3f30', '#2b1a12');
const slatWoodTex = makeWoodTex('#3a2923', '#1c120e');
const duvetBump = makeFabricBump(14);
const sheetBump = makeFabricBump(18);
const shadowTex = makeSoftShadowTex();

function roundedBox(w,h,d,r,seg){
  seg = seg||6;
  const g = new THREE.BoxGeometry(w,h,d,seg,seg,seg);
  const p = g.attributes.position, n = g.attributes.normal;
  const hw=Math.max(0,w/2-r), hh=Math.max(0,h/2-r), hd=Math.max(0,d/2-r);
  const v=new THREE.Vector3(), c=new THREE.Vector3();
  for(let i=0;i<p.count;i++){
    v.fromBufferAttribute(p,i);
    c.set(Math.max(-hw,Math.min(hw,v.x)), Math.max(-hh,Math.min(hh,v.y)), Math.max(-hd,Math.min(hd,v.z)));
    const dv=v.clone().sub(c);
    if(dv.lengthSq()>1e-10){ dv.normalize(); n.setXYZ(i,dv.x,dv.y,dv.z); v.copy(c).addScaledVector(dv,r); p.setXYZ(i,v.x,v.y,v.z); }
  }
  g.computeVertexNormals();
  return g;
}

// ---------- lighting ----------
scene.add(new THREE.HemisphereLight('#a9c2f5', '#2a2228', 1.15));
scene.add(new THREE.AmbientLight('#5b6d9e', 0.28));

const moon = new THREE.DirectionalLight('#9bc0f5', 1.85);
moon.position.set(2.3, 4.1, -1.2);
moon.target.position.set(-0.35, 0.55, 0);
moon.castShadow = true;
moon.shadow.mapSize.set(2048,2048);
Object.assign(moon.shadow.camera, {left:-3.6, right:3.6, top:3.6, bottom:-3.6, near:0.5, far:11});
moon.shadow.bias = -0.0004;
moon.shadow.normalBias = 0.018;
scene.add(moon); scene.add(moon.target);

const fill = new THREE.DirectionalLight('#cfe0ff', 0.52);
fill.position.set(1.2, 2.2, 3.8);
scene.add(fill);

// warm bedside lamp light (positioned at visible far-side nightstand)
const lamp = new THREE.PointLight('#F6BA72', 4.8, 6.2, 1.55);
lamp.position.set(-1.12, 1.18, -1.24);
lamp.castShadow = true;
lamp.shadow.mapSize.set(1024,1024);
lamp.shadow.bias = -0.0015;
scene.add(lamp);

// subtle warm headboard cove wash
const coveLight = new THREE.PointLight('#f0ab65', 1.2, 3.5, 1.8);
coveLight.position.set(-1.38, 1.28, 0);
scene.add(coveLight);

// ---------- refined bedroom architecture ----------
const floor = new THREE.Mesh(
  new THREE.PlaneGeometry(14, 12),
  new THREE.MeshStandardMaterial({color:'#2d2220', map:slatWoodTex, roughness:0.78, metalness:0.04})
);
floor.rotation.x = -Math.PI/2;
floor.receiveShadow = true;
scene.add(floor);

// woven area rug under bed
const rug = new THREE.Mesh(
  roundedBox(3.4, 0.018, 2.55, 0.008, 4),
  new THREE.MeshStandardMaterial({color:'#1d2436', bumpMap:duvetBump, bumpScale:0.004, roughness:0.96})
);
rug.position.set(0.05, 0.009, 0.02);
rug.receiveShadow = true;
scene.add(rug);

const wallMat = new THREE.MeshStandardMaterial({color:'#1d2238', roughness:0.93});
const backWall = new THREE.Mesh(new THREE.PlaneGeometry(14, 6.5), wallMat);
backWall.position.set(0, 3.25, -1.85);
backWall.receiveShadow = true;
scene.add(backWall);

// headboard wall sits cleanly behind the bed (no empty void)
const headWall = new THREE.Mesh(new THREE.PlaneGeometry(12, 6.5), wallMat);
headWall.rotation.y = Math.PI/2;
headWall.position.set(-1.56, 3.25, 0);
headWall.receiveShadow = true;
scene.add(headWall);

// architectural acoustic wood slats behind headboard
const slatBacking = new THREE.Mesh(
  new THREE.BoxGeometry(0.02, 2.55, 2.85),
  new THREE.MeshStandardMaterial({color:'#111625', roughness:0.95})
);
slatBacking.position.set(-1.55, 1.32, -0.1);
scene.add(slatBacking);

const slatMat = new THREE.MeshStandardMaterial({color:'#433027', map:slatWoodTex, roughness:0.72});
for (let z = -1.46; z <= 1.26; z += 0.115) {
  const slat = new THREE.Mesh(new THREE.BoxGeometry(0.028, 2.52, 0.062), slatMat);
  slat.position.set(-1.532, 1.32, z);
  slat.receiveShadow = true;
  scene.add(slat);
}

// baseboards
const baseMat = new THREE.MeshStandardMaterial({color:'#322624', roughness:0.7});
const baseBack = new THREE.Mesh(new THREE.BoxGeometry(14, 0.11, 0.03), baseMat);
baseBack.position.set(0, 0.055, -1.83); scene.add(baseBack);
const baseHead = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.11, 12), baseMat);
baseHead.position.set(-1.54, 0.055, 0); scene.add(baseHead);

// modern recessed night window on back wall
const winFrameMat = new THREE.MeshStandardMaterial({color:'#32384c', roughness:0.55, metalness:0.15});
const winFrame = new THREE.Mesh(roundedBox(1.56, 1.32, 0.09, 0.025), winFrameMat);
winFrame.position.set(1.05, 2.08, -1.81); winFrame.castShadow = true; scene.add(winFrame);
const winGlass = new THREE.Mesh(
  new THREE.PlaneGeometry(1.38, 1.14),
  new THREE.MeshStandardMaterial({color:'#0d1c3d', emissive:'#1a386e', emissiveIntensity:0.92, roughness:0.25})
);
winGlass.position.set(1.05, 2.08, -1.76); scene.add(winGlass);
const mullV = new THREE.Mesh(new THREE.BoxGeometry(0.032, 1.14, 0.035), winFrameMat);
mullV.position.set(1.05, 2.08, -1.745); scene.add(mullV);
const mullH = new THREE.Mesh(new THREE.BoxGeometry(1.38, 0.032, 0.035), winFrameMat);
mullH.position.set(1.05, 2.08, -1.745); scene.add(mullH);
const moonDisc = new THREE.Mesh(new THREE.CircleGeometry(0.14, 40), new THREE.MeshBasicMaterial({color:'#eaf2ff'}));
moonDisc.position.set(1.36, 2.30, -1.75); scene.add(moonDisc);
const moonHalo = new THREE.Mesh(
  new THREE.CircleGeometry(0.38, 40),
  new THREE.ShaderMaterial({
    transparent:true, depthWrite:false, blending:THREE.AdditiveBlending,
    vertexShader:'varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0); }',
    fragmentShader:'varying vec2 vUv; void main(){ float d=length(vUv-0.5)*2.0; float a=pow(max(0.0,1.0-d), 2.4)*0.34; gl_FragColor=vec4(0.45,0.70,1.0,a); }'
  })
);
moonHalo.position.set(1.36, 2.30, -1.742); scene.add(moonHalo);

// ---------- visible bedside nightstand + designer warm lamp ----------
const walnutMat = new THREE.MeshStandardMaterial({color:'#624334', map:woodTex, roughness:0.56, metalness:0.04});
const brassMat = new THREE.MeshStandardMaterial({color:'#d8b382', roughness:0.32, metalness:0.78});
const stand = new THREE.Mesh(roundedBox(0.54, 0.50, 0.50, 0.03, 6), walnutMat);
stand.position.set(-1.14, 0.31, -1.24); stand.castShadow = true; stand.receiveShadow = true; scene.add(stand);
for (const [dx,dz] of [[-0.21,-0.19],[0.21,-0.19],[-0.21,0.19],[0.21,0.19]]) {
  const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.013, 0.08, 12), walnutMat);
  leg.position.set(-1.14+dx, 0.04, -1.24+dz); scene.add(leg);
}
const drawerFront = new THREE.Mesh(roundedBox(0.02, 0.17, 0.42, 0.008, 4), new THREE.MeshStandardMaterial({color:'#513528', map:woodTex, roughness:0.6}));
drawerFront.position.set(-0.865, 0.38, -1.24); scene.add(drawerFront);
const drawerPull = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.008, 0.10, 12), brassMat);
drawerPull.rotation.x = Math.PI/2; drawerPull.position.set(-0.85, 0.38, -1.24); scene.add(drawerPull);

// designer warm linen table lamp
const lampBase = new THREE.Mesh(new THREE.CylinderGeometry(0.085, 0.105, 0.055, 28), new THREE.MeshStandardMaterial({color:'#2c2628', roughness:0.42, metalness:0.35}));
lampBase.position.set(-1.14, 0.59, -1.24); lampBase.castShadow = true; scene.add(lampBase);
const lampStem = new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.018, 0.34, 16), brassMat);
lampStem.position.set(-1.14, 0.78, -1.24); scene.add(lampStem);
const lampShade = new THREE.Mesh(
  new THREE.CylinderGeometry(0.145, 0.215, 0.26, 36, 1, true),
  new THREE.MeshStandardMaterial({color:'#fae0ba', emissive:'#F5B971', emissiveIntensity:1.45, side:THREE.DoubleSide, roughness:0.85})
);
lampShade.position.set(-1.14, 1.03, -1.24); scene.add(lampShade);
const lampGlowCap = new THREE.Mesh(
  new THREE.CircleGeometry(0.144, 32),
  new THREE.MeshStandardMaterial({color:'#fce7c8', emissive:'#F5B971', emissiveIntensity:0.9})
);
lampGlowCap.rotation.x = -Math.PI/2; lampGlowCap.position.set(-1.14, 1.158, -1.24); scene.add(lampGlowCap);

// ---------- luxury upholstered walnut bed ----------
const bedShadow = new THREE.Mesh(
  new THREE.PlaneGeometry(3.2, 2.25),
  new THREE.MeshBasicMaterial({map:shadowTex, transparent:true, depthWrite:false})
);
bedShadow.rotation.x = -Math.PI/2; bedShadow.position.set(0, 0.021, 0); scene.add(bedShadow);

const frame = new THREE.Mesh(roundedBox(2.58, 0.25, 1.68, 0.045, 8), walnutMat);
frame.position.set(0, 0.22, 0); frame.castShadow = true; frame.receiveShadow = true; scene.add(frame);

for (const [x,z] of [[-1.18,-0.74],[1.18,-0.74],[-1.18,0.74],[1.18,0.74]]) {
  const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.042, 0.028, 0.14, 16), walnutMat);
  leg.position.set(x, 0.07, z); leg.castShadow = true; scene.add(leg);
}

// walnut headboard frame + plush upholstered cushion panels
const headboard = new THREE.Mesh(roundedBox(0.10, 1.06, 1.76, 0.04, 8), walnutMat);
headboard.position.set(-1.31, 0.65, 0); headboard.castShadow = true; headboard.receiveShadow = true; scene.add(headboard);

const cushionMat = new THREE.MeshStandardMaterial({color:'#2c3347', bumpMap:duvetBump, bumpScale:0.004, roughness:0.90});
for (const zOff of [-0.41, 0.41]) {
  const cushion = new THREE.Mesh(roundedBox(0.065, 0.64, 0.78, 0.032, 8), cushionMat);
  cushion.position.set(-1.245, 0.80, zOff);
  cushion.castShadow = true; cushion.receiveShadow = true;
  scene.add(cushion);
}
// subtle warm LED strip glow along top back of headboard
const ledBar = new THREE.Mesh(
  new THREE.BoxGeometry(0.02, 0.022, 1.64),
  new THREE.MeshBasicMaterial({color:'#f6c88a', transparent:true, opacity:0.65})
);
ledBar.position.set(-1.37, 1.13, 0); scene.add(ledBar);

const footboard = new THREE.Mesh(roundedBox(0.075, 0.56, 1.72, 0.032, 8), walnutMat);
footboard.position.set(1.29, 0.39, 0); footboard.castShadow = true; footboard.receiveShadow = true; scene.add(footboard);

// mattress + crisp percale fitted sheet (no red stripe anywhere)
const mattress = new THREE.Mesh(
  roundedBox(2.44, 0.22, 1.54, 0.065, 10),
  new THREE.MeshStandardMaterial({color:'#e7dfd3', bumpMap:sheetBump, bumpScale:0.002, roughness:0.92})
);
mattress.position.set(0, 0.44, 0); mattress.castShadow = true; mattress.receiveShadow = true; scene.add(mattress);

const sheet = new THREE.Mesh(
  roundedBox(2.42, 0.032, 1.52, 0.015, 6),
  new THREE.MeshStandardMaterial({color:'#f2ece2', bumpMap:sheetBump, bumpScale:0.0025, roughness:0.88})
);
sheet.position.set(0, 0.556, 0); sheet.receiveShadow = true; scene.add(sheet);

const TOP = 0.572;

// ---------- sculpted plush pillow with natural head indentation ----------
const pillowGeo = new THREE.SphereGeometry(1, 56, 36);
const pp = pillowGeo.attributes.position;
for (let i=0; i<pp.count; i++) {
  let vx = pp.getX(i), vy = pp.getY(i), vz = pp.getZ(i);
  // superellipsoid pillow shape: fuller corners, gently pinched seam
  const sx = Math.sign(vx) * Math.pow(Math.abs(vx), 0.78) * 0.295;
  const sz = Math.sign(vz) * Math.pow(Math.abs(vz), 0.78) * 0.425;
  let sy = Math.sign(vy) * Math.pow(Math.abs(vy), 0.85) * 0.078;
  // flatten underside slightly to sit firmly on mattress
  if (sy < 0) sy *= 0.62;
  // subtle head indentation dimple on top center (where glass head rests)
  if (sy > 0) {
    const dimple = Math.exp(-Math.pow((sx - 0.01)/0.145, 2) - Math.pow(sz/0.145, 2));
    const puff = Math.exp(-Math.pow((Math.abs(sz) - 0.23)/0.13, 2)) * Math.exp(-Math.pow(sx/0.22, 2));
    sy -= 0.030 * dimple;
    sy += 0.014 * puff;
    // soft fabric crease radiating from head
    sy += 0.003 * Math.sin(sx * 24 + Math.abs(sz) * 14) * dimple;
  }
  pp.setXYZ(i, sx, sy, sz);
}
pillowGeo.computeVertexNormals();
const pillowMat = new THREE.MeshStandardMaterial({color:'#f6f0e6', bumpMap:sheetBump, bumpScale:0.003, roughness:0.90});
const pillow = new THREE.Mesh(pillowGeo, pillowMat);
pillow.position.set(-0.94, TOP + 0.052, 0);
pillow.rotation.z = 0.035;
pillow.castShadow = true; pillow.receiveShadow = true;
scene.add(pillow);

// soft contact shadow under pillow
const pillowShadow = new THREE.Mesh(
  new THREE.PlaneGeometry(0.76, 1.02),
  new THREE.MeshBasicMaterial({map:shadowTex, transparent:true, opacity:0.45, depthWrite:false})
);
pillowShadow.rotation.x = -Math.PI/2;
pillowShadow.position.set(-0.94, TOP + 0.003, 0);
scene.add(pillowShadow);

window.scene = scene; window.camera = camera; window.renderer = renderer;

// ---------- true 3D volumetric glass sleeper (anatomical SDF + Surface Nets + analytical normals) ----------
function sdEllipsoid(px,py,pz, rx,ry,rz){
  const k0 = Math.hypot(px/rx, py/ry, pz/rz);
  const k1 = Math.hypot(px/(rx*rx), py/(ry*ry), pz/(rz*rz));
  return k1 === 0 ? -Math.min(rx,ry,rz) : k0*(k0-1)/k1;
}
function sdCapsule(px,py,pz, ax,ay,az, bx,by,bz, r){
  const pax=px-ax, pay=py-ay, paz=pz-az;
  const bax=bx-ax, bay=by-ay, baz=bz-az;
  const h = Math.max(0, Math.min(1, (pax*bax + pay*bay + paz*baz) / (bax*bax + bay*bay + baz*baz + 1e-8)));
  return Math.hypot(pax - bax*h, pay - bay*h, paz - baz*h) - r;
}
function smin(a,b,k){ const h=Math.max(k-Math.abs(a-b),0)/k; return Math.min(a,b)-h*h*k*0.25; }
function smax(a,b,k){ return -smin(-a,-b,k); }
function smoothstep(e0,e1,x){ const t=Math.max(0,Math.min(1,(x-e0)/(e1-e0))); return t*t*(3-2*t); }

// Anatomical supine human lying along X: crown toward -X (-1.10), feet toward +X, face upward (+Y)
function sleeperSDF(x, y, z){
  const az = Math.abs(z);
  // cranium resting on the pillow, crown toward -X
  let d = sdEllipsoid(x + 0.998, y - 0.736, z, 0.112, 0.100, 0.088);
  // forehead continuing toward the face (+X)
  d = smin(d, sdEllipsoid(x + 0.948, y - 0.748, z, 0.070, 0.086, 0.076), 0.030);
  // facial mass down toward the jaw
  d = smin(d, sdEllipsoid(x + 0.900, y - 0.730, z, 0.062, 0.078, 0.062), 0.026);

  // nose rooted in the face, tip rising above the forehead line
  d = smin(d, sdCapsule(x, y, z, -0.948, 0.796, 0, -0.914, 0.858, 0, 0.017), 0.012);
  d = smin(d, sdEllipsoid(x + 0.910, y - 0.862, z, 0.022, 0.018, 0.018), 0.010);
  // nostril wings so the nose has width when seen from the foot of the bed
  d = smin(d, sdEllipsoid(x + 0.900, y - 0.838, z, 0.020, 0.016, 0.028), 0.012);

  // lips below the nose, a small forward step
  d = smin(d, sdEllipsoid(x + 0.862, y - 0.800, z, 0.020, 0.018, 0.026), 0.009);

  // chin and jaw, the front of the face toward the feet
  d = smin(d, sdEllipsoid(x + 0.820, y - 0.768, z, 0.040, 0.036, 0.040), 0.014);
  d = smin(d, sdEllipsoid(x + 0.860, y - 0.712, z, 0.052, 0.040, 0.052), 0.018);

  // small ears on the sides of the head, so the foot-of-bed view reads as a head
  d = smin(d, sdEllipsoid(x + 0.992, y - 0.730, az - 0.090, 0.030, 0.040, 0.020), 0.012);

  // neck clearly thinner than the head, emerging under the jaw
  d = smin(d, sdCapsule(x, y, z, -0.852, 0.690, 0, -0.728, 0.658, 0, 0.041), 0.018);

  // hollow under the nose so lips separate from the nose
  d = smax(d, -sdEllipsoid(x + 0.848, y - 0.826, z, 0.030, 0.018, 0.030), 0.008);
  // hollow under the chin so the jaw overhangs the throat
  d = smax(d, -sdEllipsoid(x + 0.792, y - 0.742, z, 0.034, 0.028, 0.055), 0.012);

  // trapezius / shoulder slope
  const trap = sdCapsule(x, y, az, -0.748, 0.664, 0.034, -0.635, 0.658, 0.175, 0.055);
  d = smin(d, trap, 0.040);
  // rounded shoulders
  const delt = sdEllipsoid(x + 0.608, y - 0.658, az - 0.212, 0.090, 0.066, 0.072);
  d = smin(d, delt, 0.038);
  // collarbone
  const clav = sdCapsule(x, y, az, -0.685, 0.715, 0.026, -0.618, 0.708, 0.165, 0.020);
  d = smin(d, clav, 0.024);
  // upper chest
  const chest = sdEllipsoid(x + 0.505, y - 0.664, z, 0.168, 0.095, 0.182);
  d = smin(d, chest, 0.046);
  // torso under the duvet
  const torso = sdEllipsoid(x + 0.310, y - 0.650, z, 0.205, 0.090, 0.172);
  d = smin(d, torso, 0.050);
  // upper arms beside the torso
  const arm = sdCapsule(x, y, az, -0.595, 0.648, 0.228, -0.295, 0.632, 0.232, 0.050);
  d = smin(d, arm, 0.032);

  const supportY = 0.632 - 0.050 * smoothstep(-0.80, -0.64, x);
  d = smax(d, supportY - y, 0.024);
  return d;
}
function surfaceNetsSmooth(f, min, max, res){
  const [nx,ny,nz] = res;
  const sx=(max[0]-min[0])/nx, sy=(max[1]-min[1])/ny, sz=(max[2]-min[2])/nz;
  const gx=nx+1, gy=ny+1, gz=nz+1;
  const val = new Float32Array(gx*gy*gz);
  const gi=(i,j,k)=>(k*gy+j)*gx+i;
  for(let k=0;k<gz;k++){
    const z = min[2]+k*sz;
    for(let j=0;j<gy;j++){
      const y = min[1]+j*sy;
      for(let i=0;i<gx;i++){
        val[gi(i,j,k)] = f(min[0]+i*sx, y, z);
      }
    }
  }
  const cell = new Int32Array(nx*ny*nz).fill(-1);
  const ci=(i,j,k)=>(k*ny+j)*nx+i;
  const positions = [];
  const corners=[[0,0,0],[1,0,0],[1,1,0],[0,1,0],[0,0,1],[1,0,1],[1,1,1],[0,1,1]];
  const edges=[[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]];
  const v = new Float32Array(8);
  for(let k=0;k<nz;k++) for(let j=0;j<ny;j++) for(let i=0;i<nx;i++){
    let mask=0;
    for(let c=0;c<8;c++){
      const cc=corners[c];
      const vv = val[gi(i+cc[0],j+cc[1],k+cc[2])];
      v[c]=vv;
      if(vv<0) mask|=1<<c;
    }
    if(mask===0||mask===255) continue;
    let ax=0,ay=0,az=0,n=0;
    for(let e=0;e<12;e++){
      const a=edges[e][0], b=edges[e][1];
      if((v[a]<0)===(v[b]<0)) continue;
      const t=v[a]/(v[a]-v[b]);
      const ca=corners[a], cb=corners[b];
      ax+=ca[0]+(cb[0]-ca[0])*t; ay+=ca[1]+(cb[1]-ca[1])*t; az+=ca[2]+(cb[2]-ca[2])*t; n++;
    }
    cell[ci(i,j,k)] = positions.length/3;
    positions.push(min[0]+(i+ax/n)*sx, min[1]+(j+ay/n)*sy, min[2]+(k+az/n)*sz);
  }
  const indices = [];
  for(let k=1;k<nz;k++) for(let j=1;j<ny;j++) for(let i=1;i<nx;i++){
    const v0=val[gi(i,j,k)];
    if(i<nx){
      const v1=val[gi(i+1,j,k)];
      if((v0<0)!==(v1<0)){
        const a=cell[ci(i,j-1,k-1)], b=cell[ci(i,j,k-1)], c=cell[ci(i,j,k)], d=cell[ci(i,j-1,k)];
        if(a>=0&&b>=0&&c>=0&&d>=0){ if(v0<0) indices.push(a,b,c, a,c,d); else indices.push(a,c,b, a,d,c); }
      }
    }
    {
      const v1=val[gi(i,j+1,k)];
      if((v0<0)!==(v1<0)){
        const a=cell[ci(i-1,j,k-1)], b=cell[ci(i,j,k-1)], c=cell[ci(i,j,k)], d=cell[ci(i-1,j,k)];
        if(a>=0&&b>=0&&c>=0&&d>=0){ if(v0<0) indices.push(a,c,b, a,d,c); else indices.push(a,b,c, a,c,d); }
      }
    }
    {
      const v1=val[gi(i,j,k+1)];
      if((v0<0)!==(v1<0)){
        const a=cell[ci(i-1,j-1,k)], b=cell[ci(i,j-1,k)], c=cell[ci(i,j,k)], d=cell[ci(i-1,j,k)];
        if(a>=0&&b>=0&&c>=0&&d>=0){ if(v0<0) indices.push(a,b,c, a,c,d); else indices.push(a,c,b, a,d,c); }
      }
    }
  }
  // Analytical SDF gradient normals for flawless hand-polished crystal smoothness
  const normals = new Float32Array(positions.length);
  const eps = 0.004;
  for(let i=0;i<positions.length;i+=3){
    const px=positions[i], py=positions[i+1], pz=positions[i+2];
    const nxv = f(px+eps,py,pz) - f(px-eps,py,pz);
    const nyv = f(px,py+eps,pz) - f(px,py-eps,pz);
    const nzv = f(px,py,pz+eps) - f(px,py,pz-eps);
    const len = Math.hypot(nxv, nyv, nzv) || 1;
    normals[i]=nxv/len; normals[i+1]=nyv/len; normals[i+2]=nzv/len;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  g.setIndex(indices);
  return g;
}

// ---------- luminous crystal blue glass shaders (inner depth pass + outer Fresnel pass) ----------
const sharedUniforms = {
  uColor:{value:new THREE.Color('#5ba4ff')},
  uRim:{value:new THREE.Color('#e2f1ff')},
  uBreath:{value:0},
  uApnea:{value:0},
  uCough:{value:0},
  uSnore:{value:0},
};

const glassVert = `
  varying vec3 vN; varying vec3 vV; varying vec3 vP;
  uniform float uBreath;
  void main(){
    vec3 p = position;
    float chest = exp(-pow((p.x + 0.45)/0.24, 2.0)) * exp(-pow(p.z/0.24, 2.0));
    p.y += uBreath * 0.036 * chest;
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    vN = normalize(normalMatrix * normal);
    vV = normalize(-mv.xyz);
    vP = p;
    gl_Position = projectionMatrix * mv;
  }`;

const glassBackMat = new THREE.ShaderMaterial({
  transparent:true, depthWrite:false, side:THREE.BackSide,
  uniforms: sharedUniforms,
  vertexShader: glassVert,
  fragmentShader:`
    varying vec3 vN; varying vec3 vV; varying vec3 vP;
    uniform vec3 uColor; uniform float uApnea; uniform float uCough; uniform float uSnore;
    void main(){
      vec3 N = normalize(-vN);
      float ndv = max(dot(N, normalize(vV)), 0.0);
      vec3 col = mix(uColor * 0.42, uColor * 0.78, ndv);
      col = mix(col, vec3(0.98, 0.40, 0.50), uApnea * 0.82);
      col = mix(col, vec3(1.00, 0.82, 0.30), uCough * 0.42);
      col = mix(col, vec3(1.00, 0.58, 0.28), uSnore * 0.24);
      gl_FragColor = vec4(col, 0.26 + 0.16 * (1.0 - ndv));
    }`
});

const glassMat = new THREE.ShaderMaterial({
  transparent:true, depthWrite:true, side:THREE.FrontSide,
  uniforms: sharedUniforms,
  vertexShader: glassVert,
  fragmentShader:`
    varying vec3 vN; varying vec3 vV; varying vec3 vP;
    uniform vec3 uColor; uniform vec3 uRim; uniform float uApnea; uniform float uCough; uniform float uSnore;
    void main(){
      vec3 N = normalize(vN);
      vec3 V = normalize(vV);
      float ndv = max(dot(N, V), 0.0);
      float fres = pow(1.0 - ndv, 2.35);
      float top = smoothstep(-0.2, 0.95, N.y);

      // crystal core + luminous Fresnel rim
      vec3 core = mix(uColor * 0.44, uColor * 0.96, top * 0.75 + 0.25 * ndv);
      vec3 col = mix(core, uRim, smoothstep(0.14, 0.92, fres));
      col += uRim * pow(fres, 3.2) * 0.95;
      // darker core so the profile edge separates from the pillow
      col *= 0.78 + 0.22 * fres;

      // key moonlight specular (crisp glass highlight)
      vec3 L1 = normalize(vec3(0.45, 0.85, -0.30));
      vec3 H1 = normalize(L1 + V);
      float spec1 = pow(max(dot(N, H1), 0.0), 84.0);
      float sheen = pow(max(dot(N, H1), 0.0), 12.0);
      col += vec3(0.88, 0.95, 1.0) * (spec1 * 0.92 + sheen * 0.11);

      // warm bedside lamp kiss on far (-z, -x) side
      vec3 L2 = normalize(vec3(-0.55, 0.45, -0.70));
      float warm = max(dot(N, L2), 0.0);
      vec3 H2 = normalize(L2 + V);
      float spec2 = pow(max(dot(N, H2), 0.0), 42.0);
      col += vec3(0.98, 0.72, 0.42) * (warm * 0.14 + spec2 * 0.35);

      // subtle throat/airway resonance during snore
      float throat = exp(-pow((vP.x + 0.83)/0.11, 2.0)) * exp(-pow(vP.z/0.09, 2.0));
      col = mix(col, vec3(1.0, 0.56, 0.22), uSnore * (0.16 + 0.38 * throat));

      // luminous coral during apnea (unmistakable breath pause)
      col = mix(col, vec3(0.99, 0.46, 0.55), uApnea * 0.84);
      col += vec3(1.0, 0.64, 0.70) * pow(fres, 2.5) * uApnea * 0.45;

      // crisp amber tint during cough
      col = mix(col, vec3(1.0, 0.86, 0.34), uCough * 0.48);

      float alpha = 0.46 + fres * 0.48 + spec1 * 0.28 + uApnea * 0.16;
      gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.95));
    }`
});

const sleeperGeo = surfaceNetsSmooth(sleeperSDF, [-1.14, 0.56, -0.34], [-0.12, 0.87, 0.34], [128, 44, 96]);
const smoothBody = new THREE.Group();
const bodyBack = new THREE.Mesh(sleeperGeo, glassBackMat);
bodyBack.renderOrder = 2;
const bodyFront = new THREE.Mesh(sleeperGeo, glassMat);
bodyFront.renderOrder = 3;
smoothBody.add(bodyBack);
smoothBody.add(bodyFront);
scene.add(smoothBody);
window.smoothBody = smoothBody;

// ---------- luxury draped duvet + folded top cuff (slate navy/charcoal #3a465c) ----------
const BLANKET_EDGE = -0.35;
const BX1 = 1.21;
const BZ = 0.84; // drapes cleanly outside the 0.77 mattress half-width without clipping!

function duvetSurfaceY(x, z){
  const t = Math.max(0, Math.min(1, (x - BLANKET_EDGE) / (BX1 - BLANKET_EDGE)));
  const az = Math.abs(z);

  // Body mound underneath: chest/hips tapering smoothly toward knees and subtle twin feet peaks
  const halfW = 0.37 - 0.08 * t;
  const u = az / halfW;
  const bodyProf = u >= 1 ? 0 : Math.pow(Math.cos(u * Math.PI / 2), 0.78);
  const torsoH = 0.195 * (1 - 0.26 * t) + 0.022 * Math.exp(-Math.pow((x + 0.15) / 0.24, 2));
  const legs = (Math.exp(-Math.pow((z - 0.105) / 0.068, 2)) + Math.exp(-Math.pow((z + 0.105) / 0.068, 2))) * Math.max(0, t - 0.30);
  const feetPeak = Math.exp(-Math.pow((x - 0.86) / 0.16, 2)) * (Math.exp(-Math.pow((z - 0.10) / 0.075, 2)) + Math.exp(-Math.pow((z + 0.10) / 0.075, 2)));

  let y = TOP + 0.028 + torsoH * bodyProf + 0.024 * legs + 0.042 * feetPeak;

  // Natural organic cloth folds (diagonal tension folds from body toward mattress sides + soft cross folds)
  const diagFold1 = Math.sin(x * 7.2 + az * 6.5) * 0.018;
  const diagFold2 = Math.sin(x * 12.5 - az * 9.0 + 1.1) * 0.009;
  const crossFold = Math.sin(x * 5.2 + 0.4) * 0.015 * (0.4 + 0.6 * bodyProf);
  const sidePleat = Math.sin(x * 14.0 + z * 3.0) * 0.010 * smoothstep(0.45, 0.76, az);
  y += (diagFold1 + diagFold2) * (0.35 + 0.65 * (1 - bodyProf * 0.4)) + crossFold + sidePleat;

  // Soft plush loft along mattress edge before draping cleanly down the outside of the mattress
  if (az <= 0.775 && x <= 1.175) y = Math.max(y, TOP + 0.018);
  const overhangZ = Math.max(0, az - 0.775);
  if (overhangZ > 0) {
    const drop = Math.pow(overhangZ / 0.075, 1.5) * 0.145;
    y -= drop;
  }
  const overhangX = Math.max(0, x - 1.175);
  if (overhangX > 0) {
    y -= Math.pow(overhangX / 0.055, 1.5) * 0.085;
  }
  return y;
}

// Build main duvet mesh (starts slightly behind the turned-down cuff at x = -0.22)
const DU_X0 = -0.24;
const duGeo = new THREE.PlaneGeometry(BX1 - DU_X0, BZ * 2, 110, 84);
duGeo.rotateX(-Math.PI/2);
const dup = duGeo.attributes.position;
for (let i=0; i<dup.count; i++) {
  const lx = dup.getX(i), z = dup.getZ(i);
  const x = lx + (DU_X0 + BX1) / 2;
  // gently tuck side overhang outward so it never clips mattress sides
  const az = Math.abs(z);
  const zOut = az > 0.76 ? Math.sign(z) * (0.76 + (az - 0.76) * 1.24) : z;
  const y = duvetSurfaceY(x, z);
  dup.setXYZ(i, lx, y, zOut);
}
duGeo.computeVertexNormals();
// subtle ambient-occlusion shading in fold valleys
{
  const pos = duGeo.attributes.position, nrm = duGeo.attributes.normal, cols = [];
  for (let i=0; i<pos.count; i++) {
    const ny = nrm.getY(i);
    const y = pos.getY(i);
    const k = Math.max(0.74, Math.min(1.16, 0.86 + (ny - 0.75) * 0.45 + (y - (TOP + 0.12)) * 0.9));
    cols.push(k, k, k);
  }
  duGeo.setAttribute('color', new THREE.Float32BufferAttribute(cols, 3));
}
const blanketBaseY = Float32Array.from(dup.array.filter((_,i)=>i%3===1));
const blanketMat = new THREE.MeshStandardMaterial({
  color:'#354052',
  bumpMap:duvetBump,
  bumpScale:0.0055,
  roughness:0.89,
  metalness:0.0,
  side:THREE.DoubleSide,
  vertexColors:true
});
const blanket = new THREE.Mesh(duGeo, blanketMat);
blanket.position.x = (DU_X0 + BX1) / 2;
blanket.castShadow = true; blanket.receiveShadow = true;
scene.add(blanket);

// ---------- plush folded-back top duvet cuff (gives unmistakable real cloth thickness & luxury hotel look) ----------
const cuffNu = 88, cuffNv = 26;
const cuffVerts = [], cuffUvs = [], cuffIdx = [];
const cuffBasePos = [];
for (let j=0; j<=cuffNv; j++) {
  const v = j / cuffNv; // 0 = tucked underside at chest edge, 0.35 = rolled front lip, 1.0 = folded back over duvet
  const ang = v * Math.PI;
  for (let i=0; i<=cuffNu; i++) {
    const u = i / cuffNu;
    const z = -BZ + (2 * BZ) * u;
    const az = Math.abs(z);
    const zOut = az > 0.76 ? Math.sign(z) * (0.76 + (az - 0.76) * 1.24) : z;
    // symmetric straight chest edge with very gentle organic cloth wave (never diagonal!)
    const zn = Math.min(1, az / 0.76);
    const frontX = BLANKET_EDGE + 0.025 * Math.pow(zn, 4) + 0.008 * Math.sin(z * 7.5);
    const cuffWidth = 0.165;
    let x, yOff;
    if (v < 0.32) {
      // rounded plush front roll
      const t = v / 0.32;
      const a = Math.PI + t * Math.PI * 0.5;
      x = frontX - 0.018 * Math.sin(t * Math.PI);
      yOff = 0.026 * (1 - Math.cos(t * Math.PI)) * 0.5 - 0.022 * (1 - t);
    } else {
      // folded-back top collar resting over the duvet
      const t = (v - 0.32) / 0.68;
      x = frontX + t * cuffWidth;
      yOff = 0.026 + 0.014 * Math.sin(t * Math.PI) - 0.012 * t + 0.005 * Math.sin(z * 11 + t * 5);
    }
    const baseSurf = duvetSurfaceY(Math.max(BLANKET_EDGE, x), z);
    const edgeFade = 1.0 - smoothstep(0.62, 0.79, az) * 0.72;
    const y = baseSurf + yOff * edgeFade;
    cuffVerts.push(x, y, zOut);
    cuffBasePos.push(x, y, zOut);
    cuffUvs.push(u * 4, v);
  }
}
for (let j=0; j<cuffNv; j++) {
  for (let i=0; i<cuffNu; i++) {
    const a = j*(cuffNu+1)+i, b = a+1, c = a+(cuffNu+1), d = c+1;
    cuffIdx.push(a, c, b, b, c, d);
  }
}
const cuffGeo = new THREE.BufferGeometry();
cuffGeo.setAttribute('position', new THREE.Float32BufferAttribute(cuffVerts, 3));
cuffGeo.setAttribute('uv', new THREE.Float32BufferAttribute(cuffUvs, 2));
cuffGeo.setIndex(cuffIdx);
cuffGeo.computeVertexNormals();
const cuffMat = new THREE.MeshStandardMaterial({
  color:'#445166', // refined slate-charcoal folded underside contrast
  bumpMap:duvetBump,
  bumpScale:0.0045,
  roughness:0.86,
  metalness:0.0,
  side:THREE.DoubleSide
});
const duvetCuff = new THREE.Mesh(cuffGeo, cuffMat);
duvetCuff.castShadow = true; duvetCuff.receiveShadow = true;
scene.add(duvetCuff);

// ---------- state visual effects: calm / snore / cough / apnea ----------
const MOUTH = new THREE.Vector3(-0.910, 0.868, 0);
// lips sit lower and toward the feet than the nose tip, so the cough mark reads at the mouth
const COUGH_AT = new THREE.Vector3(-0.842, 0.822, 0.012);
const CHEST = new THREE.Vector3(-0.46, TOP + 0.255, 0);

function makeRing(radius, tube, color){
  const m = new THREE.Mesh(
    new THREE.TorusGeometry(radius, tube, 14, 96),
    new THREE.MeshBasicMaterial({color, transparent:true, opacity:0.9, depthWrite:false, toneMapped:false})
  );
  m.rotation.x = Math.PI/2;
  m.renderOrder = 5;
  return m;
}
const chestRings = [0,1,2].map(i=>{
  const r = makeRing(0.145 + i*0.048, 0.011, '#60A5FA');
  r.position.copy(CHEST);
  scene.add(r);
  return r;
});
const mouthRings = [0,1,2].map(i=>{
  const r = makeRing(0.042 + i*0.024, 0.0075, '#60A5FA');
  r.position.copy(MOUTH);
  scene.add(r);
  return r;
});

// cough: unmistakable upward/outward amber acoustic burst streaks + mouth flash + chest shock arcs (NO concentric rings!)
const coughFx = new THREE.Group();
const coughStrokes = [];
const coughMat = () => new THREE.MeshBasicMaterial({color:'#FDE047', transparent:true, opacity:0, depthWrite:false, depthTest:false, toneMapped:false});
const coughDirs = [
  [-0.25, 0.96, 0.0],
  [ 0.35, 0.92, 0.14],
  [ 0.35, 0.92,-0.14],
  [-0.78, 0.60, 0.15],
  [-0.78, 0.60,-0.15],
  [ 0.08, 0.68, 0.72],
  [ 0.08, 0.68,-0.72],
];
for (const d of coughDirs) {
  const m = new THREE.Mesh(new THREE.CapsuleGeometry(0.022, 0.14, 5, 10), coughMat());
  const dir = new THREE.Vector3(d[0], d[1], d[2]).normalize();
  m.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0), dir);
  m.userData.dir = dir;
  m.renderOrder = 9;
  coughFx.add(m); coughStrokes.push(m);
}
const coughCore = new THREE.Mesh(new THREE.SphereGeometry(0.052, 20, 14), coughMat());
coughCore.renderOrder = 9; coughFx.add(coughCore);

// vertical amber shock arcs beside chest
const coughTicks = [];
for (const s of [-1, 1]) {
  const m = new THREE.Mesh(new THREE.CapsuleGeometry(0.018, 0.13, 5, 10), coughMat());
  m.material.color.set('#F5B971');
  m.position.set(CHEST.x, CHEST.y + 0.03, s * 0.23);
  m.rotation.x = s * 0.28;
  m.renderOrder = 9;
  coughFx.add(m); coughTicks.push(m);
}
coughFx.visible = false;
scene.add(coughFx);

// apnea: still coral double halo + pause bars + soft coral glow pool (unmistakable on PC & mobile!)
const apneaFx = new THREE.Group();
function coralHalo(radius, tube, pos){
  const m = new THREE.Mesh(
    new THREE.TorusGeometry(radius, tube, 14, 96),
    new THREE.MeshBasicMaterial({color:'#FB7185', transparent:true, opacity:0, depthWrite:false, depthTest:false, toneMapped:false})
  );
  m.rotation.x = Math.PI/2; m.position.copy(pos); m.renderOrder = 7;
  apneaFx.add(m); return m;
}
const apneaChestHalo = coralHalo(0.24, 0.017, new THREE.Vector3(CHEST.x, CHEST.y + 0.01, 0));
const apneaChestInner = coralHalo(0.15, 0.010, new THREE.Vector3(CHEST.x, CHEST.y + 0.01, 0));
const apneaMouthHalo = coralHalo(0.088, 0.012, new THREE.Vector3(MOUTH.x, MOUTH.y + 0.01, 0));

// subtle coral "pause" twin bars hovering over chest so breath-pause reads instantly
const pauseBars = [];
for (const s of [-1, 1]) {
  const bar = new THREE.Mesh(
    new THREE.CapsuleGeometry(0.016, 0.09, 4, 8),
    new THREE.MeshBasicMaterial({color:'#FDA4AF', transparent:true, opacity:0, depthWrite:false, depthTest:false, toneMapped:false})
  );
  bar.rotation.z = Math.PI/2;
  bar.position.set(CHEST.x, CHEST.y + 0.06, s * 0.045);
  bar.renderOrder = 8;
  apneaFx.add(bar); pauseBars.push(bar);
}

function coralPool(radius, pos){
  const m = new THREE.Mesh(new THREE.CircleGeometry(radius, 48), new THREE.ShaderMaterial({
    transparent:true, depthWrite:false, blending:THREE.AdditiveBlending,
    uniforms:{ uOpacity:{value:0} },
    vertexShader:'varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0); }',
    fragmentShader:'varying vec2 vUv; uniform float uOpacity; void main(){ float d=length(vUv-0.5)*2.0; float a=smoothstep(1.0,0.10,d); gl_FragColor=vec4(0.984,0.443,0.522,a*uOpacity); }'
  }));
  m.rotation.x = -Math.PI/2; m.position.set(pos.x, pos.y - 0.01, pos.z); m.renderOrder = 4;
  apneaFx.add(m); return m;
}
const apneaChestPool = coralPool(0.44, CHEST);
const apneaMouthPool = coralPool(0.20, MOUTH);
apneaFx.visible = false;
scene.add(apneaFx);

// ---------- state + breathing sync ----------
function applyState(st, time){
  const colors = {calm:'#60A5FA', cough:'#FDE047', snore:'#FB923C', apnea:'#FB7185'};
  const col = new THREE.Color(colors[st] || colors.calm);
  const breath = st === 'apnea' ? 0 : Math.sin(time * (st === 'snore' ? 2.3 : 1.55));
  sharedUniforms.uBreath.value = breath;

  // duvet & cuff breathing sync
  const bp = blanket.geometry.attributes.position;
  for (let i=0; i<bp.count; i++) {
    const x = bp.getX(i) + (DU_X0 + BX1) / 2;
    const z = bp.getZ(i);
    const chest = Math.exp(-Math.pow((x + 0.14) / 0.30, 2)) * Math.exp(-Math.pow(z / 0.42, 2));
    bp.setY(i, blanketBaseY[i] + breath * 0.036 * chest);
  }
  bp.needsUpdate = true;

  const cp = duvetCuff.geometry.attributes.position;
  for (let i=0; i<cp.count; i++) {
    const bx = cuffBasePos[i*3], by = cuffBasePos[i*3+1], bz = cuffBasePos[i*3+2];
    const chest = Math.exp(-Math.pow((bx + 0.25) / 0.28, 2)) * Math.exp(-Math.pow(bz / 0.42, 2));
    cp.setY(i, by + breath * 0.036 * chest);
  }
  cp.needsUpdate = true;

  const sets = [[chestRings], [mouthRings]];
  for (const [arr] of sets) {
    arr.forEach((r, i) => {
      r.material.color.copy(col);
      if (st === 'cough' || st === 'apnea') {
        r.visible = false;
      } else {
        const n = st === 'snore' ? 3 : 2;
        r.visible = i < n;
        const speed = st === 'snore' ? 0.85 : 0.52;
        const phase = (time * speed + i / n) % 1;
        const s = st === 'snore' ? (0.72 + phase * 1.15) : (0.78 + phase * 0.85);
        r.scale.setScalar(s);
        r.material.opacity = (1 - phase) * (st === 'snore' ? 0.94 : 0.80);
      }
    });
  }
}

let apneaMix = 0, coughMix = 0, snoreMix = 0;
function applyFx(st, time, dt){
  const k = reduce ? 1 : Math.min(1, dt * 7);
  apneaMix += ((st === 'apnea' ? 1 : 0) - apneaMix) * k;
  coughMix += ((st === 'cough' ? 1 : 0) - coughMix) * k;
  snoreMix += ((st === 'snore' ? 1 : 0) - snoreMix) * k;
  sharedUniforms.uApnea.value = apneaMix;
  sharedUniforms.uCough.value = coughMix * 0.85;
  sharedUniforms.uSnore.value = snoreMix;

  coughFx.visible = coughMix > 0.02;
  if (coughFx.visible) {
    const cyc = reduce ? 0.35 : (((time * 1.55) % 1) + 1) % 1;
    const burst = Math.max(0, Math.sin(Math.min(1, cyc / 0.72) * Math.PI));
    const reach = 0.075 + cyc * 0.17;
    coughStrokes.forEach((m) => {
      const dir = m.userData.dir;
      m.position.copy(COUGH_AT).addScaledVector(dir, reach + 0.045);
      m.material.opacity = coughMix * (0.55 + 0.45 * burst);
      const sc = 0.85 + burst * 0.42;
      m.scale.set(sc, 1.05, sc);
    });
    coughCore.position.copy(COUGH_AT);
    coughCore.material.opacity = coughMix * (0.88 + 0.12 * burst);
    coughCore.scale.setScalar(1.15 + burst * 0.55);
    coughTicks.forEach((m) => {
      m.material.opacity = coughMix * (0.72 + 0.28 * burst);
      m.position.y = CHEST.y + 0.03 + (reduce ? 0 : burst * 0.04);
    });
  }

  apneaFx.visible = apneaMix > 0.02;
  if (apneaFx.visible) {
    const pulse = reduce ? 0.5 : 0.5 + 0.5 * Math.sin(time * 0.9);
    apneaChestHalo.material.opacity = apneaMix * 0.96;
    apneaChestInner.material.opacity = apneaMix * 0.72;
    apneaMouthHalo.material.opacity = apneaMix * 0.96;
    pauseBars.forEach((b) => { b.material.opacity = apneaMix * (0.78 + 0.20 * pulse); });
    apneaChestPool.material.uniforms.uOpacity.value = apneaMix * (0.48 + 0.14 * pulse);
    apneaMouthPool.material.uniforms.uOpacity.value = apneaMix * (0.46 + 0.14 * pulse);
  }
}

// ---------- runtime: sync with page simTime / state / character ----------
const sceneEl = document.getElementById('scene');
const reduce = (()=>{ try { return matchMedia('(prefers-reduced-motion: reduce)').matches; } catch(e){ return false; } })();
let closeView = false;
const camWide = { p:new THREE.Vector3(1.18, 2.02, 2.48), t:new THREE.Vector3(-0.22, 0.62, -0.04) };
const camClose = { p:new THREE.Vector3(0.24, 1.56, 1.48), t:new THREE.Vector3(-0.72, 0.72, 0) };
const camCur = { p: camWide.p.clone(), t: camWide.t.clone() };

const variants = {
  minimal: { color:'#5ba4ff', rim:'#e2f1ff', sx:1.0, sz:1.0 },
  office:  { color:'#4f97ff', rim:'#d8ebff', sx:1.0, sz:1.05 },
  elder:   { color:'#84b4ef', rim:'#edf4ff', sx:0.97, sz:0.97 },
  bear:    { color:'#6eadff', rim:'#e6f2ff', sx:1.0, sz:1.0 },
};
const ears = new THREE.Group();
for (const s of [-1, 1]) {
  const ear = new THREE.Mesh(new THREE.SphereGeometry(1, 28, 18), glassMat);
  ear.scale.set(0.038, 0.034, 0.038);
  ear.position.set(-1.02, 0.80, s * 0.072);
  ears.add(ear);
}
ears.visible = false;
smoothBody.add(ears);

function applyChar(c){
  const v = variants[c] || variants.minimal;
  sharedUniforms.uColor.value.set(v.color);
  sharedUniforms.uRim.value.set(v.rim);
  smoothBody.scale.set(v.sx, 1, v.sz);
  ears.visible = c === 'bear';
}

// sky follows time: deep night -> dawn -> morning
const skyStops = [
  [0,   '#101729', 2.05],
  [300, '#121a30', 1.90],
  [390, '#1b2846', 1.65],
  [450, '#2a3c62', 1.38],
  [480, '#3a5078', 1.18],
];
function skyFor(t){
  let i=0; while(i < skyStops.length-2 && t > skyStops[i+1][0]) i++;
  const a=skyStops[i], b=skyStops[i+1];
  const k=Math.max(0, Math.min(1, (t-a[0])/((b[0]-a[0])||1)));
  const c=new THREE.Color(a[1]).lerp(new THREE.Color(b[1]), k);
  return { c, moon: a[2]+(b[2]-a[2])*k };
}

function resize(){
  const host = canvas.parentElement;
  const w = host.clientWidth, h = Math.round(w * (window.innerWidth < 600 ? 0.72 : 0.53));
  if (!w) return;
  W = w; H = h;
  renderer.setSize(w, h, false);
  canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
resize();
window.addEventListener('resize', resize);

// ---------- orbit & zoom (mouse drag / touch drag / pinch), reset button ----------
const orbit = { yaw:0, pitch:0, zoom:1, tYaw:0, tPitch:0, tZoom:1 };
function applyOrbit(cam, target){
  const e = reduce ? 1 : 0.18;
  orbit.yaw += (orbit.tYaw - orbit.yaw) * e;
  orbit.pitch += (orbit.tPitch - orbit.pitch) * e;
  orbit.zoom += (orbit.tZoom - orbit.zoom) * e;
  if (Math.abs(orbit.yaw) < 1e-4 && Math.abs(orbit.pitch) < 1e-4 && Math.abs(orbit.zoom - 1) < 1e-4) return;
  const off = cam.position.clone().sub(target);
  const sph = new THREE.Spherical().setFromVector3(off);
  sph.theta += orbit.yaw;
  sph.phi = Math.max(0.20, Math.min(1.38, sph.phi + orbit.pitch));
  sph.radius = Math.max(0.9, Math.min(7.0, sph.radius * orbit.zoom));
  cam.position.copy(target).add(new THREE.Vector3().setFromSpherical(sph));
}
function resetOrbit(){ orbit.tYaw = 0; orbit.tPitch = 0; orbit.tZoom = 1; if (reduce){ orbit.yaw = 0; orbit.pitch = 0; orbit.zoom = 1; } }

(function setupOrbitControls(){
  const el = canvas;
  el.style.touchAction = 'pan-y';
  el.style.cursor = 'grab';
  const pts = new Map();
  let lastPinch = 0;
  el.addEventListener('pointerdown', (ev)=>{
    if (ev.pointerType === 'mouse' && ev.button !== 0) return;
    pts.set(ev.pointerId, {x:ev.clientX, y:ev.clientY, sx:ev.clientX, sy:ev.clientY, touch:ev.pointerType !== 'mouse', axis:null});
    if (ev.pointerType === 'mouse') { try { el.setPointerCapture(ev.pointerId); } catch(e){} }
    el.style.cursor = 'grabbing';
    if (pts.size === 2) { const ab = [...pts.values()]; lastPinch = Math.hypot(ab[0].x-ab[1].x, ab[0].y-ab[1].y); }
  });
  el.addEventListener('pointermove', (ev)=>{
    if (!pts.has(ev.pointerId)) return;
    const prev = pts.get(ev.pointerId);
    const dx = ev.clientX - prev.x, dy = ev.clientY - prev.y;
    prev.x = ev.clientX; prev.y = ev.clientY;
    if (pts.size === 1) {
      if (prev.touch && pts.size === 1 && ev.pointerType !== 'mouse') {
        if (!prev.axis) {
          const ax = Math.abs(ev.clientX - prev.sx), ay = Math.abs(ev.clientY - prev.sy);
          if (ax < 8 && ay < 8) return;
          prev.axis = ax > ay ? 'x' : 'y';
          if (prev.axis === 'x') { try { el.setPointerCapture(ev.pointerId); } catch(e){} }
        }
        if (prev.axis === 'y') return;
      }
      orbit.tYaw -= dx * 0.008;
      if (prev.touch) { orbit.tPitch -= dy * 0.003; orbit.tPitch = Math.max(-0.85, Math.min(0.70, orbit.tPitch)); return; }
      orbit.tPitch -= dy * 0.006;
      orbit.tPitch = Math.max(-0.85, Math.min(0.70, orbit.tPitch));
    } else if (pts.size === 2) {
      const ab = [...pts.values()];
      const d = Math.hypot(ab[0].x-ab[1].x, ab[0].y-ab[1].y);
      if (lastPinch > 0 && d > 0) orbit.tZoom = Math.max(0.45, Math.min(1.9, orbit.tZoom * (lastPinch / d)));
      lastPinch = d;
    }
  });
  const end = (ev)=>{ pts.delete(ev.pointerId); if (pts.size < 2) lastPinch = 0; if (!pts.size) el.style.cursor = 'grab'; };
  el.addEventListener('pointerup', end);
  el.addEventListener('pointercancel', end);
  el.addEventListener('wheel', (ev)=>{
    if (!(ev.ctrlKey || ev.shiftKey)) return;
    ev.preventDefault();
    orbit.tZoom = Math.max(0.45, Math.min(1.9, orbit.tZoom * (ev.deltaY > 0 ? 1.08 : 0.92)));
  }, {passive:false});
  el.addEventListener('dblclick', resetOrbit);

  const host = el.parentElement;
  const bar = document.createElement('div');
  bar.className = 'orbit-bar';
  bar.setAttribute('role', 'group');
  bar.setAttribute('aria-label', '침실 시점 조절');
  bar.innerHTML = '<button type="button" data-oz="in" aria-label="확대">+</button><button type="button" data-oz="out" aria-label="축소">−</button><button type="button" data-oz="reset">처음 시점</button>';
  host.appendChild(bar);
  bar.addEventListener('click', (ev)=>{
    const b = ev.target.closest('button'); if (!b) return;
    const k = b.getAttribute('data-oz');
    if (k === 'in') orbit.tZoom = Math.max(0.45, orbit.tZoom * 0.82);
    else if (k === 'out') orbit.tZoom = Math.min(1.9, orbit.tZoom * 1.2);
    else resetOrbit();
  });
  const style = document.createElement('style');
  style.textContent = '.orbit-bar{position:absolute;left:50%;transform:translateX(-50%);bottom:12px;z-index:4;display:none;gap:6px}.stage-card.has-3d .orbit-bar{display:flex}.orbit-bar button{appearance:none;border:1px solid rgba(191,219,254,.45);background:rgba(15,23,42,.62);color:#E0ECFF;font-size:12px;font-weight:800;border-radius:999px;min-width:30px;padding:5px 10px;cursor:pointer;backdrop-filter:blur(8px)}.orbit-bar button:hover{background:rgba(96,165,250,.35)}@media (max-width:600px){.orbit-bar{left:50%;bottom:46px}.orbit-bar button{font-size:11px;padding:4px 8px}}';
  document.head.appendChild(style);
})();

let last = performance.now();
let phase = 0;
let coughKick = 0;
let prevState = '';
function loop3d(now){
  const dt = Math.max(0, Math.min(0.05, (now - last) / 1000)); last = now;
  const st = sceneEl.getAttribute('data-state') || 'calm';
  const ch = sceneEl.getAttribute('data-char') || 'minimal';
  applyChar(ch);
  if (st !== prevState) { if (st === 'cough') coughKick = 1; prevState = st; }
  coughKick = Math.max(0, coughKick - dt * 2.2);
  if (!reduce) phase += dt * (st === 'snore' ? 2.2 : 1.55);
  const t = +(document.getElementById('timeSlider') || {value:0}).value || 0;
  const sky = skyFor(t);
  scene.background.copy(sky.c); scene.fog.color.copy(sky.c);
  moon.intensity = sky.moon;

  applyState(st, reduce ? 0.6 : phase);
  applyFx(st, reduce ? 0.6 : phase, dt);

  const shake = (st === 'cough' && !reduce) ? Math.sin(coughKick * Math.PI * 3) * coughKick * 0.011 : 0;
  smoothBody.position.x = shake;
  smoothBody.position.y = Math.abs(shake) * 0.35;

  const goal = closeView ? camClose : camWide;
  const k = reduce ? 1 : Math.min(1, dt * 4);
  camCur.p.lerp(goal.p, k); camCur.t.lerp(goal.t, k);
  const back = W < 520 ? 1.08 : 1.0;
  camera.position.copy(camCur.t).add(camCur.p.clone().sub(camCur.t).multiplyScalar(back));
  applyOrbit(camera, camCur.t);
  camera.lookAt(camCur.t);
  renderer.render(scene, camera);
  requestAnimationFrame(loop3d);
}
requestAnimationFrame(loop3d);

window.Bamsum3D = {
  setClose(v){ closeView = !!v; resetOrbit(); },
  isClose(){ return closeView; },
  resetView: resetOrbit,
  setOrbit(yaw, pitch, zoom){
    orbit.tYaw = yaw; orbit.tPitch = pitch; orbit.tZoom = zoom;
    orbit.yaw = yaw; orbit.pitch = pitch; orbit.zoom = zoom;
  }
};
canvas.parentElement.classList.add('has-3d');
} catch (e) { console.warn('3D scene unavailable', e); }
})();
