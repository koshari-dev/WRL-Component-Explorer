import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import { buildComponentScene } from './scene-engine.js';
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



// COMPONENT HIERARCHY TREE AND SELECTION
let selectedTreeRow = null;
let componentTreeEntries = new Map();
let highlightedMaterials = [];

function showComponentProperties(group) {
  const panel = document.getElementById('properties');
  const data = group.userData || {};

  panel.replaceChildren();

  const heading = document.createElement('div');
  heading.className = 'property-name';
  heading.textContent = group.name || data.def || 'Component';
  panel.appendChild(heading);

  const fields = [
    ['DEF', data.def],
    ['Component name', data.componentName],
    ['Geometry type', data.geometryType],
    ['Geometry reference', data.geometryReference],
    ['Geometry DEF', data.geometryDef],
    ['Which choice', data.whichChoice],
    ['Transparency', data.transparency],
    ['Has children', data.hasChildren]
  ];

  for (const [label, value] of fields) {
    if (value === undefined || value === null || value === '') continue;

    const row = document.createElement('div');
    row.className = 'property-row';

    const key = document.createElement('span');
    key.className = 'property-key';
    key.textContent = label;

    const val = document.createElement('span');
    val.className = 'property-value';
    val.textContent = String(value);

    row.append(key, val);
    panel.appendChild(row);
  }
}

function clearComponentHighlight() {
  for (const state of highlightedMaterials) {
    state.material.emissive.copy(state.emissive);
    state.material.emissiveIntensity = state.emissiveIntensity;
  }

  highlightedMaterials = [];
}

function highlightComponent(group) {
  clearComponentHighlight();

  const def = group.userData?.def;
  if (!def) return;

  group.traverse((item) => {
    if (!item.isMesh || item.userData?.componentDef !== def) return;

    const materials = Array.isArray(item.material)
      ? item.material
      : [item.material];

    for (const material of materials) {
      if (!material?.emissive) continue;

      highlightedMaterials.push({
        material,
        emissive: material.emissive.clone(),
        emissiveIntensity: material.emissiveIntensity
      });

      material.emissive.setHex(0x167bd1);
      material.emissiveIntensity = 1.2;
    }
  });
}

function selectComponent(group) {
  if (!group?.userData?.def) return;

  const entry = componentTreeEntries.get(group.userData.def);

  if (selectedTreeRow) {
    selectedTreeRow.classList.remove('selected');
  }

  if (entry) {
    let parent = entry.parent;

    while (parent) {
      parent.childContainer.style.display = 'block';
      parent.toggle.textContent = '▼';
      parent = parent.parent;
    }

    entry.label.classList.add('selected');
    selectedTreeRow = entry.label;
    entry.label.scrollIntoView({ block: 'nearest' });
  }

  showComponentProperties(group);
  highlightComponent(group);
}

function renderComponentTree(model) {
  const container = document.getElementById('componentTree');

  container.replaceChildren();
  componentTreeEntries.clear();
  selectedTreeRow = null;
  clearComponentHighlight();

  const componentGroups = model.children.filter(
    child => child.userData?.def
  );

  function createNode(group, depth, parentEntry = null) {
    const children = group.children.filter(
      child => child.userData?.def
    );

    const node = document.createElement('div');
    node.className = 'tree-node';

    const row = document.createElement('div');
    row.className = 'tree-row';

    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'tree-toggle';
    toggle.textContent = children.length
      ? (depth === 0 ? '▼' : '▶')
      : ' ';
    toggle.disabled = children.length === 0;

    const label = document.createElement('button');
    label.type = 'button';
    label.className = 'tree-label';
    label.textContent = group.name || group.userData.def;
    label.title = group.userData.def;

    row.append(toggle, label);
    node.appendChild(row);

    const childContainer = document.createElement('div');
    childContainer.className = 'tree-children';
    childContainer.style.display = depth === 0 ? 'block' : 'none';

    const entry = {
      group,
      label,
      node,
      toggle,
      childContainer,
      parent: parentEntry
    };

    componentTreeEntries.set(group.userData.def, entry);

    for (const child of children) {
      childContainer.appendChild(
        createNode(child, depth + 1, entry)
      );
    }

    if (children.length) {
      node.appendChild(childContainer);

      toggle.addEventListener('click', () => {
        const expanded = childContainer.style.display !== 'none';
        childContainer.style.display = expanded ? 'none' : 'block';
        toggle.textContent = expanded ? '▶' : '▼';
      });
    }

    label.addEventListener('click', () => selectComponent(group));

    return node;
  }

  for (const group of componentGroups) {
    container.appendChild(createNode(group, 0));
  }

  const count = document.createElement('div');
  count.className = 'tree-count';
  count.textContent = `${model.userData.componentCount} components`;
  container.appendChild(count);
}

// VIEWPORT COMPONENT PICKING
const componentRaycaster = new THREE.Raycaster();
const componentPointer = new THREE.Vector2();
let componentPointerDown = null;

renderer.domElement.addEventListener('pointerdown', (event) => {
  if (event.button !== 0) return;

  componentPointerDown = {
    x: event.clientX,
    y: event.clientY
  };
});

renderer.domElement.addEventListener('pointercancel', () => {
  componentPointerDown = null;
});

renderer.domElement.addEventListener('pointerup', (event) => {
  if (!componentPointerDown) return;

  const start = componentPointerDown;
  componentPointerDown = null;

  if (Math.hypot(
    event.clientX - start.x,
    event.clientY - start.y
  ) > 5) return;

  if (!loadedModel?.userData?.componentCount) return;

  const rect = renderer.domElement.getBoundingClientRect();
  if (!rect.width || !rect.height) return;

  componentPointer.set(
    ((event.clientX - rect.left) / rect.width) * 2 - 1,
    -((event.clientY - rect.top) / rect.height) * 2 + 1
  );

  componentRaycaster.setFromCamera(componentPointer, camera);

  const intersections = componentRaycaster.intersectObject(
    loadedModel,
    true
  );

  const hit = intersections.find(
    item => item.object.isMesh &&
      item.object.userData?.componentDef
  );

  if (!hit) return;

  let group = hit.object;

  while (group && !group.userData?.def) {
    group = group.parent;
  }

  if (group) selectComponent(group);
});

// COMPONENT SCENE BUILDER
document.getElementById('loadSharedGeometry').addEventListener('click', async () => {
  const status = document.getElementById('viewportStatus');
  const button = document.getElementById('loadSharedGeometry');
  const sourceInfo = document.getElementById('sourceInfo');

  button.disabled = true;
  status.textContent = 'Preparing component scene...';

  try {
    const result = await buildComponentScene({
      api: window.wrlExplorer,
      respectSwitchSelection: false,
      onProgress: (message) => {
        status.textContent = message;
      }
    });

    const model = result.root;

    if (loadedModel) {
      scene.remove(loadedModel);
    }

    loadedModel = model;
    scene.add(model);
    renderComponentTree(model);

    // Centre the complete component assembly for viewing.
    const bounds = new THREE.Box3().setFromObject(model);

    if (bounds.isEmpty()) {
      throw new Error('The component scene contains no visible geometry');
    }

    const size = bounds.getSize(new THREE.Vector3());
    const centre = bounds.getCenter(new THREE.Vector3());
    const largest = Math.max(size.x, size.y, size.z);

    model.position.sub(centre);

    camera.position.set(
      largest * 1.8,
      largest * 1.5,
      largest * 2
    );

    camera.near = Math.max(largest / 10000, 0.0001);
    camera.far = Math.max(largest * 100, 100);
    camera.updateProjectionMatrix();

    controls.target.set(0, 0, 0);
    controls.update();

    const stats = result.stats;

    sourceInfo.textContent =
      `Component Scene\n` +
      `Components: ${stats.componentCount}\n` +
      `Geometry instances: ${stats.geometryInstanceCount}\n` +
      `Unique OBJ resources: ${stats.uniqueGeometryCount}\n` +
      `Roots: ${stats.rootCount}\n` +
      `Initial hidden by Switch: 0`;

    status.textContent =
      `Scene built: ${stats.componentCount} components, ` +
      `${stats.geometryInstanceCount} geometry instances, ` +
      `${stats.uniqueGeometryCount} unique resources`;

    console.log('========== COMPONENT SCENE BUILD ==========');
    console.log('Scene statistics:', stats);
    console.log('Geometry cache entries:', result.geometryCache.size);
  } catch (error) {
    status.textContent = 'Scene build failed: ' + error.message;
    console.error('Component scene build failed:', error);
  } finally {
    button.disabled = false;
  }
});
