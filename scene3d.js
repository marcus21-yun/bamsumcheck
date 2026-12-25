/* 밤숨체크 3D 침실 — 코드로 생성한 반투명 블루 글래스 실루엣 (외부 모델 없음). three.js MIT */
(function(){
if (!window.THREE || !document.getElementById('gl3d')) return;
try {
const q = new URLSearchParams(location.search);
let W = 960, H = 510;
const canvas = document.getElementById('gl3d');
const renderer = new THREE.WebGLRenderer({antialias:true, canvas, alpha:false});
renderer.setPixelRatio(Math.min(2, window.devicePixelRatio||1));
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
renderer.outputColorSpace = THREE.SRGBColorSpace;
const scene = new THREE.Scene();
scene.background = new THREE.Color('#141a2e');
scene.fog = new THREE.Fog('#141a2e', 7, 14);
const camera = new THREE.PerspectiveCamera(34, W/H, 0.05, 60);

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

// lights
scene.add(new THREE.HemisphereLight('#9fb6ee', '#3a2a2a', 1.1));
scene.add(new THREE.AmbientLight('#6f7fb0', 0.35));
const moon = new THREE.DirectionalLight('#60A5FA', 2.2);
moon.position.set(2.4, 4.0, -0.6); moon.target.position.set(-0.4, 0.5, 0);
moon.castShadow = true; moon.shadow.mapSize.set(2048,2048);
Object.assign(moon.shadow.camera, {left:-4, right:4, top:4, bottom:-4, near:0.5, far:12});
moon.shadow.bias = -0.0005; moon.shadow.normalBias = 0.02; moon.shadow.radius = 4;
scene.add(moon); scene.add(moon.target);
const fill = new THREE.DirectionalLight('#dbe6ff', 0.6); fill.position.set(0.5, 2.0, 4); scene.add(fill);
const lamp = new THREE.PointLight('#F5B971', 6, 7, 1.6); lamp.position.set(-2.35, 1.25, -0.3); lamp.castShadow = true; lamp.shadow.mapSize.set(1024,1024); lamp.shadow.bias=-0.002;
scene.add(lamp);

// room
const floor = new THREE.Mesh(new THREE.PlaneGeometry(16,12), new THREE.MeshStandardMaterial({color:'#3b2c2a', roughness:0.8}));
floor.rotation.x=-Math.PI/2; floor.receiveShadow=true; scene.add(floor);
const wallMat = new THREE.MeshStandardMaterial({color:'#2a2c45', roughness:0.95});
const back = new THREE.Mesh(new THREE.PlaneGeometry(16,7), wallMat); back.position.set(0,3.5,-1.75); back.receiveShadow=true; scene.add(back);
const leftW = new THREE.Mesh(new THREE.PlaneGeometry(12,7), wallMat); leftW.rotation.y=Math.PI/2; leftW.position.set(-3.6,3.5,0); leftW.receiveShadow=true; scene.add(leftW);
// baseboard
const base = new THREE.Mesh(new THREE.BoxGeometry(16,0.12,0.03), new THREE.MeshStandardMaterial({color:'#4a3a3a', roughness:0.7})); base.position.set(0,0.06,-1.73); scene.add(base);

// window
const frameMat = new THREE.MeshStandardMaterial({color:'#7a5642', roughness:0.6});
const wf = new THREE.Mesh(roundedBox(1.6,1.4,0.08,0.03), frameMat); wf.position.set(1.55,2.3,-1.7); wf.castShadow=true; scene.add(wf);
const glass = new THREE.Mesh(new THREE.PlaneGeometry(1.38,1.18), new THREE.MeshStandardMaterial({color:'#0d1f45', emissive:'#1d3f7a', emissiveIntensity:0.9, roughness:0.3}));
glass.position.set(1.55,2.3,-1.65); scene.add(glass);
const mull1 = new THREE.Mesh(new THREE.BoxGeometry(0.035,1.18,0.03), frameMat); mull1.position.set(1.55,2.3,-1.63); scene.add(mull1);
const mull2 = new THREE.Mesh(new THREE.BoxGeometry(1.38,0.035,0.03), frameMat); mull2.position.set(1.55,2.3,-1.63); scene.add(mull2);
const moonDisc = new THREE.Mesh(new THREE.CircleGeometry(0.17,40), new THREE.MeshBasicMaterial({color:'#e8f0ff'})); moonDisc.position.set(1.85,2.52,-1.64); scene.add(moonDisc);
const halo = new THREE.Mesh(new THREE.CircleGeometry(0.34,40), new THREE.MeshBasicMaterial({color:'#60A5FA', transparent:true, opacity:0.25, blending:THREE.AdditiveBlending, depthWrite:false})); halo.position.set(1.85,2.52,-1.635); scene.add(halo);
// moonbeam on floor/wall: translucent plane
const beam = new THREE.Mesh(new THREE.PlaneGeometry(1.3,3.2), new THREE.MeshBasicMaterial({color:'#60A5FA', transparent:true, opacity:0.07, blending:THREE.AdditiveBlending, depthWrite:false}));
beam.position.set(1.0,1.2,-1.0); beam.rotation.set(-Math.PI/2.6, 0, 0.35); scene.add(beam);

// nightstand + lamp
const wood = new THREE.MeshStandardMaterial({color:'#6a4634', roughness:0.6});
const stand = new THREE.Mesh(roundedBox(0.72,0.62,0.56,0.04), wood); stand.position.set(-2.35,0.31,-0.55); stand.castShadow=true; stand.receiveShadow=true; scene.add(stand);
const drawer = new THREE.Mesh(roundedBox(0.6,0.2,0.02,0.01), new THREE.MeshStandardMaterial({color:'#553626', roughness:0.6})); drawer.position.set(-2.35,0.36,-0.26); scene.add(drawer);
const knob = new THREE.Mesh(new THREE.SphereGeometry(0.025,12,8), new THREE.MeshStandardMaterial({color:'#d9b48a', roughness:0.4, metalness:0.6})); knob.position.set(-2.35,0.36,-0.24); scene.add(knob);
const lampBase = new THREE.Mesh(new THREE.CylinderGeometry(0.09,0.11,0.04,24), new THREE.MeshStandardMaterial({color:'#3a2a22', roughness:0.5})); lampBase.position.set(-2.35,0.64,-0.55); scene.add(lampBase);
const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.02,0.025,0.3,16), new THREE.MeshStandardMaterial({color:'#4a362a', roughness:0.5})); stem.position.set(-2.35,0.8,-0.55); scene.add(stem);
const shade = new THREE.Mesh(new THREE.CylinderGeometry(0.16,0.24,0.28,32,1,true), new THREE.MeshStandardMaterial({color:'#f6c98a', emissive:'#F5B971', emissiveIntensity:1.6, side:THREE.DoubleSide, roughness:0.8}));
shade.position.set(-2.35,1.05,-0.55); scene.add(shade);
const shadeTop = new THREE.Mesh(new THREE.CircleGeometry(0.16,32), new THREE.MeshStandardMaterial({color:'#f6c98a', emissive:'#F5B971', emissiveIntensity:0.8})); shadeTop.rotation.x=-Math.PI/2; shadeTop.position.set(-2.35,1.19,-0.55); scene.add(shadeTop);

// bed
const frameMat2 = new THREE.MeshStandardMaterial({color:'#6b4736', roughness:0.55});
const frame = new THREE.Mesh(roundedBox(2.56,0.26,1.66,0.05,8), frameMat2); frame.position.set(0,0.2,0); frame.castShadow=true; frame.receiveShadow=true; scene.add(frame);
for (const [x,z] of [[-1.18,-0.74],[1.18,-0.74],[-1.18,0.74],[1.18,0.74]]) { const leg = new THREE.Mesh(roundedBox(0.1,0.12,0.1,0.02), frameMat2); leg.position.set(x,0.06,z); leg.castShadow=true; scene.add(leg); }
const headboard = new THREE.Mesh(roundedBox(0.1,1.05,1.76,0.045,8), frameMat2); headboard.position.set(-1.3,0.62,0); headboard.castShadow=true; headboard.receiveShadow=true; scene.add(headboard);
const footboard = new THREE.Mesh(roundedBox(0.08,0.62,1.7,0.035,8), frameMat2); footboard.position.set(1.28,0.4,0); footboard.castShadow=true; footboard.receiveShadow=true; scene.add(footboard);
const mattress = new THREE.Mesh(roundedBox(2.44,0.22,1.54,0.07,10), new THREE.MeshStandardMaterial({color:'#e9dccb', roughness:0.92})); mattress.position.set(0,0.44,0); mattress.castShadow=true; mattress.receiveShadow=true; scene.add(mattress);
const sheet = new THREE.Mesh(roundedBox(2.40,0.03,1.50,0.014,6), new THREE.MeshStandardMaterial({color:'#f4ebdf', roughness:0.9})); sheet.position.set(0,0.555,0); sheet.receiveShadow=true; scene.add(sheet);
const pillowMat = new THREE.MeshStandardMaterial({color:'#f7efe4', roughness:0.95});
const pillow = new THREE.Mesh(roundedBox(0.62,0.14,0.86,0.065,12), pillowMat); pillow.position.set(-0.9,0.62,0); pillow.rotation.z = 0.04; pillow.castShadow=true; pillow.receiveShadow=true; scene.add(pillow);
const MATTRESS_TOP = 0.57;

window.scene=scene; window.camera=camera; window.renderer=renderer;

// smooth glass sleeper from blended ellipsoid distance field (surface nets)
function sdEllipsoid(px,py,pz, r){
  const k0 = Math.hypot(px/r[0], py/r[1], pz/r[2]);
  const k1 = Math.hypot(px/(r[0]*r[0]), py/(r[1]*r[1]), pz/(r[2]*r[2]));
  return k1 === 0 ? -Math.min(...r) : k0*(k0-1)/k1;
}
function smin(a,b,k){ const h=Math.max(k-Math.abs(a-b),0)/k; return Math.min(a,b)-h*h*k*0.25; }
function smax(a,b,k){ return -smin(-a,-b,k); }

function sleeperField(parts, k){
  return function(x,y,z){
    let d = 1e9;
    for (const p of parts){
      const e = sdEllipsoid(x-p[0], y-p[1], z-p[2], [p[3],p[4],p[5]]);
      d = d===1e9 ? e : smin(d, e, k);
    }
    return d;
  };
}

// naive surface nets
function surfaceNets(f, min, max, res){
  const [nx,ny,nz] = res;
  const sx=(max[0]-min[0])/nx, sy=(max[1]-min[1])/ny, sz=(max[2]-min[2])/nz;
  const gx=nx+1, gy=ny+1, gz=nz+1;
  const val = new Float32Array(gx*gy*gz);
  const gi=(i,j,k)=>(k*gy+j)*gx+i;
  for(let k=0;k<gz;k++) for(let j=0;j<gy;j++) for(let i=0;i<gx;i++){
    val[gi(i,j,k)] = f(min[0]+i*sx, min[1]+j*sy, min[2]+k*sz);
  }
  const cell = new Int32Array(nx*ny*nz).fill(-1);
  const ci=(i,j,k)=>(k*ny+j)*nx+i;
  const positions=[];
  const corners=[[0,0,0],[1,0,0],[1,1,0],[0,1,0],[0,0,1],[1,0,1],[1,1,1],[0,1,1]];
  const edges=[[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]];
  for(let k=0;k<nz;k++) for(let j=0;j<ny;j++) for(let i=0;i<nx;i++){
    const v=corners.map(c=>val[gi(i+c[0],j+c[1],k+c[2])]);
    let mask=0; for(let c=0;c<8;c++) if(v[c]<0) mask|=1<<c;
    if(mask===0||mask===255) continue;
    let ax=0,ay=0,az=0,n=0;
    for(const [a,b] of edges){
      if((v[a]<0)===(v[b]<0)) continue;
      const t=v[a]/(v[a]-v[b]);
      const ca=corners[a], cb=corners[b];
      ax+=ca[0]+(cb[0]-ca[0])*t; ay+=ca[1]+(cb[1]-ca[1])*t; az+=ca[2]+(cb[2]-ca[2])*t; n++;
    }
    cell[ci(i,j,k)] = positions.length/3;
    positions.push(min[0]+(i+ax/n)*sx, min[1]+(j+ay/n)*sy, min[2]+(k+az/n)*sz);
  }
  const indices=[];
  // for each grid edge between inside/outside, connect 4 cells around it
  for(let k=1;k<nz;k++) for(let j=1;j<ny;j++) for(let i=1;i<nx;i++){
    const v0=val[gi(i,j,k)];
    // x edge
    if(i<nx){
      const v1=val[gi(i+1,j,k)];
      if((v0<0)!==(v1<0)){
        const a=cell[ci(i,j-1,k-1)], b=cell[ci(i,j,k-1)], c=cell[ci(i,j,k)], d=cell[ci(i,j-1,k)];
        if(a>=0&&b>=0&&c>=0&&d>=0){ if(v0<0) indices.push(a,b,c, a,c,d); else indices.push(a,c,b, a,d,c); }
      }
    }
    // y edge
    {
      const v1=val[gi(i,j+1,k)];
      if((v0<0)!==(v1<0)){
        const a=cell[ci(i-1,j,k-1)], b=cell[ci(i,j,k-1)], c=cell[ci(i,j,k)], d=cell[ci(i-1,j,k)];
        if(a>=0&&b>=0&&c>=0&&d>=0){ if(v0<0) indices.push(a,c,b, a,d,c); else indices.push(a,b,c, a,c,d); }
      }
    }
    // z edge
    {
      const v1=val[gi(i,j,k+1)];
      if((v0<0)!==(v1<0)){
        const a=cell[ci(i-1,j-1,k)], b=cell[ci(i,j-1,k)], c=cell[ci(i,j,k)], d=cell[ci(i-1,j,k)];
        if(a>=0&&b>=0&&c>=0&&d>=0){ if(v0<0) indices.push(a,b,c, a,c,d); else indices.push(a,c,b, a,d,c); }
      }
    }
  }
  const g=new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions,3));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}


const TOP = 0.57;

// ---------- glass sleeper: inflated silhouette of head + neck + shoulders + upper chest ----------
// outline in (x,z), head toward -x, lying on back. Built as a dome whose height follows distance to outline.
function silhouetteGeometry(){
  // polygon outline, clockwise, upper half then mirror
  const half = [
    [-1.12, 0.00],
    [-1.10, 0.075],
    [-1.04, 0.118],
    [-0.96, 0.128],
    [-0.88, 0.112],
    [-0.835, 0.075],
    [-0.80, 0.052],   // neck
    [-0.75, 0.075],
    [-0.70, 0.20],
    [-0.64, 0.30],    // shoulder
    [-0.55, 0.335],
    [-0.46, 0.33],    // upper arm outer
    [-0.40, 0.30],
    [-0.36, 0.25],
    [-0.34, 0.215],   // torso side
    [-0.20, 0.205],
    [-0.05, 0.20],
  ];
  const pts = [];
  for (const p of half) pts.push(p);
  for (let i = half.length - 2; i >= 1; i--) pts.push([half[i][0], -half[i][1]]);
  return pts;
}

function buildBody(){
  const x0=-1.20, x1=0.05, z0=-0.46, z1=0.46;
  const NX=220, NZ=170;
  // ellipsoid bumps: [cx, cz, rx, rz, height, power]
  const bumps = [
    [-0.965, 0, 0.135, 0.112, 0.150, 1.0],   // head
    [-0.815, 0, 0.075, 0.052, 0.070, 1.0],   // neck
    [-0.66, 0, 0.13, 0.30, 0.105, 1.3],      // shoulders
    [-0.62, 0.30, 0.11, 0.075, 0.085, 1.0],  // shoulder L
    [-0.62,-0.30, 0.11, 0.075, 0.085, 1.0],
    [-0.42, 0, 0.20, 0.215, 0.125, 1.2],     // chest
    [-0.20, 0, 0.16, 0.20, 0.105, 1.2],      // upper torso under blanket edge
    [-0.46, 0.30, 0.17, 0.055, 0.070, 1.0],  // upper arm
    [-0.46,-0.30, 0.17, 0.055, 0.070, 1.0],
    [-0.24, 0.27, 0.14, 0.048, 0.055, 1.0],  // forearm
    [-0.24,-0.27, 0.14, 0.048, 0.055, 1.0],
  ];
  function bump(x,z,b){
    const u=(x-b[0])/b[2], v=(z-b[1])/b[3];
    const d=u*u+v*v;
    if(d>=1) return 0;
    return b[4]*Math.pow(1-d, 0.5*b[5]+0.15);
  }
  function height(x,z){
    // smooth union
    let s=0;
    for(const b of bumps){ const h=bump(x,z,b); s += Math.pow(h, 3); }
    let y=Math.pow(s, 1/3);
    if(y < 0.006) return -1;
    // face: nose ridge, brow, lips, chin — face points up
    const nose = Math.exp(-Math.pow((x+0.975)/0.030,2) - Math.pow(z/0.022,2));
    const bridge = Math.exp(-Math.pow((x+0.94)/0.05,2) - Math.pow(z/0.016,2));
    const brow = Math.exp(-Math.pow((x+0.905)/0.025,2)) * Math.exp(-Math.pow(z/0.07,2)) * 0.0;
    const lips = Math.exp(-Math.pow((x+1.035)/0.016,2) - Math.pow(z/0.034,2));
    const chin = Math.exp(-Math.pow((x+1.075)/0.028,2) - Math.pow(z/0.04,2));
    y += 0.030*nose + 0.012*bridge + 0.010*lips + 0.008*chin;
    // eye sockets slight
    const eyeL = Math.exp(-Math.pow((x+0.925)/0.018,2) - Math.pow((z-0.042)/0.022,2));
    const eyeR = Math.exp(-Math.pow((x+0.925)/0.018,2) - Math.pow((z+0.042)/0.022,2));
    y -= 0.006*(eyeL+eyeR);
    // collarbone hint
    return y;
  }
  const verts=[], indices=[];
  const map=new Int32Array((NX+1)*(NZ+1)).fill(-1);
  const id=(i,j)=>j*(NX+1)+i;
  for(let j=0;j<=NZ;j++) for(let i=0;i<=NX;i++){
    const x=x0+(x1-x0)*i/NX, z=z0+(z1-z0)*j/NZ;
    const h=height(x,z);
    if(h<0) continue;
    map[id(i,j)]=verts.length/3;
    verts.push(x, TOP+0.012+h, z);
  }
  for(let j=0;j<NZ;j++) for(let i=0;i<NX;i++){
    const a=map[id(i,j)], b=map[id(i+1,j)], c=map[id(i,j+1)], d=map[id(i+1,j+1)];
    if(a<0||b<0||c<0||d<0) continue;
    indices.push(a,c,b, b,c,d);
  }
  const g=new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(verts,3));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}


const glassMat = new THREE.ShaderMaterial({
  transparent:true,
  depthWrite:true,
  side:THREE.FrontSide,
  uniforms:{
    uColor:{value:new THREE.Color('#6aa8ff')},
    uRim:{value:new THREE.Color('#d6e8ff')},
    uTime:{value:0},
    uBreath:{value:0},
  },
  vertexShader:`
    varying vec3 vN; varying vec3 vV; varying vec3 vP;
    uniform float uBreath;
    void main(){
      vec3 p = position;
      // breathing lifts chest area (x around -0.45)
      float chest = exp(-pow((p.x + 0.42)/0.26, 2.0)) * exp(-pow(p.z/0.24, 2.0));
      p.y += uBreath * 0.048 * chest;
      vec4 mv = modelViewMatrix * vec4(p,1.0);
      vN = normalize(normalMatrix * normal);
      vV = normalize(-mv.xyz);
      vP = p;
      gl_Position = projectionMatrix * mv;
    }`,
  fragmentShader:`
    varying vec3 vN; varying vec3 vV; varying vec3 vP;
    uniform vec3 uColor; uniform vec3 uRim;
    void main(){
      vec3 N = normalize(vN);
      if(!gl_FrontFacing) N = -N;
      float ndv = max(dot(N, normalize(vV)), 0.0);
      float fres = pow(1.0 - ndv, 2.6);
      float top = smoothstep(-0.1, 0.9, N.y);
      // inner depth: deeper blue where the surface faces us, bright rim at edges
      vec3 inner = mix(uColor*0.55, uColor*0.95, top);
      vec3 col = mix(inner, uRim, smoothstep(0.15, 0.95, fres));
      col += uRim * pow(fres, 4.0) * 0.55;
      // soft highlights
      vec3 L = normalize(vec3(-0.35, 0.9, 0.45));
      vec3 Hv = normalize(L + normalize(vV));
      float spec = pow(max(dot(N, Hv), 0.0), 60.0);
      float broad = pow(max(dot(N, Hv), 0.0), 8.0);
      col += spec * 0.75 + broad * 0.08;
      // warm lamp kiss on the left side
      float warm = max(dot(N, normalize(vec3(-0.9, 0.35, 0.2))), 0.0);
      col += vec3(0.18, 0.10, 0.04) * warm * 0.5;
      float alpha = 0.42 + fres*0.55 + spec*0.30;
      gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.95));
    }`
});
const body = new THREE.Mesh(buildBody(), glassMat);
body.renderOrder = 3;
scene.add(body);
window.body = body;
// smooth primitive sleeper (replaces jagged heightfield)
scene.remove(body);
const sleeper = new THREE.Group();
function ell(rx,ry,rz,x,y,z, rotz){
  const m=new THREE.Mesh(new THREE.SphereGeometry(1, 48, 32), glassMat);
  m.scale.set(rx,ry,rz); m.position.set(x,y,z);
  if(rotz) m.rotation.z=rotz;
  m.renderOrder=3;
  sleeper.add(m); return m;
}
const pillowTop = 0.69;
// head resting on pillow, face up
ell(0.125, 0.105, 0.108, -0.96, pillowTop+0.055, 0);
// nose
ell(0.028, 0.026, 0.020, -0.955, pillowTop+0.145, 0);
// lips
ell(0.016, 0.010, 0.032, -1.035, pillowTop+0.125, 0);
// chin
ell(0.030, 0.022, 0.040, -1.07, pillowTop+0.10, 0);
// neck
ell(0.07, 0.045, 0.05, -0.82, 0.66, 0);
// shoulders
ell(0.13, 0.075, 0.31, -0.66, 0.66, 0);
// chest
ell(0.24, 0.095, 0.22, -0.42, 0.655, 0);
// arms
ell(0.18, 0.045, 0.05, -0.46, 0.64, 0.30);
ell(0.18, 0.045, 0.05, -0.46, 0.64, -0.30);
ell(0.15, 0.038, 0.042, -0.22, 0.625, 0.27);
ell(0.15, 0.038, 0.042, -0.22, 0.625, -0.27);
// scene.add(sleeper);
window.sleeper = sleeper;

const PT = 0.69;
const parts = [
  [-0.955, PT+0.062, 0, 0.140, 0.108, 0.114],  // head: smooth oval resting on pillow
  [-0.962, PT+0.150, 0, 0.024, 0.020, 0.017],  // nose (subtle)
  [-0.885, PT+0.048, 0, 0.095, 0.086, 0.100],  // head-neck join
  [-0.815, 0.690, 0, 0.110, 0.086, 0.108],     // neck: full, continuous
  [-0.735, 0.678, 0, 0.120, 0.088, 0.165],     // neck-shoulder join
  [-0.65, 0.650, 0, 0.14, 0.082, 0.31],        // shoulders
  [-0.42, 0.642, 0, 0.25, 0.105, 0.225],       // chest
  [-0.20, 0.625, 0, 0.16, 0.088, 0.20],        // torso to blanket
  [-0.46, 0.625, 0.30, 0.19, 0.048, 0.052],    // arm
  [-0.46, 0.625,-0.30, 0.19, 0.048, 0.052],
  [-0.22, 0.615, 0.27, 0.15, 0.040, 0.044],
  [-0.22, 0.615,-0.27, 0.15, 0.040, 0.044],
];
const field = sleeperField(parts, 0.085);
// cut everything below the pillow/sheet plane so the body rests, not floats: intersect with half space y > surface
const surf = (x)=> x < -0.62 ? PT - 0.03 : 0.585;
const f = (x,y,z)=> Math.max(field(x,y,z), surf(x) - y);
const geo = surfaceNets(f, [-1.16, 0.55, -0.42], [-0.02, 0.90, 0.42], [150, 46, 110]);
const smoothBody = new THREE.Mesh(geo, glassMat);
smoothBody.renderOrder = 3;
scene.add(smoothBody);
window.smoothBody = smoothBody;
console.log('SMOOTH', geo.attributes.position.count, geo.index.count);


 console.log('BODY', body.geometry.attributes.position.count, JSON.stringify(body.geometry.boundingBox || (body.geometry.computeBoundingBox(), body.geometry.boundingBox)));

// ---------- blanket: continuous soft cloth, no holes ----------
const BX0=-0.26, BX1=1.19, BZ=0.72;
const bg = new THREE.PlaneGeometry(BX1-BX0, BZ*2, 120, 80);
bg.rotateX(-Math.PI/2);
const basePos = bg.attributes.position.array.slice();
function blanketY(x,z){
  const t=(x-BX0)/(BX1-BX0);
  // body mound under blanket: wide at hips, narrower toward feet, two legs hinted
  const halfW = 0.36 - 0.05*t;
  const u = Math.abs(z)/halfW;
  const prof = u>=1 ? 0 : Math.pow(Math.cos(u*Math.PI/2), 0.8);
  const along = 0.20 + 0.025*Math.exp(-Math.pow((x+0.05)/0.22,2)) - 0.045*t;
  let y = TOP + 0.012 + along*prof;
  // legs separation subtle
  const legs = Math.exp(-Math.pow((z-0.09)/0.06,2)) + Math.exp(-Math.pow((z+0.09)/0.06,2));
  y += 0.012*legs*prof*Math.max(0, t-0.35);
  // folds
  y += (0.010*Math.sin(x*18 + z*5) + 0.006*Math.sin(x*7 - z*12 + 1.3)) * (0.35+0.65*prof);
  // rolled edge at chest
  const edge = Math.exp(-Math.pow((x-BX0)/0.045,2));
  y += 0.016*edge*(0.3+0.7*prof);
  // drape down outside mattress edges
  // edges curl gently down onto the sheet but never below the mattress top
  const edgeZ = Math.max(0, Math.abs(z) - 0.64);
  y -= edgeZ * 0.25;
  const edgeX = Math.max(0, x - 1.12);
  y -= edgeX * 0.3;
  y = Math.max(y, TOP + 0.006);
  return y;
}
const bp = bg.attributes.position;
for(let i=0;i<bp.count;i++){
  const x=bp.getX(i)+(BX0+BX1)/2, z=bp.getZ(i);
  bp.setY(i, blanketY(x,z));
  // soft curved hem: remap the cloth so its chest edge arcs over the shoulders instead of cutting straight
  const zn = Math.min(1, Math.abs(z)/0.70);
  const edge = (BX0 + 0.10) - 0.26*Math.cos(zn*Math.PI/2) + 0.10*zn*zn;
  const nx = edge + (x - BX0) * (BX1 - edge) / (BX1 - BX0);
  bp.setX(i, nx - (BX0+BX1)/2);
}
bg.computeVertexNormals();
const blanketMat = new THREE.MeshStandardMaterial({color:'#3a465c', roughness:0.93, metalness:0.0, side:THREE.DoubleSide});
const blanket = new THREE.Mesh(bg, blanketMat);
blanket.position.x=(BX0+BX1)/2;
blanket.castShadow=true; blanket.receiveShadow=true;
scene.add(blanket);
window.blanketBase = basePos;

// ---------- glow rings ----------
function ring(radius, tube, color){
  const m = new THREE.Mesh(new THREE.TorusGeometry(radius, tube*1.7, 12, 96), new THREE.MeshBasicMaterial({color, transparent:true, opacity:0.9, depthWrite:false, toneMapped:false}));
  m.rotation.x = Math.PI/2;
  m.renderOrder = 5;
  return m;
}
const chestRings = [0,1,2].map(i=>{ const r=ring(0.15+i*0.045, 0.006, '#60A5FA'); r.position.set(-0.40, TOP+0.235, 0); scene.add(r); return r; });
const mouthRings = [0,1,2].map(i=>{ const r=ring(0.045+i*0.022, 0.004, '#60A5FA'); r.position.set(-1.035, 0.69+0.17, 0.0); scene.add(r); return r; });

// camera
const view = q.get('view') || 'wide';
if (view==='close'){ camera.position.set(-0.55, 1.25, 0.85); camera.lookAt(-0.85, 0.72, 0); }
else if (view==='top'){ camera.position.set(-0.1, 4.0, 0.01); camera.lookAt(-0.1, 0.5, 0); }
else { camera.position.set(0.15, 1.75, 2.55); camera.lookAt(-0.45, 0.62, 0); }

const stateName = q.get('st') || 'calm';
const tsec = +(q.get('t') || 1.2);
function applyState(st, time){
  const colors = {calm:'#60A5FA', cough:'#F5B971', snore:'#FB923C', apnea:'#FB7185'};
  const col = new THREE.Color(colors[st] || colors.calm);
  const breath = st==='apnea' ? 0 : Math.sin(time * (st==='snore'? 2.2 : 1.6));
  glassMat.uniforms.uBreath.value = breath;
  // blanket breathing
  const p = blanket.geometry.attributes.position;
  for(let i=0;i<p.count;i++){
    const lx=p.getX(i), z=p.getZ(i);
    const x=lx+(BX0+BX1)/2;
    const y0=blanketY(x,z);
    const chest = Math.exp(-Math.pow((x+0.12)/0.28,2));
    p.setY(i, Math.max(TOP + 0.008, y0 + breath*0.046*chest));
  }
  p.needsUpdate=true;
  blanket.geometry.computeVertexNormals();
  const sets=[[chestRings, 0.16],[mouthRings, 0.05]];
  for(const [arr, base] of sets){
    arr.forEach((r,i)=>{
      r.material.color.copy(col);
      if(st==='apnea'){
        r.visible = i===0;
        r.scale.setScalar(1);
        r.material.opacity = 0.55;
      } else {
        const n = st==='snore' ? 3 : (st==='cough' ? 2 : 2);
        r.visible = i<n;
        const phase = (time*0.55 + i/n) % 1;
        const s = 0.75 + phase*0.9;
        r.scale.setScalar(s);
        r.material.opacity = (1-phase)*0.85;
      }
    });
  }
}



// ---------- runtime: sync with page simTime / state / character ----------
const sceneEl = document.getElementById('scene');
const reduce = (()=>{ try { return matchMedia('(prefers-reduced-motion: reduce)').matches; } catch(e){ return false; } })();
let closeView = false;
const camWide = { p:new THREE.Vector3(1.15, 2.15, 2.55), t:new THREE.Vector3(-0.15, 0.58, 0) };
const camClose = { p:new THREE.Vector3(0.35, 1.85, 1.85), t:new THREE.Vector3(-0.55, 0.68, 0) };
const camCur = { p: camWide.p.clone(), t: camWide.t.clone() };

// character variants: tint + small shape accents, all glass
const variants = {
  minimal: { color:'#6aa8ff', rim:'#d6e8ff', sx:1, sz:1 },
  office:  { color:'#5b9dff', rim:'#cfe3ff', sx:1.0, sz:1.06 },
  elder:   { color:'#8fb8f0', rim:'#e6efff', sx:0.97, sz:0.98 },
  bear:    { color:'#79b0ff', rim:'#e0eeff', sx:1.0, sz:1.0 },
};
const ears = new THREE.Group();
for (const s of [-1, 1]) {
  const ear = new THREE.Mesh(new THREE.SphereGeometry(1, 32, 20), glassMat);
  ear.scale.set(0.045, 0.04, 0.045);
  ear.position.set(-0.93, PT + 0.12, s * 0.085);
  ears.add(ear);
}
ears.visible = false;
smoothBody.add(ears);
// ears are children of body; body has no transform so ok

function applyChar(c){
  const v = variants[c] || variants.minimal;
  glassMat.uniforms.uColor.value.set(v.color);
  glassMat.uniforms.uRim.value.set(v.rim);
  smoothBody.scale.set(v.sx, 1, v.sz);
  ears.visible = c === 'bear';
}

// sky follows time: deep night -> dawn -> morning, via background + moon light
const skyStops = [
  [0,   '#141a2e', 2.2],
  [300, '#151d36', 2.0],
  [390, '#1d2a4a', 1.7],
  [450, '#2c3d63', 1.4],
  [480, '#3d5278', 1.2],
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

let last = performance.now();
let phase = 0;
let coughKick = 0;
let prevState = '';
function loop3d(now){
  const dt = Math.min(0.05, (now - last) / 1000); last = now;
  const st = sceneEl.getAttribute('data-state') || 'calm';
  const ch = sceneEl.getAttribute('data-char') || 'minimal';
  applyChar(ch);
  if (st !== prevState) { if (st === 'cough') coughKick = 1; prevState = st; }
  coughKick = Math.max(0, coughKick - dt * 2.2);
  if (!reduce) phase += dt * (st === 'snore' ? 2.2 : 1.6);
  const t = +(document.getElementById('timeSlider') || {value:0}).value || 0;
  const sky = skyFor(t);
  scene.background.copy(sky.c); scene.fog.color.copy(sky.c);
  moon.intensity = sky.moon;

  applyState(st, reduce ? 0.6 : phase);
  if (st === 'cough' && !reduce) {
    // small flinch on the chest rings
    chestRings.forEach(r => { r.position.y = TOP + 0.235 + Math.sin(coughKick * Math.PI) * 0.02; });
  }
  const shake = (st === 'cough' && !reduce) ? Math.sin(coughKick * Math.PI * 3) * coughKick * 0.012 : 0;
  smoothBody.position.x = shake;
  smoothBody.position.y = Math.abs(shake) * 0.4;

  // camera
  const goal = closeView ? camClose : camWide;
  const k = reduce ? 1 : Math.min(1, dt * 4);
  camCur.p.lerp(goal.p, k); camCur.t.lerp(goal.t, k);
  // mobile: pull back a little
  const back = W < 520 ? 1.08 : 1.0;
  camera.position.copy(camCur.t).add(camCur.p.clone().sub(camCur.t).multiplyScalar(back));
  camera.lookAt(camCur.t);
  renderer.render(scene, camera);
  requestAnimationFrame(loop3d);
}
requestAnimationFrame(loop3d);
window.Bamsum3D = { setClose(v){ closeView = !!v; }, isClose(){ return closeView; } };
canvas.parentElement.classList.add('has-3d');
} catch (e) { console.warn('3D scene unavailable', e); }
})();
