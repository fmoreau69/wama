/**
 * WAMA — visionneuse d'objets 3D (module ES, brique COMMUNE — ROADMAP §17ter, trou 2).
 *
 * Rend un objet 3D (GLB/glTF, FBX, OBJ, STL, PLY) : caméra cadrée sur la boîte englobante, orbite
 * à la souris, grille au sol, animations jouées si le fichier en porte. Le moteur est le three
 * VENDORISÉ (`common/_three_importmap.html`, règle pas-de-CDN) — le même que TalkingHead et
 * que le rendu 3D→2D à venir : vendoriser une fois sert les trois (jonction du 2026-08-19).
 *
 * Chargée à la DEMANDE par `media-preview.js` (`import('wama/3d-viewer')`) : la présence de
 * l'importmap sur la page EST la déclaration « cette page sait rendre du 3D » ; sans elle
 * l'import échoue et l'aperçu retombe sur le téléchargement, sans erreur.
 *
 *   const v = await Wama3DViewer.mount(hostEl, url, { format: 'glb' });
 *   v.dispose();   // à la fermeture de la modale — libère le contexte WebGL
 *
 * Dans une CARD (2026-12-27, demande de Fabien : « que la preview puisse montrer l'objet 3D
 * directement sur la card ») : `mountInline(hostEl, url, { format })`. Un navigateur n'accorde
 * qu'une poignée de contextes WebGL et une file porte des dizaines de cards : chacune montre donc
 * une IMAGE de l'objet, dessinée quand elle arrive à l'écran par UN moteur partagé (`still`) ; sous
 * la souris, l'objet devient vivant (il tourne, on l'oriente) — UN SEUL à la fois dans la page —,
 * et l'image garde ensuite l'angle laissé.
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { FBXLoader } from 'three/addons/loaders/FBXLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { PLYLoader } from 'three/addons/loaders/PLYLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

/** Un PLY de GAUSSIENNES (3DGS) range sa couleur dans le premier terme de ses harmoniques. */
const GAUSSIAN_COLOR = ['f_dc_0', 'f_dc_1', 'f_dc_2'];
const GAUSSIAN_BASE = 0.28209479177387814;

const LOADERS = {
  glb: () => new GLTFLoader(),
  gltf: () => new GLTFLoader(),
  fbx: () => new FBXLoader(),
  obj: () => new OBJLoader(),
  stl: () => new STLLoader(),
  ply: () => {
    const loader = new PLYLoader();
    loader.setCustomPropertyNameMapping({ gaussian: GAUSSIAN_COLOR });
    return loader;
  },
};

/** Formats que CETTE visionneuse sait rendre (usd, dae et 3ds restent au téléchargement). */
export const RENDERABLE = Object.keys(LOADERS);

function formatOf(url, hint) {
  const f = String(hint || '').toLowerCase().replace(/^\./, '');
  if (f) return f;
  const m = /\.([a-z0-9]+)(?:[?#]|$)/i.exec(url || '');
  return m ? m[1].toLowerCase() : '';
}

/** STL et PLY rendent une géométrie NUE : la voici en objet affichable, points ou surface. */
function dressed(geometry) {
  // Le lecteur remplit la propriété demandée même quand le fichier ne la porte pas : de non-nombres.
  const gaussian = geometry.getAttribute('gaussian');
  if (gaussian && Number.isFinite(gaussian.array[0])) {
    const colors = new Float32Array(gaussian.count * 3);
    for (let i = 0; i < colors.length; i += 1) {
      colors[i] = Math.min(1, Math.max(0, 0.5 + GAUSSIAN_BASE * gaussian.array[i]));
    }
    geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  }
  const vertexColors = !!geometry.getAttribute('color');
  if (geometry.userData.cloud) {
    const material = new THREE.PointsMaterial({ size: 3, sizeAttenuation: false, vertexColors });
    return new THREE.Points(geometry, material);
  }
  // Beaucoup de STL portent des normales nulles : elles se recalculent, sinon l'objet sort noir.
  if (geometry.userData.flat || !geometry.getAttribute('normal')) geometry.computeVertexNormals();
  return new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({
    color: vertexColors ? 0xffffff : 0xb8bcc4, vertexColors, roughness: 0.75, side: THREE.DoubleSide }));
}

/** Lit le fichier et compose la scène, cadrée quelle que soit l'échelle de l'objet. */
async function compose(url, format, aspect) {
  const make = LOADERS[format];
  if (!make) throw new Error('format 3D non rendu : ' + (format || '?'));
  const loaded = await new Promise((resolve, reject) => {
    make().load(url, resolve, undefined, reject);
  });
  let root = loaded.scene || loaded;            // GLTFLoader rend {scene, animations}, FBX un Group
  if (root.isBufferGeometry) {
    root.userData.cloud = format === 'ply' && !root.index;
    root.userData.flat = format === 'stl';
    root = dressed(root);
    // Un STL vient de la CAO ou de l'impression, où la hauteur est l'axe Z : debout, pas couché.
    if (format === 'stl') root.rotation.x = -Math.PI / 2;
  }

  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xffffff, 0x444466, 0.7));
  const sun = new THREE.DirectionalLight(0xffffff, 1.4);
  sun.position.set(3, 6, 4);
  scene.add(sun);
  scene.add(root);

  const box = new THREE.Box3().setFromObject(root);
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  const radius = Math.max(size.x, size.y, size.z, 1e-3);
  const grid = new THREE.GridHelper(radius * 2, 10, 0x666688, 0x333344);
  grid.position.set(center.x, box.min.y, center.z);
  scene.add(grid);

  const camera = new THREE.PerspectiveCamera(45, aspect, radius / 100, radius * 100);
  // Au plus près, l'objet ENTIER dans le cadre : un personnage debout le remplit autant qu'une table.
  const toward = new THREE.Vector3(0.9, 0.6, 1.6).normalize();
  camera.position.copy(center).add(toward);
  camera.lookAt(center);
  camera.updateMatrixWorld();
  const right = new THREE.Vector3(), up = new THREE.Vector3();
  camera.matrixWorld.extractBasis(right, up, new THREE.Vector3());
  const half = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  let distance = 0;
  for (let i = 0; i < 8; i += 1) {
    const corner = new THREE.Vector3(i & 1 ? size.x : -size.x, i & 2 ? size.y : -size.y,
      i & 4 ? size.z : -size.z).multiplyScalar(0.5);
    distance = Math.max(distance, corner.dot(toward)
      + Math.max(Math.abs(corner.dot(up)), Math.abs(corner.dot(right)) / aspect) / half);
  }
  camera.position.copy(center).addScaledVector(toward, Math.max(distance * 1.08, radius / 50));
  return { scene, camera, center, root, size, clips: loaded.animations || [] };
}

function newRenderer(width, height, options) {
  const renderer = new THREE.WebGLRenderer(Object.assign({ antialias: true, alpha: true }, options));
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(width, height);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  return renderer;
}

/** Ce que l'objet REFLÈTE : une matière que le fichier ne décrit pas vaut du métal (glTF 2.0), et un
 *  métal qui ne reflète rien est noir. */
function surroundings(renderer) {
  const maker = new THREE.PMREMGenerator(renderer);
  const texture = maker.fromScene(new RoomEnvironment(), 0.04).texture;
  maker.dispose();
  return texture;
}

function freeScene(scene) {
  scene.traverse((o) => {
    if (o.geometry) o.geometry.dispose();
    if (o.material) {
      [].concat(o.material).forEach((m) => {
        if (!m) return;
        Object.values(m).forEach((v) => { if (v && v.isTexture) v.dispose(); });
        if (m.dispose) m.dispose();
      });
    }
  });
}

export async function mount(host, url, opts) {
  opts = opts || {};
  const format = formatOf(url, opts.format);
  const width = host.clientWidth || 640;
  const height = host.clientHeight || 420;
  const { scene, camera, center, root, size, clips } = await compose(url, format, width / height);
  const renderer = newRenderer(width, height);
  scene.environment = surroundings(renderer);
  host.appendChild(renderer.domElement);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  if (opts.zoom === false) { controls.enableZoom = false; controls.enablePan = false; }
  if (opts.turn) {
    // L'objet tourne pour montrer qu'il est en volume, jusqu'à ce qu'on le prenne en main.
    controls.autoRotate = !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    controls.autoRotateSpeed = 3;
    controls.addEventListener('start', () => { controls.autoRotate = false; });
  }
  controls.target.copy(center);
  controls.update();

  let mixer = null;
  if (clips.length) {
    mixer = new THREE.AnimationMixer(root);
    mixer.clipAction(clips[0]).play();
  }

  const clock = new THREE.Clock();
  let alive = true;
  function frame() {
    if (!alive) return;
    requestAnimationFrame(frame);
    if (mixer) mixer.update(clock.getDelta());
    controls.update();
    renderer.render(scene, camera);
  }
  frame();

  const onResize = () => {
    const w = host.clientWidth || width, h = host.clientHeight || height;
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  };
  const ro = (typeof ResizeObserver !== 'undefined') ? new ResizeObserver(onResize) : null;
  if (ro) ro.observe(host);

  return {
    info: { format, meshes: countMeshes(root), animations: clips.map((c) => c.name),
            size: [size.x, size.y, size.z] },
    /** L'image de l'angle montré (le tampon WebGL ne se lit que dans le tour qui l'a dessiné). */
    picture() {
      renderer.render(scene, camera);
      return renderer.domElement.toDataURL('image/png');
    },
    dispose() {
      if (!alive) return;
      alive = false;
      if (ro) ro.disconnect();
      controls.dispose();
      freeScene(scene);
      scene.environment.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      if (renderer.domElement.parentNode) renderer.domElement.parentNode.removeChild(renderer.domElement);
    },
  };
}

function countMeshes(root) {
  let n = 0;
  root.traverse((o) => { if (o.isMesh) n += 1; });
  return n;
}

// ── L'image d'un objet, et sa vue vivante dans une card ─────────────────────────────────────

const pictures = new Map();      // adresse + taille → promesse de son image
const KEPT_PICTURES = 60;
let studio = null;               // le moteur partagé des images fixes
let studioRoom = null;           // et ce que les objets y reflètent
let queue = Promise.resolve();   // un objet à la fois : la file ne s'effondre pas sous dix GLB

/** L'IMAGE fixe d'un objet 3D (adresse `data:`), dessinée une fois par le moteur partagé. */
export function still(url, opts) {
  opts = opts || {};
  const width = Math.max(1, Math.round(opts.width || 480)), height = Math.max(1, Math.round(opts.height || 220));
  const key = [url, width, height].join('|');
  if (pictures.has(key)) return pictures.get(key);
  const drawn = queue.then(async () => {
    const { scene, camera } = await compose(url, formatOf(url, opts.format), width / height);
    try {
      if (!studio) {
        studio = newRenderer(width, height);
        studioRoom = surroundings(studio);
      }
      scene.environment = studioRoom;
      studio.setSize(width, height);
      studio.render(scene, camera);
      return studio.domElement.toDataURL('image/png');
    } finally { freeScene(scene); }
  });
  queue = drawn.catch(() => {});
  pictures.set(key, drawn);
  drawn.catch(() => pictures.delete(key));
  if (pictures.size > KEPT_PICTURES) pictures.delete(pictures.keys().next().value);
  return drawn;
}

let live = null;                 // { frame, viewer } : le seul objet vivant des cards de la page

function putToRest() {
  const current = live;
  live = null;
  if (!current) return;
  current.frame.classList.remove('is-live');
  if (!current.viewer) return;
  if (current.frame.isConnected) current.image.src = current.viewer.picture();
  current.viewer.dispose();
}

/** L'objet DANS une card ou un volet : son image, vivante sous la souris. Rend `{ dispose }`. */
export function mountInline(frame, url, opts) {
  opts = opts || {};
  const format = formatOf(url, opts.format);
  if (!LOADERS[format]) return Promise.reject(new Error('format 3D non rendu : ' + (format || '?')));
  const image = document.createElement('img');
  image.alt = opts.alt || '';
  image.draggable = false;
  let gone = false, resting = 0;

  // Un court arrêt sur l'objet, pas un simple passage : le rendre vivant relit le fichier.
  const wake = (event) => { clearTimeout(resting); resting = setTimeout(() => animate(event), 150); };
  const animate = async (event) => {
    // Le doigt fait défiler la page : au toucher, la visionneuse (double appui) prend le relais.
    if (gone || (event && event.pointerType === 'touch') || (live && live.frame === frame)) return;
    putToRest();
    const mine = { frame, image, viewer: null };
    live = mine;
    try {
      const viewer = await mount(frame, url, { format, zoom: false, turn: true });
      if (live !== mine || gone) { viewer.dispose(); return; }
      mine.viewer = viewer;
      frame.classList.add('is-live');
      watch(mine);
    } catch (e) {                                     // l'image fixe reste
      if (live === mine) live = null;
      console.warn('[wama-3d] objet non animé :', url, e);
    }
  };
  const rest = () => { clearTimeout(resting); if (live && live.frame === frame) putToRest(); };
  // Une card remplacée par le suivi quitte la page sans prévenir : son moteur se rend tout seul.
  const watch = (mine) => {
    if (live !== mine) return;
    if (!frame.isConnected) { putToRest(); return; }
    setTimeout(() => watch(mine), 1000);
  };
  frame.addEventListener('pointerenter', wake);
  frame.addEventListener('pointerleave', rest);
  // Orienter l'objet n'est ni sélectionner la card, ni la glisser.
  let from = null;
  frame.addEventListener('pointerdown', (e) => { from = [e.clientX, e.clientY]; });
  frame.addEventListener('dragstart', (e) => { e.preventDefault(); e.stopPropagation(); });
  frame.addEventListener('click', (e) => {
    if (from && Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 4) e.stopPropagation();
  }, true);

  return seen(frame).then(() => still(url, {
    format, width: frame.clientWidth, height: frame.clientHeight })).then((src) => {
    if (gone) return null;
    image.src = src;
    frame.appendChild(image);
    if (frame.matches(':hover')) wake();
    return { dispose() { gone = true; rest(); } };
  });
}

/** Résolue quand l'élément arrive à l'écran : dix GLB hors de vue ne se téléchargent pas. */
function seen(el) {
  if (typeof IntersectionObserver === 'undefined') return Promise.resolve();
  return new Promise((resolve) => {
    const io = new IntersectionObserver((entries) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      io.disconnect();
      resolve();
    }, { rootMargin: '200px' });
    io.observe(el);
  });
}
