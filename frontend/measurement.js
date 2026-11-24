
import * as THREE from 'three';

export class MeasurementTool {
  constructor({ scene, camera, renderer, getModel, getSelectedGroup }) {
    this.THREE = THREE;
    this.scene = scene;
    this.camera = camera;
    this.renderer = renderer;
    this.getModel = getModel;
    this.getSelectedGroup = getSelectedGroup;

    this.mode = null;
    this.pendingPoints = [];
    this.records = [];
    this.visuals = new THREE.Group();
    this.visuals.name = 'Measurement Annotations';
    this.scene.add(this.visuals);

    this.raycaster = new THREE.Raycaster();
    this.pointer = new THREE.Vector2();

    this.list = document.getElementById('measurementList');
    this.status = document.getElementById('measurementStatus');
    this.unitSelect = document.getElementById('measurementUnit');

    document.getElementById('measureDistance').addEventListener(
      'click', () => this.setMode('distance')
    );
    document.getElementById('measureDimensions').addEventListener(
      'click', () => this.measureDimensions()
    );
    document.getElementById('clearMeasurements').addEventListener(
      'click', () => this.clear()
    );

    this.unitSelect.addEventListener('change', () => this.renderList());
    window.addEventListener('keydown', event => {
      if (event.key === 'Escape' && this.mode) this.cancelMode();
    });

    this.renderList();
  }

  get active() {
    return this.mode !== null;
  }

  setMode(mode) {
    this.mode = mode;
    this.pendingPoints = [];
    this.updateButtons();

    const instructions = {
      distance: 'Distance: select the first surface point'
    };

    this.status.textContent = instructions[mode];
  }

  cancelMode() {
    this.mode = null;
    this.pendingPoints = [];
    this.updateButtons();
    this.status.textContent = 'Measurement cancelled';
  }

  updateButtons() {
    for (const [id, mode] of [
      ['measureDistance', 'distance']
    ]) {
      const button = document.getElementById(id);
      button.classList.toggle('active', this.mode === mode);
    }
  }

  handlePointerUp(event) {
    if (!this.mode) return false;

    if (event.button !== 0) return true;

    const rect = this.renderer.domElement.getBoundingClientRect();

    if (!rect.width || !rect.height) return true;

    this.pointer.set(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1
    );

    this.raycaster.setFromCamera(this.pointer, this.camera);

    const model = this.getModel();
    if (!model) return true;

    const hits = this.raycaster.intersectObject(model, true);
    const hit = hits.find(item =>
      item.object.isMesh && item.object.userData?.componentDef
    );

    if (!hit) {
      this.status.textContent = 'No surface hit – try another point';
      return true;
    }

    this.pendingPoints.push(hit.point.clone());

    if (this.mode === 'distance') {
      if (this.pendingPoints.length === 1) {
        this.status.textContent = 'Select the second surface point';
      } else {
        this.addDistance(this.pendingPoints[0], this.pendingPoints[1]);
        this.finishMode();
      }
    }

    return true;
  }

  finishMode() {
    this.mode = null;
    this.pendingPoints = [];
    this.updateButtons();
  }

  getUnit() {
    const unit = this.unitSelect.value;
    const factors = {
      model: 1,
      mm: 1,
      cm: 1,
      m: 1,
      in: 1
    };
    return { name: unit, factor: factors[unit] ?? 1 };
  }

  formatLength(value) {
    const unit = this.getUnit();
    const labels = {
      model: 'units',
      mm: 'mm',
      cm: 'cm',
      m: 'm',
      in: 'in'
    };
    return `${(value * unit.factor).toFixed(3)} ${labels[unit.name]}`;
  }

  addLine(points, color = 0xffbd45) {
    const geometry = new THREE.BufferGeometry().setFromPoints(points);
    const material = new THREE.LineBasicMaterial({
      color,
      depthTest: false,
      depthWrite: false
    });
    const line = new THREE.Line(geometry, material);
    line.renderOrder = 1000;
    this.visuals.add(line);
    return line;
  }

  addMarker(point, color = 0xffbd45) {
    const geometry = new THREE.SphereGeometry(0.012, 12, 8);
    const material = new THREE.MeshBasicMaterial({
      color,
      depthTest: false,
      depthWrite: false
    });
    const marker = new THREE.Mesh(geometry, material);
    marker.position.copy(point);
    marker.renderOrder = 1001;
    this.visuals.add(marker);
  }

  addLabel(text, position) {
    const canvas = document.createElement('canvas');
    canvas.width = 512;
    canvas.height = 96;

    const context = canvas.getContext('2d');
    context.fillStyle = 'rgba(20,27,36,0.92)';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.font = 'bold 34px sans-serif';
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    context.fillStyle = '#ffd477';
    context.fillText(text, 256, 48);

    const texture = new THREE.CanvasTexture(canvas);
    const material = new THREE.SpriteMaterial({
      map: texture,
      transparent: true,
      depthTest: false,
      depthWrite: false
    });

    const sprite = new THREE.Sprite(material);
    sprite.position.copy(position);
    sprite.scale.set(0.8, 0.15, 1);
    sprite.renderOrder = 1002;
    this.visuals.add(sprite);
    return sprite;
  }

  addDistance(a, b) {
    const distance = a.distanceTo(b);
    const middle = a.clone().add(b).multiplyScalar(0.5);

    const line = this.addLine([a, b]);
    this.addMarker(a);
    this.addMarker(b);

    const label = this.addLabel(this.formatLength(distance), middle);

    this.records.push({
      type: 'Distance',
      values: { distance },
      label
    });

    this.renderList(true);
    this.status.textContent = 'Distance measurement added';
  }

  measureDimensions() {
    const group = this.getSelectedGroup();

    if (!group) {
      this.status.textContent = 'Select a component first';
      return;
    }

    group.updateWorldMatrix(true, true);

    const bounds = new THREE.Box3();
    const inverse = new THREE.Matrix4().copy(group.matrixWorld).invert();
    const point = new THREE.Vector3();

    group.traverse(object => {
      if (!object.isMesh || !object.geometry) return;

      const geometry = object.geometry;
      if (!geometry.boundingBox) geometry.computeBoundingBox();

      if (!geometry.boundingBox) return;

      const box = geometry.boundingBox;
      const corners = [
        [box.min.x, box.min.y, box.min.z],
        [box.min.x, box.min.y, box.max.z],
        [box.min.x, box.max.y, box.min.z],
        [box.min.x, box.max.y, box.max.z],
        [box.max.x, box.min.y, box.min.z],
        [box.max.x, box.min.y, box.max.z],
        [box.max.x, box.max.y, box.min.z],
        [box.max.x, box.max.y, box.max.z]
      ];

      for (const corner of corners) {
        point.set(...corner);
        point.applyMatrix4(object.matrixWorld);
        point.applyMatrix4(inverse);
        bounds.expandByPoint(point);
      }
    });

    if (bounds.isEmpty()) {
      this.status.textContent = 'Selected component has no geometry';
      return;
    }

    const size = bounds.getSize(new THREE.Vector3());
    const centre = bounds.getCenter(new THREE.Vector3());

    const localCorners = [
      [bounds.min.x, bounds.min.y, bounds.min.z],
      [bounds.max.x, bounds.min.y, bounds.min.z],
      [bounds.max.x, bounds.max.y, bounds.min.z],
      [bounds.min.x, bounds.max.y, bounds.min.z],
      [bounds.min.x, bounds.min.y, bounds.max.z],
      [bounds.max.x, bounds.min.y, bounds.max.z],
      [bounds.max.x, bounds.max.y, bounds.max.z],
      [bounds.min.x, bounds.max.y, bounds.max.z]
    ].map(values => new THREE.Vector3(...values).applyMatrix4(group.matrixWorld));

    const edges = [
      [0,1],[1,2],[2,3],[3,0],
      [4,5],[5,6],[6,7],[7,4],
      [0,4],[1,5],[2,6],[3,7]
    ];

    for (const [start, end] of edges) {
      this.addLine([localCorners[start], localCorners[end]], 0x63c7ff);
    }

    const labelPosition = centre.clone().applyMatrix4(group.matrixWorld);
    const label = this.addLabel(
      `X ${this.formatLength(size.x)}  Y ${this.formatLength(size.y)}  Z ${this.formatLength(size.z)}`,
      labelPosition
    );

    this.records.push({
      type: 'Dimensions',
      name: group.name || group.userData.def,
      values: { x: size.x, y: size.y, z: size.z },
      label
    });

    this.renderList(true);
    this.status.textContent = 'Component dimensions added';
  }

  renderList(scrollToLatest = false) {
    this.list.replaceChildren();

    if (!this.records.length) {
      const empty = document.createElement('div');
      empty.className = 'empty-message';
      empty.textContent = 'No measurements yet';
      this.list.appendChild(empty);
      return;
    }

    this.records.forEach((record, index) => {
      const row = document.createElement('div');
      row.className = 'measurement-result';

      const title = document.createElement('strong');
      title.textContent = `${index + 1}. ${record.type}`;

      const value = document.createElement('span');

      if (record.type === 'Distance') {
        value.textContent = this.formatLength(record.values.distance);
      } else {
        value.textContent =
          `${record.name}: X ${this.formatLength(record.values.x)}, ` +
          `Y ${this.formatLength(record.values.y)}, ` +
          `Z ${this.formatLength(record.values.z)}`;
      }

      row.append(title, value);
      this.list.appendChild(row);
    });

    if (scrollToLatest) {
      const panel = this.list.closest('.right-panel');
      if (panel) {
        panel.scrollTop = panel.scrollHeight;
      }
    }
  }

  clear() {
    this.mode = null;
    this.pendingPoints = [];
    this.updateButtons();

    while (this.visuals.children.length) {
      const object = this.visuals.children[0];
      this.visuals.remove(object);

      object.traverse(child => {
        child.geometry?.dispose();

        if (Array.isArray(child.material)) {
          child.material.forEach(material => {
            material.map?.dispose();
            material.dispose();
          });
        } else if (child.material) {
          child.material.map?.dispose();
          child.material.dispose();
        }
      });
    }

    this.records = [];
    this.renderList();
    this.status.textContent = 'Measurements cleared';
  }
}
