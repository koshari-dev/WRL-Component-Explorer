import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { buildComponentScene } from './scene-engine.js';
import { MeasurementTool } from './measurement.js';
import { collectVisibleComponentObjects } from './obj-zip-export.js';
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
let loadedGeometryCache = null;
let originalWrlOrigin = null;
const axisOriginSelect = document.getElementById('axisOrigin');

function updateAxesOrigin() {
  const selectedOption = axisOriginSelect.value;
  const selectedOptionElement = axisOriginSelect.querySelector('option[value="selected"]');
  const originalOptionElement = axisOriginSelect.querySelector('option[value="original"]');
  const newTarget = new THREE.Vector3();

  selectedOptionElement.disabled = !selectedComponentGroup;
  originalOptionElement.disabled = !loadedModel || !originalWrlOrigin;

  if (selectedOption === 'selected' && selectedComponentGroup) {
    const bounds = new THREE.Box3().setFromObject(selectedComponentGroup);
    if (!bounds.isEmpty()) bounds.getCenter(newTarget);
  } else if (selectedOption === 'original' && originalWrlOrigin) {
    newTarget.copy(originalWrlOrigin);
  } else if (selectedOption === 'selected') {
    axisOriginSelect.value = 'assembly';
  }

  const targetShift = newTarget.clone().sub(controls.target);
  camera.position.add(targetShift);
  controls.target.copy(newTarget);
  axes.position.copy(newTarget);
  controls.update();
}

axisOriginSelect.addEventListener('change', updateAxesOrigin);

function resize() {
  const width = viewport.clientWidth;
  const height = viewport.clientHeight;

  if (!width || !height) return;

  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setSize(width, height);
}

new ResizeObserver(resize).observe(viewport);

// RESIZABLE COMPONENT HIERARCHY PANEL
const workspace = document.querySelector('.workspace');
const leftSplitter = document.getElementById('leftSplitter');
const leftPanel = document.querySelector('.left-panel');

let leftPanelWidth = 255;
let splitterDragging = false;

function setLeftPanelWidth(requestedWidth) {
  const splitterWidth = 6;
  const rightPanelWidth = 270;
  const minimumTreeWidth = 180;
  const minimumViewportWidth = 300;

  const availableWidth =
    workspace.clientWidth -
    splitterWidth -
    rightPanelWidth -
    minimumViewportWidth;

  const maximumTreeWidth = Math.max(
    minimumTreeWidth,
    availableWidth
  );

  leftPanelWidth = Math.max(
    minimumTreeWidth,
    Math.min(maximumTreeWidth, requestedWidth)
  );

  workspace.style.gridTemplateColumns =
    `${leftPanelWidth}px ${splitterWidth}px minmax(300px, 1fr) ${rightPanelWidth}px`;

  leftSplitter.setAttribute(
    'aria-valuenow',
    String(Math.round(leftPanelWidth))
  );

  resize();
}

leftSplitter.addEventListener('pointerdown', (event) => {
  if (event.button !== 0) return;

  splitterDragging = true;
  leftSplitter.classList.add('dragging');
  workspace.classList.add('resizing-panels');
  leftSplitter.setPointerCapture(event.pointerId);
  event.preventDefault();
});

leftSplitter.addEventListener('pointermove', (event) => {
  if (!splitterDragging) return;

  const bounds = workspace.getBoundingClientRect();
  setLeftPanelWidth(event.clientX - bounds.left);
});

function stopSplitterDragging() {
  if (!splitterDragging) return;

  splitterDragging = false;
  leftSplitter.classList.remove('dragging');
  workspace.classList.remove('resizing-panels');
}

leftSplitter.addEventListener('pointerup', stopSplitterDragging);
leftSplitter.addEventListener('pointercancel', stopSplitterDragging);
leftSplitter.addEventListener('lostpointercapture', stopSplitterDragging);

leftSplitter.addEventListener('keydown', (event) => {
  if (event.key === 'ArrowLeft') {
    setLeftPanelWidth(leftPanelWidth - 15);
    event.preventDefault();
  } else if (event.key === 'ArrowRight') {
    setLeftPanelWidth(leftPanelWidth + 15);
    event.preventDefault();
  } else if (event.key === 'Home') {
    setLeftPanelWidth(180);
    event.preventDefault();
  }
});

window.addEventListener('resize', () => {
  setLeftPanelWidth(leftPanelWidth);
});

function animate() {
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
}

animate();

document.getElementById('resetView').addEventListener('click', () => {
  axisOriginSelect.value = 'assembly';
  camera.position.set(2, 2, 3);
  controls.target.set(0, 0, 0);
  updateAxesOrigin();
});

const gridToggleButton = document.getElementById('toggleGrid');

gridToggleButton.addEventListener('click', () => {
  grid.visible = !grid.visible;
  gridToggleButton.textContent = grid.visible ? 'Grid: On' : 'Grid: Off';
  gridToggleButton.setAttribute('aria-pressed', String(grid.visible));
});

function formatProgressElapsed(seconds) {
  const total = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(total / 60);
  const remaining = total % 60;
  return `${String(minutes).padStart(2, '0')}:${String(remaining).padStart(2, '0')}`;
}

let wrlProgressStartedAt = null;
let wrlProgressTimer = null;

function updateWrlProgress(progress) {
  const panel = document.getElementById('wrlProgressPanel');
  const status = document.getElementById('wrlProgressStatus');
  const percent = document.getElementById('wrlProgressPercent');
  const bar = document.getElementById('wrlProgressBar');
  const stage = document.getElementById('wrlProgressStage');
  const count = document.getElementById('wrlProgressCount');
  const elapsed = document.getElementById('wrlProgressElapsed');
  const item = document.getElementById('wrlProgressItem');

  if (!panel || !progress) return;

  panel.hidden = false;

  if (progress.type === 'start') {
    wrlProgressStartedAt = Date.now();
    if (wrlProgressTimer) clearInterval(wrlProgressTimer);

    wrlProgressTimer = setInterval(() => {
      if (wrlProgressStartedAt !== null) {
        elapsed.textContent =
          `Elapsed: ${formatProgressElapsed((Date.now() - wrlProgressStartedAt) / 1000)}`;
      }
    }, 1000);
  }

  const value = Math.max(0, Math.min(100, Number(progress.percent) || 0));
  percent.textContent = `${Math.round(value)}%`;
  bar.style.width = `${value}%`;

  if (progress.status === 'cache-hit') {
    status.textContent = 'Verified cached workspace loaded';
  } else if (progress.status === 'fresh-complete') {
    status.textContent = 'WRL processing complete';
  } else {
    status.textContent = 'Processing WRL';
  }

  stage.textContent = progress.stageName || 'Preparing';
  count.textContent =
    `Components exported: ${progress.componentsExported ?? 0} / ${progress.totalExports ?? 0}`;

  if (progress.itemLabel) {
    item.textContent =
      `${progress.itemLabel} (${progress.itemCompleted} / ${progress.itemTotal})`;
  } else if (progress.status === 'cache-hit') {
    item.textContent = 'Using previously verified geometry exports';
  } else if (progress.status === 'fresh-complete') {
    item.textContent = 'All processing stages completed successfully';
  } else {
    item.textContent = '';
  }

  if (progress.type === 'complete') {
    if (wrlProgressTimer) {
      clearInterval(wrlProgressTimer);
      wrlProgressTimer = null;
    }
    if (wrlProgressStartedAt !== null) {
      elapsed.textContent =
        `Elapsed: ${formatProgressElapsed((Date.now() - wrlProgressStartedAt) / 1000)}`;
    }
  }
}

if (window.wrlExplorer.onWrlProgress) {
  window.wrlExplorer.onWrlProgress(updateWrlProgress);
}

document.getElementById('openFile').addEventListener('click', async () => {
  const button = document.getElementById('openFile');
  const file = await window.wrlExplorer.selectWrlFile();
  if (!file) return;

  const status = document.getElementById('viewportStatus');
  const sourceInfo = document.getElementById('sourceInfo');

  button.disabled = true;
  document.getElementById('fileStatus').textContent = file.name;
  sourceInfo.textContent =
    `${file.name}\n${(file.size / 1048576).toFixed(2)} MB`;

  status.textContent = 'Processing WRL and exporting component geometry...';

  try {
    const result = await window.wrlExplorer.processWrl(file.path);

    sourceInfo.textContent =
      `${file.name}\n` +
      `Processing workspace: ${result.workspace}\n` +
      `Published scene: ${result.exportsDirectory}\n` +
      `Components: ${result.componentCount}\n` +
      `Geometry resources: ${result.geometryCount}`;

    status.textContent = 'WRL processing complete. Building component scene...';

    // Reuse the existing, verified component-scene builder.
    await buildAndDisplayComponentScene();
  } catch (error) {
    status.textContent = 'WRL load failed: ' + error.message;
    document.getElementById('wrlProgressStatus').textContent =
      'WRL processing failed';
    document.getElementById('wrlProgressItem').textContent = error.message;
    console.error('WRL processing failed:', error);
  } finally {
    button.disabled = false;
    if (wrlProgressTimer) {
      clearInterval(wrlProgressTimer);
      wrlProgressTimer = null;
    }
  }
});


// GRENNY WORKBENCH CACHE BROWSER
const grennyOverlay = document.getElementById('grennyOverlay');
const grennyPublication = document.getElementById('grennyPublication');
const grennySearch = document.getElementById('grennySearch');
const grennySearchButton = document.getElementById('grennySearchButton');
const grennyStatus = document.getElementById('grennyStatus');
const grennyResults = document.getElementById('grennyResults');
const openGrennyButton = document.getElementById('openGrenny');
const closeGrennyButton = document.getElementById('closeGrenny');
const configureGrennyLibraryButton =
  document.getElementById('configureGrennyLibrary');

function formatGrennyBytes(bytes) {
  return `${(bytes / 1048576).toFixed(2)} MB`;
}

function showGrennyStatus(message, error = false) {
  grennyStatus.textContent = message;
  grennyStatus.classList.toggle('complete', !error);
}

async function loadGrennyFiles() {
  const folder = grennyPublication.value;
  if (!folder) return;

  grennySearchButton.disabled = true;
  grennyResults.replaceChildren();
  showGrennyStatus('Reading cached WRL files...');

  try {
    const files = await window.wrlExplorer.getGrennyFiles({
      folder,
      search: grennySearch.value.trim(),
      limit: 200
    });

    if (!files.length) {
      grennyResults.innerHTML =
        '<div class="empty-message">No matching cached WRL/WRZ files</div>';
      showGrennyStatus('No matching files found.');
      return;
    }

    for (const file of files) {
      const row = document.createElement('div');
      row.className = 'grenny-file';

      const info = document.createElement('div');
      info.className = 'grenny-file-info';

      const name = document.createElement('div');
      name.className = 'grenny-file-name';
      name.textContent = file.name;

      const meta = document.createElement('div');
      meta.className = 'grenny-file-meta';
      meta.textContent =
        `${formatGrennyBytes(file.bytes)} · ${file.last_modified}`;

      info.append(name, meta);

      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = 'Load into Explorer';
      button.addEventListener('click', () => loadGrennySelection(file, button));

      row.append(info, button);
      grennyResults.append(row);
    }

    showGrennyStatus(
      `${files.length} cached file(s) shown. Maximum 200 per search.`
    );
  } catch (error) {
    showGrennyStatus(`Grenny catalogue error: ${error.message}`, true);
  } finally {
    grennySearchButton.disabled = false;
  }
}

async function loadGrennySelection(file, selectedButton) {
  const otherButtons = grennyResults.querySelectorAll('button');
  otherButtons.forEach(button => button.disabled = true);
  selectedButton.textContent = 'Staging...';

  const status = document.getElementById('viewportStatus');
  const sourceInfo = document.getElementById('sourceInfo');

  openGrennyButton.disabled = true;
  document.getElementById('openFile').disabled = true;

  try {
    showGrennyStatus(`Copying ${file.name} into the local processing workspace...`);

    const staged = await window.wrlExplorer.stageGrennyFile(file);

    grennyOverlay.hidden = true;
    document.getElementById('fileStatus').textContent = file.name;
    sourceInfo.textContent =
      `${file.name}\n` +
      `Grenny publication: ${file.folder}\n` +
      `Staged source: ${staged.path}\n` +
      `Size: ${formatGrennyBytes(staged.bytes)}`;

    status.textContent = 'Processing Grenny WRL and exporting component geometry...';

    const result = await window.wrlExplorer.processWrl(staged.path, 'grenny');

    sourceInfo.textContent =
      `${file.name}\n` +
      `Grenny publication: ${file.folder}\n` +
      `Processing workspace: ${result.workspace}\n` +
      `Published scene: ${result.exportsDirectory}\n` +
      `Components: ${result.componentCount}\n` +
      `Geometry resources: ${result.geometryCount}`;

    status.textContent = 'WRL processing complete. Building component scene...';
    await buildAndDisplayComponentScene();
  } catch (error) {
    status.textContent = 'Grenny WRL load failed: ' + error.message;
    document.getElementById('wrlProgressStatus').textContent =
      'Grenny WRL processing failed';
    document.getElementById('wrlProgressItem').textContent = error.message;
    console.error('Grenny WRL processing failed:', error);
    showGrennyStatus(`Load failed: ${error.message}`, true);
    grennyOverlay.hidden = false;
  } finally {
    openGrennyButton.disabled = false;
    document.getElementById('openFile').disabled = false;
    otherButtons.forEach(button => button.disabled = false);
    selectedButton.textContent = 'Load into Explorer';
    if (wrlProgressTimer) {
      clearInterval(wrlProgressTimer);
      wrlProgressTimer = null;
    }
  }
}

openGrennyButton.addEventListener('click', async () => {
  grennyOverlay.hidden = false;
  openGrennyButton.disabled = true;
  grennyPublication.replaceChildren();
  grennyPublication.add(new Option('Loading publications...', ''));

  try {
    const publications = await window.wrlExplorer.getGrennyPublications();
    grennyPublication.replaceChildren();

    for (const publication of publications) {
      grennyPublication.add(new Option(publication, publication));
    }

    if (!publications.length) {
      grennyPublication.add(new Option('No publications found', ''));
      showGrennyStatus('No cached WRL/WRZ publications found.', true);
    } else {
      await loadGrennyFiles();
    }
  } catch (error) {
    showGrennyStatus(`Unable to read Grenny cache: ${error.message}`, true);
  } finally {
    openGrennyButton.disabled = false;
  }
});

grennyPublication.addEventListener('change', loadGrennyFiles);
grennySearchButton.addEventListener('click', loadGrennyFiles);
grennySearch.addEventListener('keydown', event => {
  if (event.key === 'Enter') loadGrennyFiles();
});
configureGrennyLibraryButton.addEventListener('click', async () => {
  grennyOverlay.hidden = true;
  folderSetupOverlay.hidden = false;
  await refreshExplorerSettings();
});

closeGrennyButton.addEventListener('click', () => {
  grennyOverlay.hidden = true;
});


// INITIALISE THREE-FOLDER SETUP
const folderSetupOverlay = document.getElementById('folderSetupOverlay');
const openFolderSetupButton = document.getElementById('openFolderSetup');
const closeFolderSetupButton = document.getElementById('closeFolderSetup');
const folderSetupStatus = document.getElementById('folderSetupStatus');
const grennyLibraryRootPath = document.getElementById('grennyLibraryRootPath');
const selectGrennyLibraryButton = document.getElementById('selectGrennyLibrary');

const folderSettingElements = {
  sourceDirectory: document.getElementById('sourceDirectoryPath'),
  workingDirectory: document.getElementById('workingDirectoryPath'),
  outputDirectory: document.getElementById('outputDirectoryPath')
};

function displayExplorerSettings(settings) {
  grennyLibraryRootPath.textContent =
    settings.grennyLibraryRoot || 'Not configured — optional';
  grennyLibraryRootPath.title = settings.grennyLibraryRoot || '';

  for (const [key, element] of Object.entries(folderSettingElements)) {
    const directory = settings[key];
    element.textContent = directory || 'Not configured';
    element.title = directory || '';
  }

  const configured = Object.keys(folderSettingElements)
    .every(key => Boolean(settings[key]));

  closeFolderSetupButton.disabled = true;
  folderSetupStatus.classList.remove('complete');

  return configured;
}

async function refreshExplorerSettings() {
  const settings = await window.wrlExplorer.getExplorerSettings();
  const configured = displayExplorerSettings(settings);

  if (!configured) {
    folderSetupStatus.textContent = 'Configure all three folders to continue.';
    return false;
  }

  folderSetupStatus.textContent = 'Checking folder access and separation...';

  const result = await window.wrlExplorer.validateExplorerSettings();

  if (!result.valid) {
    folderSetupStatus.textContent =
      'Folder validation failed: ' + result.errors.join(' ');
    return false;
  }

  folderSetupStatus.textContent =
    'All three folders passed validation. You can continue.';
  folderSetupStatus.classList.add('complete');
  closeFolderSetupButton.disabled = false;

  return true;
}

function showFolderSetup() {
  folderSetupOverlay.hidden = false;
}

openFolderSetupButton.addEventListener('click', showFolderSetup);

selectGrennyLibraryButton.addEventListener('click', async () => {
  selectGrennyLibraryButton.disabled = true;
  folderSetupStatus.textContent =
    'Choose the Grenny library root containing wbfiles and wbcache...';

  try {
    const selectedPath = await window.wrlExplorer.selectGrennyLibrary();
    if (selectedPath) {
      await refreshExplorerSettings();
      folderSetupStatus.textContent =
        'Grenny library validated and saved. Grenny remains optional.';
    } else {
      folderSetupStatus.textContent = 'Grenny library selection cancelled.';
    }
  } catch (error) {
    console.error('Could not configure Grenny library:', error);
    folderSetupStatus.textContent =
      `Grenny library validation failed: ${error.message}`;
  } finally {
    selectGrennyLibraryButton.disabled = false;
  }
});

closeFolderSetupButton.addEventListener('click', () => {
  if (!closeFolderSetupButton.disabled) {
    folderSetupOverlay.hidden = true;
  }
});

folderSetupOverlay.querySelectorAll('[data-folder-setting]').forEach(button => {
  button.addEventListener('click', async () => {
    const settingKey = button.dataset.folderSetting;
    button.disabled = true;
    folderSetupStatus.textContent = 'Select the folder in the folder picker...';

    try {
      const selectedPath =
        await window.wrlExplorer.selectExplorerDirectory(settingKey);

      if (selectedPath) {
        await refreshExplorerSettings();
      } else {
        folderSetupStatus.textContent = 'Folder selection cancelled.';
      }
    } catch (error) {
      console.error(`Could not select ${settingKey}:`, error);
      folderSetupStatus.textContent = `Folder selection failed: ${error.message}`;
    } finally {
      button.disabled = false;
    }
  });
});

async function initialiseFolderSetup() {
  try {
    const complete = await refreshExplorerSettings();
    if (!complete) showFolderSetup();
  } catch (error) {
    console.error('Could not initialise folder setup:', error);
    folderSetupStatus.textContent = `Could not read folder settings: ${error.message}`;
    showFolderSetup();
  }
}

initialiseFolderSetup();

console.log('WRL Component Explorer viewport initialised');




// COMPONENT HIERARCHY TREE AND SELECTION
let selectedTreeRow = null;
let selectedComponentGroup = null;

const measurementTool = new MeasurementTool({
  scene,
  camera,
  renderer,
  getModel: () => loadedModel,
  getSelectedGroup: () => selectedComponentGroup
});
let componentTreeEntries = new Map();
let objectIndexGroups = [];

const objectIndexSearch = document.getElementById('objectIndexSearch');
const objectIndexResults = document.getElementById('objectIndexResults');
let highlightedMaterials = [];
let visibilitySnapshot = null;

const showAllButton = document.getElementById('showAllComponents');
const isolateButton = document.getElementById('isolateSelectedComponent');
const restoreVisibilityButton = document.getElementById('restoreVisibility');

function updateVisibilityControls() {
  isolateButton.disabled = !selectedComponentGroup;
  restoreVisibilityButton.disabled = !visibilitySnapshot;
}

function updateVisibilityIndicator(entry) {
  const visible = entry.group.visible;

  entry.visibilityButton.textContent = visible ? '◉' : '○';
  entry.visibilityButton.classList.toggle('is-hidden', !visible);
  entry.visibilityButton.title = visible
    ? 'Visible – click to hide this component'
    : 'Hidden – click to reveal this component';
  entry.visibilityButton.setAttribute('aria-pressed', String(visible));
  entry.visibilityButton.setAttribute(
    'aria-label',
    `${visible ? 'Hide' : 'Reveal'} ${entry.group.name || entry.group.userData.def}`
  );
}

function refreshVisibilityIndicators() {
  for (const entry of componentTreeEntries.values()) {
    updateVisibilityIndicator(entry);
  }
}

function setComponentVisibility(group, visible) {
  group.visible = visible;

  const entry = componentTreeEntries.get(group.userData?.def);
  if (entry) updateVisibilityIndicator(entry);
}

function showAllComponents() {
  for (const entry of componentTreeEntries.values()) {
    setComponentVisibility(entry.group, true);
  }

  visibilitySnapshot = null;
  updateVisibilityControls();
}

function isWithinComponent(group, ancestor) {
  let current = group;

  while (current) {
    if (current === ancestor) return true;
    current = current.parent;
  }

  return false;
}

function isolateSelectedComponent() {
  if (!selectedComponentGroup) return;

  if (!visibilitySnapshot) {
    visibilitySnapshot = new Map();

    for (const entry of componentTreeEntries.values()) {
      visibilitySnapshot.set(entry.group, entry.group.visible);
    }
  }

  for (const entry of componentTreeEntries.values()) {
    const group = entry.group;

    const isSelectedBranch =
      isWithinComponent(selectedComponentGroup, group) ||
      isWithinComponent(group, selectedComponentGroup);

    setComponentVisibility(group, isSelectedBranch);
  }

  updateVisibilityControls();
}

function restoreVisibility() {
  if (!visibilitySnapshot) return;

  for (const [group, visible] of visibilitySnapshot) {
    group.visible = visible;
  }

  visibilitySnapshot = null;
  refreshVisibilityIndicators();
  updateVisibilityControls();
}

showAllButton.addEventListener('click', showAllComponents);
isolateButton.addEventListener('click', isolateSelectedComponent);
restoreVisibilityButton.addEventListener('click', restoreVisibility);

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

  selectedComponentGroup = group;
  updateVisibilityControls();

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
    // Keep hierarchy scrolling inside the left panel.
    // scrollIntoView() can otherwise move the entire application body.
    const panel = entry.label.closest('.left-panel');
    if (panel) {
      const labelRect = entry.label.getBoundingClientRect();
      const panelRect = panel.getBoundingClientRect();

      if (labelRect.top < panelRect.top) {
        panel.scrollTop -= panelRect.top - labelRect.top;
      } else if (labelRect.bottom > panelRect.bottom) {
        panel.scrollTop += labelRect.bottom - panelRect.bottom;
      }
    }
  }

  showComponentProperties(group);
  highlightComponent(group);
  updateAxesOrigin();
}

function renderObjectIndexResults(query = '') {
  objectIndexResults.replaceChildren();

  const searchTerm = query.trim().toLocaleLowerCase();

  if (!searchTerm) {
    const message = document.createElement('div');
    message.className = 'object-index-message';
    message.textContent = 'Type a component name or GRA number';
    objectIndexResults.appendChild(message);
    return;
  }

  const matches = objectIndexGroups.filter(group => {
    const searchableValues = [
      group.name,
      ...Object.values(group.userData || {})
    ];

    return searchableValues.some(value =>
      value !== null &&
      value !== undefined &&
      String(value).toLocaleLowerCase().includes(searchTerm)
    );
  });

  if (!matches.length) {
    const message = document.createElement('div');
    message.className = 'object-index-message';
    message.textContent = 'No matching components';
    objectIndexResults.appendChild(message);
    return;
  }

  const visibleMatches = matches.slice(0, 60);

  for (const group of visibleMatches) {
    const result = document.createElement('button');
    result.type = 'button';
    result.className = 'object-index-result';

    const name = document.createElement('strong');
    name.textContent =
      group.userData?.componentName || group.name || 'Unnamed component';

    const def = document.createElement('span');
    def.textContent = group.userData.def;

    result.append(name, def);
    result.addEventListener('click', () => selectComponent(group));
    objectIndexResults.appendChild(result);
  }

  if (matches.length > visibleMatches.length) {
    const message = document.createElement('div');
    message.className = 'object-index-message';
    message.textContent =
      `Showing ${visibleMatches.length} of ${matches.length} matches. Refine your search.`;
    objectIndexResults.appendChild(message);
  } else {
    const message = document.createElement('div');
    message.className = 'object-index-message';
    message.textContent = `${matches.length} matching component${matches.length === 1 ? '' : 's'}`;
    objectIndexResults.appendChild(message);
  }
}

objectIndexSearch.addEventListener('input', () => {
  renderObjectIndexResults(objectIndexSearch.value);
});

function renderComponentTree(model) {
  const container = document.getElementById('componentTree');

  container.replaceChildren();
  componentTreeEntries.clear();
  selectedTreeRow = null;
  selectedComponentGroup = null;
  visibilitySnapshot = null;
  updateVisibilityControls();
  clearComponentHighlight();
  updateAxesOrigin();

  const componentGroups = model.children.filter(
    child => child.userData?.def
  );

  objectIndexGroups = [];

  function collectObjectIndexGroups(group) {
    objectIndexGroups.push(group);

    for (const child of group.children) {
      if (child.userData?.def) {
        collectObjectIndexGroups(child);
      }
    }
  }

  for (const group of componentGroups) {
    collectObjectIndexGroups(group);
  }

  objectIndexSearch.value = '';
  objectIndexSearch.disabled = false;
  renderObjectIndexResults();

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

    const visibilityButton = document.createElement('button');
    visibilityButton.type = 'button';
    visibilityButton.className = 'tree-visibility';
    visibilityButton.textContent = group.visible ? '◉' : '○';

    const childContainer = document.createElement('div');
    childContainer.className = 'tree-children';
    childContainer.style.display = depth === 0 ? 'block' : 'none';

    const entry = {
      group,
      label,
      node,
      toggle,
      visibilityButton,
      childContainer,
      parent: parentEntry
    };

    componentTreeEntries.set(group.userData.def, entry);
    updateVisibilityIndicator(entry);

    visibilityButton.addEventListener('click', (event) => {
      event.stopPropagation();
      setComponentVisibility(group, !group.visible);
    });

    row.append(toggle, label, visibilityButton);
    node.appendChild(row);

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
  refreshVisibilityIndicators();
  updateVisibilityControls();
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

  // Ignore orbit/pan drags; only process a short primary-button click.
  if (event.button !== 0 || Math.hypot(
    event.clientX - start.x,
    event.clientY - start.y
  ) > 5) return;

  if (measurementTool.active) {
    measurementTool.handlePointerUp(event);
    return;
  }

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

function disposeComponentScene(model, geometryCache) {
  if (!model) return;

  const geometries = new Set();
  const materials = new Set();

  model.traverse(child => {
    if (child.geometry) {
      geometries.add(child.geometry);
    }

    if (!child.material) return;

    const childMaterials = Array.isArray(child.material)
      ? child.material
      : [child.material];

    for (const material of childMaterials) {
      if (material) materials.add(material);
    }
  });

  for (const material of materials) {
    material.dispose();
  }

  for (const geometry of geometries) {
    geometry.dispose();
  }

  if (geometryCache) {
    geometryCache.clear();
  }
}

// COMPONENT SCENE BUILDER
async function buildAndDisplayComponentScene() {
  const status = document.getElementById('viewportStatus');
  const button = document.getElementById('loadSharedGeometry');
  const closeButton = document.getElementById('closeTopic');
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
    const bounds = new THREE.Box3().setFromObject(model);

    if (bounds.isEmpty()) {
      disposeComponentScene(model, result.geometryCache);
      throw new Error('The component scene contains no visible geometry');
    }

    // Keep the existing scene until the replacement has valid geometry.
    if (loadedModel) {
      scene.remove(loadedModel);
      clearComponentHighlight();
      disposeComponentScene(loadedModel, loadedGeometryCache);
    }

    measurementTool.clear();
    loadedModel = model;
    loadedGeometryCache = result.geometryCache;
    scene.add(model);
    renderComponentTree(model);

    // Centre the complete component assembly for viewing.

    const size = bounds.getSize(new THREE.Vector3());
    const centre = bounds.getCenter(new THREE.Vector3());
    const largest = Math.max(size.x, size.y, size.z);

    model.position.sub(centre);
    model.updateMatrixWorld(true);
    originalWrlOrigin = model.localToWorld(new THREE.Vector3(0, 0, 0)).clone();

    camera.position.set(
      largest * 1.8,
      largest * 1.5,
      largest * 2
    );

    camera.near = Math.max(largest / 10000, 0.0001);
    camera.far = Math.max(largest * 100, 100);
    camera.updateProjectionMatrix();

    controls.target.set(0, 0, 0);
    updateAxesOrigin();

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
    throw error;
  } finally {
    button.disabled = false;
    closeButton.disabled = !loadedModel;
    document.getElementById('exportVisibleObjects').disabled = !loadedModel;
  }
}

function closeCurrentTopic() {
  if (!loadedModel) return;

  const model = loadedModel;
  const geometryCache = loadedGeometryCache;

  scene.remove(model);

  measurementTool.clear();
  clearComponentHighlight();
  disposeComponentScene(model, geometryCache);

  loadedModel = null;
  loadedGeometryCache = null;
  originalWrlOrigin = null;

  selectedComponentGroup = null;
  selectedTreeRow = null;
  visibilitySnapshot = null;

  componentTreeEntries.clear();
  objectIndexGroups = [];

  objectIndexSearch.value = '';
  objectIndexSearch.disabled = true;

  objectIndexResults.replaceChildren();

  const indexMessage = document.createElement('div');
  indexMessage.className = 'object-index-message';
  indexMessage.textContent = 'Build a component scene to search';
  objectIndexResults.appendChild(indexMessage);

  document.getElementById('componentTree').replaceChildren();

  const properties = document.getElementById('properties');
  properties.replaceChildren();

  const propertyMessage = document.createElement('div');
  propertyMessage.className = 'object-index-message';
  propertyMessage.textContent = 'No component selected';
  properties.appendChild(propertyMessage);

  updateVisibilityControls();

  axisOriginSelect.value = 'assembly';
  camera.position.set(2, 2, 3);
  controls.target.set(0, 0, 0);
  updateAxesOrigin();

  document.getElementById('closeTopic').disabled = true;
  document.getElementById('exportVisibleObjects').disabled = true;
  document.getElementById('viewportStatus').textContent =
    'Topic closed. Source file remains selected.';
}

document.getElementById('closeTopic').addEventListener(
  'click',
  closeCurrentTopic
);

document.getElementById('exportVisibleObjects').addEventListener('click', async () => {
  const button = document.getElementById('exportVisibleObjects');
  const status = document.getElementById('viewportStatus');
  if (!loadedModel || button.disabled) return;

  button.disabled = true;
  try {
    status.textContent = 'Preparing visible component OBJ files...';
    const objects = collectVisibleComponentObjects(loadedModel);

    if (!objects.length) {
      status.textContent = 'No visible components with OBJ geometry to export.';
      return;
    }

    const manifest = {
      format: 'wrl-component-explorer-obj-zip-v2',
      coordinateSystem: 'original WRL model-root coordinates',
      placement: 'assembly transforms baked into OBJ vertex coordinates',
      freeCADImport: 'Import all OBJ files without applying additional placement transforms',
      createdAt: new Date().toISOString(),
      exportScope: 'all effectively visible components with OBJ geometry',
      componentCount: objects.length,
      components: objects.map(({ filename, componentDef, componentName, geometryId, assemblyTransform, vertexCount }) => ({
        filename, componentDef, componentName, geometryId, assemblyTransform, vertexCount
      }))
    };

    status.textContent = `Creating ZIP archive (${objects.length} OBJ files)...`;
    const result = await window.wrlExplorer.saveVisibleObjZip({
      files: objects.map(({ filename, objText }) => ({ filename, content: objText })),
      manifest
    });

    if (result?.saved) {
      status.textContent = `Exported ${objects.length} OBJ files to ${result.path}`;
    } else {
      status.textContent = 'OBJ ZIP export cancelled.';
    }
  } catch (error) {
    status.textContent = 'OBJ ZIP export failed: ' + error.message;
    console.error('OBJ ZIP export failed:', error);
  } finally {
    button.disabled = !loadedModel;
  }
});

document.getElementById('loadSharedGeometry').addEventListener('click', async () => {
  try {
    await buildAndDisplayComponentScene();
  } catch (error) {
    // The scene builder has already displayed the error.
  }
});
