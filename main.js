import { app, BrowserWindow, dialog, ipcMain } from 'electron';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs/promises';

import { execFile, spawn } from "node:child_process";
import { promisify } from "node:util";
import { createHash } from 'node:crypto';
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const execFileAsync = promisify(execFile);

function getBackendDirectory() {
  return app.isPackaged
    ? path.join(process.resourcesPath, 'backend')
    : path.join(__dirname, 'backend');
}

// Active per-WRL workspace. Null means use the original exports directory.
let activeWorkspaceExports = null;

function getSceneExportsDirectory() {
  return activeWorkspaceExports ||
    path.join(__dirname, 'exports');
}

let mainWindow = null;
let lastWrlDirectory = null;

function createWindow() {
  const win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1050,
    minHeight: 650,
    backgroundColor: '#15191f',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  mainWindow = win;

  win.on('closed', () => {
    if (mainWindow === win) mainWindow = null;
  });

  win.loadFile(path.join(__dirname, 'frontend', 'index.html'));
}

ipcMain.handle('select-wrl', async () => {
  const result = await dialog.showOpenDialog(mainWindow, {
    title: 'Open Cortona3D WRL file',
    defaultPath: lastWrlDirectory || undefined,
    properties: ['openFile'],
    filters: [
      { name: 'VRML files', extensions: ['wrl', 'wrz'] },
      { name: 'All files', extensions: ['*'] }
    ]
  });

  if (result.canceled || !result.filePaths.length) return null;

  const filePath = result.filePaths[0];
  lastWrlDirectory = path.dirname(filePath);

  const stat = await fs.stat(filePath);

  return {
    name: path.basename(filePath),
    path: filePath,
    size: stat.size
  };
});

ipcMain.handle('load-test-obj', async () => {
  const objPath = app.isPackaged
    ? path.join(app.getPath('temp'), 'wrl-component-explorer', 'oil_sump_pan.obj')
    : path.join(__dirname, 'exports', 'oil_sump_pan.obj');

  return await fs.readFile(objPath, 'utf8');
});
ipcMain.handle('load-geometry-catalogue', async () => {
  return await fs.readFile(
    path.join(getSceneExportsDirectory(), 'geometry_catalogue.json'),
    'utf8'
  );
});

ipcMain.handle('load-component-hierarchy', async () => {
  return await fs.readFile(
    path.join(getSceneExportsDirectory(), 'component_hierarchy.json'),
    'utf8'
  );
});

ipcMain.handle('load-geometry-manifest', async () => {
  return await fs.readFile(
    path.join(getSceneExportsDirectory(), 'geometry_manifest.json'),
    'utf8'
  );
});

ipcMain.handle('load-shared-geometry', async (_event, geometryId) => {
  if (typeof geometryId !== 'string' || !/^_[A-Za-z0-9_]+$/.test(geometryId)) {
    throw new Error('Invalid geometry ID');
  }

  const objPath = path.join(
    getSceneExportsDirectory(),
    'geometries',
    `${geometryId}.obj`
  );

  return await fs.readFile(objPath, 'utf8');
});
ipcMain.handle('load-geometry-resource', async (_event, geometryId) => {
  if (typeof geometryId !== 'string' || !geometryId.trim()) {
    throw new Error('Invalid geometry ID');
  }

  const exportsDir = path.resolve(getSceneExportsDirectory());
  const manifestPath = path.join(exportsDir, 'geometry_manifest.json');
  const manifest = JSON.parse(await fs.readFile(manifestPath, 'utf8'));

  if (!manifest.resources ||
      !Object.prototype.hasOwnProperty.call(manifest.resources, geometryId)) {
    throw new Error(`Unknown geometry resource: ${geometryId}`);
  }

  const resource = manifest.resources[geometryId];

  if (!resource || typeof resource.filename !== 'string' ||
      !resource.filename.endsWith('.obj')) {
    throw new Error('Invalid geometry resource filename');
  }

  const objPath = path.resolve(exportsDir, resource.filename);
  const relativePath = path.relative(exportsDir, objPath);

  if (!relativePath ||
      relativePath === '..' ||
      relativePath.startsWith(`..${path.sep}`) ||
      path.isAbsolute(relativePath)) {
    throw new Error('Geometry resource path is outside exports');
  }

  return await fs.readFile(objPath, 'utf8');
});


ipcMain.handle('load-hose-resource', async (_event, hoseId) => {
  if (typeof hoseId !== 'string' || !hoseId.trim()) {
    throw new Error('Invalid hose ID');
  }

  const exportsDir = path.resolve(getSceneExportsDirectory());
  const manifestPath = path.join(exportsDir, 'geometry_manifest.json');
  const manifest = JSON.parse(await fs.readFile(manifestPath, 'utf8'));

  if (!manifest.hose_resources ||
      !Object.prototype.hasOwnProperty.call(manifest.hose_resources, hoseId)) {
    throw new Error(`Unknown hose resource: ${hoseId}`);
  }

  const resource = manifest.hose_resources[hoseId];

  if (!resource || typeof resource.filename !== 'string' ||
      !resource.filename.endsWith('.json')) {
    throw new Error('Invalid hose resource filename');
  }

  const hosePath = path.resolve(exportsDir, resource.filename);
  const relativePath = path.relative(exportsDir, hosePath);

  if (!relativePath ||
      relativePath === '..' ||
      relativePath.startsWith(`..${path.sep}`) ||
      path.isAbsolute(relativePath)) {
    throw new Error('Hose resource path is outside exports');
  }

  return await fs.readFile(hosePath, 'utf8');
});



// GENERAL WRL PROCESSING PIPELINE
ipcMain.handle('process-wrl', async (event, sourcePath) => {
  const sendProgress = (data) => {
    if (!event.sender.isDestroyed()) {
      event.sender.send('wrl-progress', data);
    }
  };

  const stageCount = 8;
  const stageNames = [
    'Preprocessing WRL',
    'Building component inventory',
    'Building component hierarchy',
    'Building geometry catalogue',
    'Exporting shared geometries',
    'Exporting inline components',
    'Exporting HoseSplineFlow2 resources',
    'Building geometry manifest'
  ];

  let sharedCompleted = 0;
  let sharedTotal = 0;
  let inlineCompleted = 0;
  let inlineTotal = 0;
  let hoseCompleted = 0;
  let hoseTotal = 0;
  let totalExports = 0;
  let componentCount = 0;

  const progressDetails = () => ({
    sharedCompleted,
    sharedTotal,
    inlineCompleted,
    inlineTotal,
    hoseCompleted,
    hoseTotal,
    componentsExported: sharedCompleted + inlineCompleted + hoseCompleted,
    totalExports,
    componentCount
  });
  if (typeof sourcePath !== 'string' || !sourcePath.trim()) {
    throw new Error('No WRL source file was supplied');
  }

  const source = path.resolve(sourcePath);
  const sourceStat = await fs.stat(source);

  if (!sourceStat.isFile()) {
    throw new Error('The selected WRL source is not a file');
  }

  // Identify the source by its actual contents, not its directory.
  const sourceHash = createHash('sha256')
    .update(await fs.readFile(source))
    .digest('hex');

  const settings = await readExplorerSettings();
  if (!settings.workingDirectory) {
    throw new Error('Please select a Working Parts Directory first');
  }

  const workingRoot = path.resolve(settings.workingDirectory);
  const workingStat = await fs.stat(workingRoot);

  if (!workingStat.isDirectory()) {
    throw new Error('The Working Parts Directory is not a directory');
  }

  const safeName = path.basename(source, path.extname(source))
    .replace(/[^A-Za-z0-9._-]+/g, '_')
    .replace(/^[_\.]+|[_\.]+$/g, '') || 'WRL_Project';

  const staticFilename =
    `${path.basename(source, path.extname(source))}.static.wrl`;

  // Check existing workspaces for a complete matching cache.
  const entries = await fs.readdir(workingRoot, { withFileTypes: true });

  const candidates = entries
    .filter(entry => entry.isDirectory())
    .sort((a, b) => a.name.localeCompare(b.name, undefined, {
      numeric: true
    }));

  for (const entry of candidates) {
    const workspace = path.join(workingRoot, entry.name);
    const exportsDir = path.join(workspace, 'exports');

    try {
      const metadata = JSON.parse(await fs.readFile(
        path.join(workspace, 'workspace.json'), 'utf8'
      ));

      if (
        metadata.cacheVersion !== 3 ||
        metadata.sourceHash !== sourceHash ||
        metadata.sourceSize !== sourceStat.size ||
        typeof metadata.sourcePath !== 'string'
      ) {
        continue;
      }

      // Use the original filename stored with this cached workspace.
      const cachedStaticFilename =
        `${path.basename(metadata.sourcePath, path.extname(metadata.sourcePath))}.static.wrl`;

      const requiredFiles = [
        path.join(workspace, cachedStaticFilename),
        path.join(exportsDir, 'component_inventory.json'),
        path.join(exportsDir, 'component_hierarchy.json'),
        path.join(exportsDir, 'geometry_catalogue.json'),
        path.join(exportsDir, 'geometry_manifest.json')
      ];

      let complete = true;

      for (const file of requiredFiles) {
        const stat = await fs.stat(file);
        if (!stat.isFile() || stat.size === 0) {
          complete = false;
          break;
        }
      }

      if (!complete) continue;

      const manifest = JSON.parse(await fs.readFile(
        path.join(exportsDir, 'geometry_manifest.json'), 'utf8'
      ));

      const resources = manifest.resources || {};
      const hoseResources = manifest.hose_resources || {};
      if (
        Object.keys(resources).length === 0 &&
        Object.keys(hoseResources).length === 0
      ) {
        continue;
      }

      // Verify every OBJ path stays inside exports and exists.
      for (const resource of Object.values(resources)) {
        if (!resource || typeof resource.filename !== 'string' ||
            path.isAbsolute(resource.filename)) {
          complete = false;
          break;
        }

        const objPath = path.resolve(exportsDir, resource.filename);
        const relativePath = path.relative(exportsDir, objPath);

        if (
          relativePath === '..' ||
          relativePath.startsWith(`..${path.sep}`) ||
          path.isAbsolute(relativePath)
        ) {
          complete = false;
          break;
        }

        const objStat = await fs.stat(objPath);
        if (!objStat.isFile() || objStat.size === 0) {
          complete = false;
          break;
        }
      }

      if (!complete) continue;

      // Verify every hose JSON stays inside exports and matches its ID.
      for (const [hoseId, resource] of Object.entries(hoseResources)) {
        if (
          !resource ||
          typeof resource.filename !== 'string' ||
          path.isAbsolute(resource.filename)
        ) {
          complete = false;
          break;
        }

        const hosePath = path.resolve(exportsDir, resource.filename);
        const relativePath = path.relative(exportsDir, hosePath);

        if (
          !relativePath ||
          relativePath === '..' ||
          relativePath.startsWith(`..${path.sep}`) ||
          path.isAbsolute(relativePath) ||
          !resource.filename.endsWith('.json')
        ) {
          complete = false;
          break;
        }

        const hoseStat = await fs.stat(hosePath);
        if (!hoseStat.isFile() || hoseStat.size === 0) {
          complete = false;
          break;
        }

        const hoseData = JSON.parse(await fs.readFile(hosePath, 'utf8'));
        const isPlaceholder =
          hoseData.status === 'placeholder' &&
          hoseData.reason === 'hose geometry export deferred';
        const hasGeometry =
          Array.isArray(hoseData.sampled_spine) &&
          hoseData.sampled_spine.length >= 2 &&
          hoseData.sampled_spine.every(point =>
            Array.isArray(point) &&
            point.length === 3 &&
            point.every(Number.isFinite)
          );

        if (
          hoseData.format !== 'hose-spline-flow2-v1' ||
          hoseData.component_id !== hoseId ||
          (!isPlaceholder && !hasGeometry)
        ) {
          complete = false;
          break;
        }
      }

      if (!complete) continue;

      activeWorkspaceExports = exportsDir;

      sendProgress({
        type: 'complete',
        status: 'cache-hit',
        stageName: 'Loaded verified cached workspace',
        percent: 100,
        ...progressDetails(),
        componentsExported:
          Object.keys(resources).length + Object.keys(hoseResources).length,
        totalExports:
          Object.keys(resources).length + Object.keys(hoseResources).length,
        objGeometryCount: Object.keys(resources).length,
        hoseResourceCount: Object.keys(hoseResources).length,
        componentCount: manifest.component_count ??
          Object.keys(manifest.components || {}).length
      });

      return {
        success: true,
        cached: true,
        source,
        workspace,
        exportsDirectory: exportsDir,
        componentCount: manifest.component_count ??
          Object.keys(manifest.components || {}).length,
        geometryCount:
          Object.keys(resources).length + Object.keys(hoseResources).length,
        objGeometryCount: Object.keys(resources).length,
        hoseResourceCount: Object.keys(hoseResources).length
      };
    } catch {
      // Ignore incomplete, unreadable or invalid workspaces.
      continue;
    }
  }

  // No valid cache found: allocate a new workspace.
  let workspace = path.join(workingRoot, safeName);
  let suffix = 2;

  while (true) {
    try {
      await fs.access(workspace);
      workspace = path.join(workingRoot, `${safeName}_${suffix++}`);
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
      break;
    }
  }

  await fs.mkdir(workspace, { recursive: false });

  const exportsDir = path.join(workspace, 'exports');
  const geometryDir = path.join(exportsDir, 'geometries');
  const hoseDir = path.join(exportsDir, 'hose_resources');
  const hoseJobDir = path.join(workspace, 'hose-job');
  await fs.mkdir(geometryDir, { recursive: true });
  await fs.mkdir(hoseDir, { recursive: true });

  const staticWrl = path.join(workspace, staticFilename);
  const inventory = path.join(exportsDir, 'component_inventory.json');
  const hierarchy = path.join(exportsDir, 'component_hierarchy.json');
  const catalogue = path.join(exportsDir, 'geometry_catalogue.json');
  const manifest = path.join(exportsDir, 'geometry_manifest.json');

  const python = '/usr/bin/python3';
  const backend = getBackendDirectory();

  const run = async (script, args, stageIndex) => {
    const stageName = stageNames[stageIndex - 1];

    sendProgress({
      type: 'stage',
      status: 'fresh-processing',
      stageIndex,
      stageCount,
      stageName,
      percent: ((stageIndex - 1) / stageCount) * 100,
      ...progressDetails()
    });

    return await new Promise((resolve, reject) => {
      const child = spawn(python, [
        path.join(backend, script),
        ...args
      ], {
        stdio: ['ignore', 'pipe', 'pipe']
      });

      let stdout = '';
      let stderr = '';
      let pending = '';

      const processLine = (line) => {
        if (!line.startsWith('PROGRESS:')) return;

        try {
          const item = JSON.parse(line.slice('PROGRESS:'.length));

          if (item.kind === 'shared') {
            sharedCompleted = item.completed;
            sharedTotal = item.total;
          } else if (item.kind === 'inline') {
            inlineCompleted = item.completed;
            inlineTotal = item.total;
          } else if (item.kind === 'hose') {
            hoseCompleted = item.completed;
            hoseTotal = item.total;
          } else {
            return;
          }

          const fraction = item.total > 0
            ? item.completed / item.total
            : 1;

          sendProgress({
            type: 'item',
            status: 'fresh-processing',
            stageIndex,
            stageCount,
            stageName,
            itemKind: item.kind,
            itemLabel: item.label,
            itemCompleted: item.completed,
            itemTotal: item.total,
            percent: ((stageIndex - 1 + fraction) / stageCount) * 100,
            ...progressDetails()
          });
        } catch (error) {
          console.error('Invalid Python progress message:', error);
        }
      };

      child.stdout.on('data', (chunk) => {
        const text = chunk.toString();
        stdout += text;
        pending += text;

        const lines = pending.split(/\r?\n/);
        pending = lines.pop() || '';
        for (const line of lines) processLine(line);
      });

      child.stderr.on('data', (chunk) => {
        stderr += chunk.toString();
      });

      child.on('error', (error) => {
        reject(error);
      });

      child.on('close', (code) => {
        if (pending) processLine(pending);

        if (code !== 0) {
          reject(new Error(
            `${script} exited with code ${code}.\n${stderr || stdout}`
          ));
          return;
        }

        sendProgress({
          type: 'stage-complete',
          status: 'fresh-processing',
          stageIndex,
          stageCount,
          stageName,
          percent: (stageIndex / stageCount) * 100,
          ...progressDetails()
        });

        resolve(stdout);
      });
    });
  };

  try {
    sendProgress({
      type: 'start',
      status: 'fresh-processing',
      stageIndex: 1,
      stageCount,
      stageName: stageNames[0],
      percent: 0,
      ...progressDetails()
    });

    await run('preprocess_wrl.py', [source, staticWrl], 1);
    await run('inventory_wrl.py', [staticWrl, inventory], 2);
    await run('build_hierarchy.py', [inventory, hierarchy], 3);
    await run('build_geometry_catalogue.py', [inventory, catalogue], 4);

    const inventoryData = JSON.parse(
      await fs.readFile(inventory, 'utf8')
    );
    const catalogueData = JSON.parse(
      await fs.readFile(catalogue, 'utf8')
    );

    componentCount = inventoryData.length;
    sharedTotal = Object.keys(catalogueData.geometries || {}).length;
    inlineTotal = inventoryData.filter(
      component =>
        component.geometry_type === 'INLINE' &&
        component.geometry_node_type !== 'HoseSplineFlow2'
    ).length;
    hoseTotal = inventoryData.filter(
      component => component.geometry_node_type === 'HoseSplineFlow2'
    ).length;
    totalExports = sharedTotal + inlineTotal + hoseTotal;

    sendProgress({
      type: 'counts',
      status: 'fresh-processing',
      stageIndex: 5,
      stageCount,
      stageName: stageNames[4],
      percent: (4 / stageCount) * 100,
      ...progressDetails()
    });

    await run('export_shared_geometries.py', [
      staticWrl, catalogue, geometryDir
    ], 5);
    await run('export_inline_geometries.py', [
      staticWrl, inventory, geometryDir
    ], 6);
    await run('export_hose_resources.py', [
      staticWrl, inventory, catalogue, hoseJobDir, hoseDir
    ], 7);
    await run('build_geometry_manifest.py', [
      inventory, catalogue, geometryDir, manifest, hoseDir
    ], 8);

    const requiredFiles = [
      staticWrl,
      inventory,
      hierarchy,
      catalogue,
      manifest
    ];

    for (const file of requiredFiles) {
      const stat = await fs.stat(file);
      if (!stat.isFile() || stat.size === 0) {
        throw new Error(`Required output is missing or empty: ${file}`);
      }
    }

    const builtManifest = JSON.parse(await fs.readFile(manifest, 'utf8'));
    const resources = builtManifest.resources || {};
    const hoseResources = builtManifest.hose_resources || {};

    if (
      (!resources || Object.keys(resources).length === 0) &&
      Object.keys(hoseResources).length === 0
    ) {
      throw new Error('No geometry or hose resources were generated');
    }

    // Validate every generated OBJ before registering the workspace.
    for (const resource of Object.values(resources)) {
      if (!resource || typeof resource.filename !== 'string' ||
          path.isAbsolute(resource.filename)) {
        throw new Error('Invalid geometry resource filename in manifest');
      }

      const objPath = path.resolve(exportsDir, resource.filename);
      const relativePath = path.relative(exportsDir, objPath);

      if (
        relativePath === '..' ||
        relativePath.startsWith(`..${path.sep}`) ||
        path.isAbsolute(relativePath)
      ) {
        throw new Error('Geometry resource path is outside exports');
      }

      const objStat = await fs.stat(objPath);
      if (!objStat.isFile() || objStat.size === 0) {
        throw new Error(`Geometry resource is missing or empty: ${objPath}`);
      }
    }

    // Validate every generated hose resource before registering the workspace.
    for (const [hoseId, resource] of Object.entries(hoseResources)) {
      if (
        !resource ||
        typeof resource.filename !== 'string' ||
        path.isAbsolute(resource.filename)
      ) {
        throw new Error(`Invalid hose resource entry: ${hoseId}`);
      }

      const hosePath = path.resolve(exportsDir, resource.filename);
      const relativePath = path.relative(exportsDir, hosePath);

      if (
        !relativePath ||
        relativePath === '..' ||
        relativePath.startsWith(`..${path.sep}`) ||
        path.isAbsolute(relativePath) ||
        !resource.filename.endsWith('.json')
      ) {
        throw new Error(`Hose resource path is outside exports: ${hoseId}`);
      }

      const hoseStat = await fs.stat(hosePath);
      if (!hoseStat.isFile() || hoseStat.size === 0) {
        throw new Error(`Hose resource is missing or empty: ${hosePath}`);
      }

      const hoseData = JSON.parse(await fs.readFile(hosePath, 'utf8'));
      const isPlaceholder =
        hoseData.status === 'placeholder' &&
        hoseData.reason === 'hose geometry export deferred';
      const hasGeometry =
        Array.isArray(hoseData.sampled_spine) &&
        hoseData.sampled_spine.length > 0;

      if (
        hoseData.format !== 'hose-spline-flow2-v1' ||
        hoseData.component_id !== hoseId ||
        (!isPlaceholder && !hasGeometry)
      ) {
        throw new Error(`Invalid hose resource data: ${hosePath}`);
      }
    }

    // Register the cache only after the complete pipeline is verified.
    const metadata = {
      cacheVersion: 3,
      sourceHash,
      sourcePath: source,
      sourceSize: sourceStat.size,
      sourceMtimeMs: sourceStat.mtimeMs
    };

    await fs.writeFile(
      path.join(workspace, 'workspace.json'),
      JSON.stringify(metadata, null, 2) + '\n'
    );

    activeWorkspaceExports = exportsDir;

    sendProgress({
      type: 'complete',
      status: 'fresh-complete',
      stageIndex: stageCount,
      stageCount,
      stageName: 'WRL processing complete',
      percent: 100,
      ...progressDetails()
    });

    return {
      success: true,
      cached: false,
      source,
      workspace,
      exportsDirectory: exportsDir,
      componentCount: builtManifest.component_count ??
        Object.keys(builtManifest.components || {}).length,
      geometryCount:
        Object.keys(resources).length + Object.keys(hoseResources).length,
      objGeometryCount: Object.keys(resources).length,
      hoseResourceCount: Object.keys(hoseResources).length
    };
  } catch (error) {
    activeWorkspaceExports = null;
    throw new Error(
      `WRL processing failed. Workspace retained for inspection: ${workspace}\n${error.message}`
    );
  }
});

ipcMain.handle('extract-oil-pan', async (_event, sourcePath) => {
  const staticPath = path.join(app.getPath('temp'), 'wrl-component-explorer-static.wrl');
  const objPath = app.isPackaged
    ? path.join(app.getPath('temp'), 'wrl-component-explorer', 'oil_sump_pan.obj')
    : path.join(__dirname, 'exports', 'oil_sump_pan.obj');

  await fs.mkdir(path.dirname(objPath), { recursive: true });

  await execFileAsync('python3', [
    path.join(getBackendDirectory(), 'preprocess_wrl.py'),
    sourcePath,
    staticPath
  ]);

  await execFileAsync('python3', [
    path.join(getBackendDirectory(), 'export_oil_pan.py'),
    staticPath,
    objPath
  ]);

  return await fs.readFile(objPath, 'utf8');
});

// WORKING PARTS DIRECTORY SETTINGS
async function readExplorerSettings() {
  const settingsPath = path.join(app.getPath('userData'), 'settings.json');

  try {
    return JSON.parse(await fs.readFile(settingsPath, 'utf8'));
  } catch (error) {
    if (error.code === 'ENOENT') return {};
    throw error;
  }
}

ipcMain.handle('get-working-directory', async () => {
  const settings = await readExplorerSettings();
  return settings.workingDirectory || null;
});

ipcMain.handle('select-working-directory', async () => {
  const settings = await readExplorerSettings();

  const options = {
    title: 'Select Working Parts Directory',
    properties: ['openDirectory', 'createDirectory']
  };

  if (settings.workingDirectory) {
    options.defaultPath = settings.workingDirectory;
  }

  const result = await dialog.showOpenDialog(mainWindow, options);

  if (result.canceled || !result.filePaths.length) return null;

  const selectedPath = result.filePaths[0];
  const stat = await fs.stat(selectedPath);

  if (!stat.isDirectory()) {
    throw new Error('The selected location is not a directory');
  }

  settings.workingDirectory = selectedPath;

  const settingsPath = path.join(app.getPath('userData'), 'settings.json');
  await fs.mkdir(path.dirname(settingsPath), { recursive: true });
  await fs.writeFile(settingsPath, JSON.stringify(settings, null, 2), 'utf8');

  return selectedPath;
});

app.whenReady().then(() => {
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
