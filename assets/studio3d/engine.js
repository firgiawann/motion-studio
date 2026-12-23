import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

const canvas = document.getElementById("stage");
const captionEl = document.getElementById("caption");
const story = window.STORY || { title: "Demo", subject: "model", parts: [], camera: [], shots: [] };

const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1);
renderer.setSize(window.innerWidth || 1080, window.innerHeight || 1920, false);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.12;

const scene = new THREE.Scene();
const bgHex = story.background || "#0f1928";
scene.background = new THREE.Color(bgHex);
scene.fog = new THREE.FogExp2(bgHex, 0.045);

const camera = new THREE.PerspectiveCamera(49, (window.innerWidth || 1080) / (window.innerHeight || 1920), 0.05, 200);

// Rich 3-point + hemisphere studio lighting so PBR/glTF materials never render black
scene.add(new THREE.HemisphereLight(0xdbeafe, 0x1e293b, 1.05));
scene.add(new THREE.AmbientLight(0xffffff, 0.35));

const keyLight = new THREE.DirectionalLight(0xfff7ed, 2.1);
keyLight.position.set(4.5, 7.5, 5.5);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(1024, 1024);
scene.add(keyLight);

const fillLight = new THREE.DirectionalLight(0x93c5fd, 0.85);
fillLight.position.set(-5.0, 3.5, 2.5);
scene.add(fillLight);

const rimLight = new THREE.DirectionalLight(0xfde68a, 0.95);
rimLight.position.set(-1.5, 4.0, -5.5);
scene.add(rimLight);

// Clean subtle studio floor plane with grid rings
const floorGeo = new THREE.CircleGeometry(14, 64);
const floorMat = new THREE.MeshStandardMaterial({ color: 0x162235, roughness: 0.86, metalness: 0.08 });
const floor = new THREE.Mesh(floorGeo, floorMat);
floor.rotation.x = -Math.PI / 2;
floor.position.y = -0.002;
floor.receiveShadow = true;
scene.add(floor);

const grid = new THREE.GridHelper(12, 24, 0x334155, 0x1e293b);
grid.position.y = 0.001;
scene.add(grid);

const rigRoot = new THREE.Group();
rigRoot.position.y = typeof story.height === "number" ? story.height : 0.42;
scene.add(rigRoot);

const animatedParts = [];

function makeMaterial(part) {
  const gloss = typeof part.gloss === "number" ? part.gloss : 40;
  const roughness = Math.max(0.12, Math.min(0.92, 1.0 - gloss / 110));
  const metalness = gloss >= 65 ? 0.42 : 0.14;
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color(part.color || "#38bdf8"),
    roughness,
    metalness,
  });
}

function buildPartMesh(part) {
  const size = part.size || [1, 1, 1];
  let geo;
  switch (part.shape) {
    case "sphere":
      geo = new THREE.SphereGeometry(1, 32, 24);
      geo.scale(size[0], size[1], size[2]);
      break;
    case "ring":
    case "torus":
      geo = new THREE.TorusGeometry(1, 0.17, 24, 64);
      geo.scale(size[0], size[1], size[2]);
      break;
    case "cylinder":
      geo = new THREE.CylinderGeometry(size[0], size[0], size[1], 32);
      break;
    case "cone":
      geo = new THREE.ConeGeometry(size[0], size[1], 32);
      break;
    case "box":
    default:
      geo = new THREE.BoxGeometry(size[0], size[1], size[2]);
      break;
  }
  const mesh = new THREE.Mesh(geo, makeMaterial(part));
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  const at = part.at || [0, 0, 0];
  const rot = part.rotation || [0, 0, 0];
  mesh.position.set(at[0], at[1], at[2]);
  mesh.rotation.set(rot[0], rot[1], rot[2]);
  rigRoot.add(mesh);
  animatedParts.push({ mesh, part, basePos: [...at], baseRot: [...rot] });
}

if (Array.isArray(story.parts) && story.parts.length > 0) {
  for (const p of story.parts) buildPartMesh(p);
} else if (Array.isArray(story.blocks) && story.blocks.length > 0) {
  // Procedural block diorama fallback for subject: "blocks"
  story.blocks.forEach((blk, idx) => {
    const pos = blk.position || [idx * 1.5 - 1.5, 0.5, 0];
    buildPartMesh({
      shape: idx % 2 === 0 ? "box" : "cylinder",
      at: pos,
      size: [0.9 * (blk.scale || 1), 0.9 * (blk.scale || 1), 0.9 * (blk.scale || 1)],
      color: idx % 2 === 0 ? "#2cd464" : "#38bdf8",
      gloss: 50,
    });
  });
}

function smoothstep01(u) {
  const c = Math.max(0, Math.min(1, u));
  return c * c * (3 - 2 * c);
}

function evalCameraAt(t) {
  const keys = Array.isArray(story.camera) && story.camera.length >= 2
    ? story.camera
    : [[0, 3.6, 0, 0.5, 0, -0.5, 0.55, 0, 49], [4, 3.6, 0, 0.5, 0, 0.9, 0.55, 0, 49]];

  let a = keys[0];
  let b = keys[keys.length - 1];
  let u = 0;
  if (t <= keys[0][0]) {
    a = b = keys[0];
  } else if (t >= keys[keys.length - 1][0]) {
    a = b = keys[keys.length - 1];
  } else {
    for (let i = 0; i < keys.length - 1; i++) {
      if (t >= keys[i][0] && t <= keys[i + 1][0]) {
        a = keys[i];
        b = keys[i + 1];
        const span = Math.max(1e-6, b[0] - a[0]);
        u = smoothstep01((t - a[0]) / span);
        break;
      }
    }
  }
  const lerp = (i, defVal = 0) => {
    const va = a[i] ?? defVal;
    const vb = b[i] ?? defVal;
    return va + (vb - va) * u;
  };
  const widthSpan = lerp(1, 3.5);
  const tx = lerp(2, 0);
  const ty = lerp(3, 0.5);
  const tz = lerp(4, 0);
  const yaw = lerp(5, 0);
  const elev = lerp(6, 0.5);
  const roll = lerp(7, 0);
  const fov = lerp(8, 49);

  camera.fov = fov;
  camera.updateProjectionMatrix();

  const dist = Math.max(1.2, widthSpan / (2 * Math.tan(THREE.MathUtils.degToRad(fov * 0.5)) * camera.aspect));
  const cosE = Math.cos(elev);
  camera.position.set(
    tx + dist * cosE * Math.sin(yaw),
    ty + dist * Math.sin(elev),
    tz + dist * cosE * Math.cos(yaw)
  );
  camera.lookAt(tx, ty, tz);
  if (Math.abs(roll) > 1e-5) camera.rotateZ(roll);
}

function updateCaptionAt(t) {
  if (!captionEl || !Array.isArray(story.shots)) return;
  const active = story.shots.find((s) => t >= s.at && t <= s.end);
  if (!active || active.caption === false) {
    captionEl.textContent = "";
    return;
  }
  captionEl.textContent = active.voice || "";
}

window.setT = function setT(tSec) {
  const t = Number(tSec) || 0;
  for (const item of animatedParts) {
    const { mesh, part, basePos, baseRot } = item;
    let visible = true;
    if (typeof part.exit === "number" && t >= part.exit) visible = false;
    let s = 1.0;
    let ox = 0, oy = 0, oz = 0;
    if (Array.isArray(part.enter) && part.enter.length === 2) {
      const [t0, t1] = part.enter;
      if (t < t0) {
        visible = false;
      } else if (t < t1) {
        const u = smoothstep01((t - t0) / Math.max(1e-5, t1 - t0));
        s = 0.05 + 0.95 * u;
        const off = part.offset || [0, 0, 0];
        ox = off[0] * (1 - u);
        oy = off[1] * (1 - u);
        oz = off[2] * (1 - u);
      }
    }
    mesh.visible = visible;
    mesh.scale.setScalar(s);
    mesh.position.set(basePos[0] + ox, basePos[1] + oy, basePos[2] + oz);
    const spinY = typeof part.spin === "number" ? part.spin * t : 0;
    mesh.rotation.set(baseRot[0], baseRot[1] + spinY, baseRot[2]);
  }
  evalCameraAt(t);
  updateCaptionAt(t);
  renderer.render(scene, camera);
};

// Expose GLTFLoader availability for optional custom .glb model loading
window.STUDIO3D = { THREE, GLTFLoader, scene, camera, renderer };
window.setT(0);
window.READY = true;
