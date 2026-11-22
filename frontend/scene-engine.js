import * as THREE from 'three';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';

function parseJSON(value, label) {
  if (typeof value === 'string') return JSON.parse(value);
  if (value && typeof value === 'object') return value;
  throw new Error(`Invalid ${label} data`);
}

function axisAngleMatrix(value) {
  const rotation = value ?? [0, 0, 1, 0];
  const axis = new THREE.Vector3(
    rotation[0], rotation[1], rotation[2]
  );
  const angle = rotation[3] ?? 0;

  if (Math.abs(angle) < 1e-12 || axis.lengthSq() < 1e-20) {
    return new THREE.Matrix4();
  }

  axis.normalize();

  const quaternion = new THREE.Quaternion()
    .setFromAxisAngle(axis, angle);

  return new THREE.Matrix4()
    .makeRotationFromQuaternion(quaternion);
}

function vector3(value, fallback) {
  return new THREE.Vector3(
    value?.[0] ?? fallback[0],
    value?.[1] ?? fallback[1],
    value?.[2] ?? fallback[2]
  );
}

function makeComponentMatrix(node) {
  const translation = vector3(node.translation, [0, 0, 0]);
  const center = vector3(node.center, [0, 0, 0]);
  const scale = vector3(node.scale, [1, 1, 1]);

  const T = new THREE.Matrix4().makeTranslation(
    translation.x, translation.y, translation.z
  );

  const C = new THREE.Matrix4().makeTranslation(
    center.x, center.y, center.z
  );

  const R = axisAngleMatrix(node.rotation);
  const SO = axisAngleMatrix(node.scale_orientation);
  const SOInverse = SO.clone().invert();

  const S = new THREE.Matrix4().makeScale(
    scale.x, scale.y, scale.z
  );

  const CInverse = C.clone().invert();

  return new THREE.Matrix4()
    .multiply(T)
    .multiply(C)
    .multiply(R)
    .multiply(SO)
    .multiply(S)
    .multiply(SOInverse)
    .multiply(CInverse);
}

function loadGeometry(objText, geometryId) {
  const loader = new OBJLoader();
  const object = loader.parse(objText);
  const meshes = [];

  object.traverse((item) => {
    if (item.isMesh) meshes.push(item);
  });

  if (meshes.length !== 1) {
    throw new Error(
      `${geometryId}: expected one mesh, found ${meshes.length}`
    );
  }

  const geometry = meshes[0].geometry;
  geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();

  return geometry;
}

export async function buildComponentScene({
  api,
  onProgress = () => {},
  respectSwitchSelection = true
}) {
  if (!api) throw new Error('Electron API is required');

  onProgress('Loading hierarchy and geometry manifest...');

  const [hierarchyResult, manifestResult] = await Promise.all([
    api.loadComponentHierarchy(),
    api.loadGeometryManifest()
  ]);

  const hierarchy = parseJSON(hierarchyResult, 'hierarchy');
  const manifest = parseJSON(manifestResult, 'manifest');

  if (!Array.isArray(hierarchy.roots)) {
    throw new Error('Hierarchy roots are missing');
  }

  if (!manifest.components || !manifest.resources) {
    throw new Error('Geometry manifest is incomplete');
  }

  const sceneRoot = new THREE.Group();
  sceneRoot.name = 'ObjectVM Component Scene';

  const geometryCache = new Map();
  const resources = Object.entries(manifest.resources);

  // Load each unique OBJ resource once.
  for (let i = 0; i < resources.length; i++) {
    const [geometryId] = resources[i];

    onProgress(`Loading geometry ${i + 1}/${resources.length}`);

    const objText = await api.loadGeometryResource(geometryId);

    if (typeof objText !== 'string') {
      throw new Error(`Invalid OBJ response: ${geometryId}`);
    }

    geometryCache.set(
      geometryId,
      loadGeometry(objText, geometryId)
    );
  }

  let componentCount = 0;
  let geometryInstanceCount = 0;
  let hiddenComponentCount = 0;

  function buildNode(node) {
    const group = new THREE.Group();

    group.name = node.name || node.def;
    group.matrixAutoUpdate = false;
    group.matrix.copy(makeComponentMatrix(node));

    const selected = node.which_choice !== -1;
    group.visible = respectSwitchSelection ? selected : true;

    group.userData = {
      def: node.def,
      componentName: node.name,
      geometryType: node.geometry_type,
      geometryReference: node.geometry_reference,
      geometryDef: node.geometry_def,
      whichChoice: node.which_choice,
      transparency: node.transparency ?? 0,
      hasChildren: Boolean(node.children?.length)
    };

    componentCount++;

    if (!selected) hiddenComponentCount++;

    if (node.geometry_type) {
      const component = manifest.components[node.def];

      if (!component?.geometry_id) {
        throw new Error(`Missing geometry mapping: ${node.def}`);
      }

      const geometryId = component.geometry_id;
      const geometry = geometryCache.get(geometryId);

      if (!geometry) {
        throw new Error(`Geometry not loaded: ${geometryId}`);
      }

      const transparency = Math.max(
        0, Math.min(1, node.transparency ?? 0)
      );

      const opacity = 1 - transparency;

      const material = new THREE.MeshStandardMaterial({
        color: 0x9eabb8,
        metalness: 0.35,
        roughness: 0.55,
        transparent: opacity < 1,
        opacity,
        depthWrite: opacity >= 1
      });

      const mesh = new THREE.Mesh(geometry, material);
      mesh.name = `${node.name || node.def} [Geometry]`;
      mesh.castShadow = true;
      mesh.receiveShadow = true;

      mesh.userData = {
        componentDef: node.def,
        geometryId
      };

      group.add(mesh);
      geometryInstanceCount++;
    }

    for (const child of node.children || []) {
      group.add(buildNode(child));
    }

    return group;
  }

  onProgress('Building component hierarchy...');

  for (const root of hierarchy.roots) {
    sceneRoot.add(buildNode(root));
  }

  sceneRoot.updateMatrixWorld(true);

  const stats = {
    componentCount,
    geometryInstanceCount,
    uniqueGeometryCount: geometryCache.size,
    hiddenComponentCount,
    rootCount: hierarchy.roots.length,
    respectSwitchSelection
  };

  sceneRoot.userData = stats;

  return {
    root: sceneRoot,
    geometryCache,
    stats
  };
}
