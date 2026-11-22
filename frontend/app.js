import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
const viewport = document.getElementById('viewport');

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x151a21);

const camera = new THREE.PerspectiveCamera(
  45,
  viewport.clientWidth / viewport.clientHeight,
  0.001,
  10000
);
camera.position.set(2, 2, 3);

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setSize(viewport.clientWidth, viewport.clientHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
viewport.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.06;

scene.add(new THREE.HemisphereLight(0xffffff, 0x45505c, 2));

const keyLight = new THREE.DirectionalLight(0xffffff, 2);
keyLight.position.set(4, 6, 5);
scene.add(keyLight);

const grid = new THREE.GridHelper(2, 20, 0x536273, 0x303b48);
scene.add(grid);

const axes = new THREE.AxesHelper(0.5);
scene.add(axes);
let loadedModel = null;

function resize() {
  const width = viewport.clientWidth;
  const height = viewport.clientHeight;

  if (!width || !height) return;

  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setSize(width, height);
}

new ResizeObserver(resize).observe(viewport);

function animate() {
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
}

animate();

document.getElementById('resetView').addEventListener('click', () => {
  camera.position.set(2, 2, 3);
  controls.target.set(0, 0, 0);
  controls.update();
});

document.getElementById('openFile').addEventListener('click', async () => {
  const file = await window.wrlExplorer.selectWrlFile();
  if (!file) return;

  const status = document.getElementById('viewportStatus');
  document.getElementById('fileStatus').textContent = file.name;
  document.getElementById('sourceInfo').textContent =
    `${file.name}\\n${(file.size / 1048576).toFixed(2)} MB`;

  status.textContent = 'Preprocessing WRL and extracting Oil Sump Pan...';

  try {
    const objText = await window.wrlExplorer.extractOilPan(file.path);
    const loader = new OBJLoader();
    const model = loader.parse(objText);

    model.traverse((item) => {
      if (item.isMesh) {
        item.geometry.computeVertexNormals();
        item.material = new THREE.MeshStandardMaterial({
          color: 0x9eabb8,
          metalness: 0.35,
          roughness: 0.55
        });
      }
    });

    if (loadedModel) scene.remove(loadedModel);
    loadedModel = model;
    scene.add(model);

    const bounds = new THREE.Box3().setFromObject(model);
    const size = bounds.getSize(new THREE.Vector3());
    const centre = bounds.getCenter(new THREE.Vector3());
    model.position.sub(centre);

    const largest = Math.max(size.x, size.y, size.z);
    camera.position.set(largest * 1.8, largest * 1.5, largest * 2);
    camera.near = largest / 1000;
    camera.far = largest * 100;
    camera.updateProjectionMatrix();
    controls.target.set(0, 0, 0);
    controls.update();

    status.textContent = 'Oil Sump Pan extracted and loaded successfully';
    document.getElementById('sourceInfo').textContent =
      `${file.name}\\nOil Sump Pan\\nDimensions: ${size.x.toFixed(3)} × ${size.y.toFixed(3)} × ${size.z.toFixed(3)} m`;
  } catch (error) {
    status.textContent = 'Extraction failed: ' + error.message;
    console.error(error);
  }
});

console.log('WRL Component Explorer viewport initialised');

document.getElementById('loadTestObj').addEventListener('click', async () => {
  const status = document.getElementById('viewportStatus');
  status.textContent = 'Loading Oil Sump Pan...';

  try {
    const objText = await window.wrlExplorer.loadTestObj();
    const loader = new OBJLoader();
    const model = loader.parse(objText);

    model.traverse((item) => {
      if (item.isMesh) {
        item.geometry.computeVertexNormals();
        item.material = new THREE.MeshStandardMaterial({
          color: 0x9eabb8,
          metalness: 0.35,
          roughness: 0.55
        });
      }
    });

    if (loadedModel) scene.remove(loadedModel);
    loadedModel = model;
    scene.add(model);

    const bounds = new THREE.Box3().setFromObject(model);
    const size = bounds.getSize(new THREE.Vector3());
    const centre = bounds.getCenter(new THREE.Vector3());
    model.position.sub(centre);

    const largest = Math.max(size.x, size.y, size.z);
    camera.position.set(largest * 1.8, largest * 1.5, largest * 2);
    camera.near = largest / 1000;
    camera.far = largest * 100;
    camera.updateProjectionMatrix();

    controls.target.set(0, 0, 0);
    controls.update();

    status.textContent = 'Oil Sump Pan loaded successfully';
    document.getElementById('sourceInfo').textContent =
      `Oil Sump Pan\nDimensions: ${size.x.toFixed(3)} × ${size.y.toFixed(3)} × ${size.z.toFixed(3)} m`;
  } catch (error) {
    status.textContent = 'OBJ loading failed: ' + error.message;
    console.error(error);
  }
});
