import * as THREE from 'three';
import { OBJExporter } from 'three/addons/exporters/OBJExporter.js';

function safeFilename(value) {
  return String(value || 'unnamed')
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, '_')
    .replace(/\s+/g, '_')
    .replace(/_+/g, '_')
    .replace(/^[_\.]+|[_\.]+$/g, '')
    .slice(0, 100) || 'unnamed';
}

function isEffectivelyVisible(group, model) {
  let current = group;

  while (current && current !== model.parent) {
    if (!current.visible) return false;
    if (current === model) break;
    current = current.parent;
  }

  return true;
}

export function collectVisibleComponentObjects(model) {
  if (!model) throw new Error('No component scene is loaded');

  model.updateMatrixWorld(true);

  const exporter = new OBJExporter();
  const objects = [];
  const usedNames = new Set();

  model.traverse((group) => {
    if (!group.isGroup || !group.userData?.def) return;
    if (!isEffectivelyVisible(group, model)) return;

    // Only export geometry belonging to this component, not its children.
    const mesh = group.children.find(child =>
      child.isMesh &&
      child.userData?.componentDef === group.userData.def
    );

    if (!mesh) return;

    mesh.updateMatrix();

    // Clone the shared geometry so the cached scene geometry is untouched.
    const geometry = mesh.geometry.clone();
    geometry.applyMatrix4(mesh.matrix);
    geometry.computeBoundingBox();

    if (!geometry.boundingBox) {
      geometry.dispose();
      return;
    }

    const centre = new THREE.Vector3();
    geometry.boundingBox.getCenter(centre);
    geometry.translate(-centre.x, -centre.y, -centre.z);

    const componentName =
      group.userData.componentName || group.name || group.userData.def;

    const baseName =
      `${safeFilename(componentName)}__${safeFilename(group.userData.def)}`;

    let filename = `${baseName}.obj`;
    let suffix = 2;

    while (usedNames.has(filename.toLowerCase())) {
      filename = `${baseName}_${suffix++}.obj`;
    }

    usedNames.add(filename.toLowerCase());

    const exportMesh = new THREE.Mesh(
      geometry,
      new THREE.MeshBasicMaterial()
    );
    exportMesh.name = safeFilename(componentName);

    const objText = exporter.parse(exportMesh);

    objects.push({
      filename,
      componentDef: group.userData.def,
      componentName,
      geometryId: mesh.userData.geometryId || null,
      centre: [centre.x, centre.y, centre.z],
      vertexCount: geometry.getAttribute('position')?.count || 0,
      objText
    });

    geometry.dispose();
    exportMesh.material.dispose();
  });

  return objects;
}
