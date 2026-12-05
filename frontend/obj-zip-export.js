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

  // Remove the viewer's assembly-centering transform.
  // All exported geometry will use the original WRL model-root coordinates.
  const inverseModelMatrix = model.matrixWorld.clone().invert();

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

    // Convert the complete mesh world transform into original WRL
    // model-root coordinates, excluding the viewer's centering offset.
    const assemblyMatrix = inverseModelMatrix.clone()
      .multiply(mesh.matrixWorld);

    // Clone shared geometry so cached scene geometry remains untouched.
    // Bake assembly placement directly into OBJ vertex coordinates.
    const geometry = mesh.geometry.clone();
    geometry.applyMatrix4(assemblyMatrix);
    geometry.computeBoundingBox();

    if (!geometry.boundingBox) {
      geometry.dispose();
      return;
    }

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
      assemblyTransform: assemblyMatrix.toArray(),
      vertexCount: geometry.getAttribute('position')?.count || 0,
      objText
    });

    geometry.dispose();
    exportMesh.material.dispose();
  });

  return objects;
}
