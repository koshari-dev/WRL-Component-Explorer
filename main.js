import { app, BrowserWindow, dialog, ipcMain } from 'electron';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs/promises';
import { createReadStream, createWriteStream } from 'node:fs';
import { pipeline } from 'node:stream/promises';

import { execFile, spawn } from "node:child_process";
import { promisify } from "node:util";
import { createHash } from 'node:crypto';
import { deflateRawSync } from 'node:zlib';
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const execFileAsync = promisify(execFile);

function getBackendDirectory() {
  return app.isPackaged
    ? path.join(process.resourcesPath, 'backend')
    : path.join(__dirname, 'backend');
}

function getPythonExecutable() {
  if (app.isPackaged && process.platform === 'win32') {
    return path.join(process.resourcesPath, 'python', 'python.exe');
  }
  if (process.platform === 'win32') return 'python';
  return app.isPackaged ? '/usr/bin/python3' : 'python3';
}

async function runGrennyCache(args, libraryRoot) {
  if (!libraryRoot) {
    throw new Error('Grenny Workbench is optional and has not been configured.');
  }

  const script = path.join(getBackendDirectory(), 'grenny_cache.py');
  const { stdout } = await execFileAsync(
    getPythonExecutable(),
    [script, ...args, '--library-root', libraryRoot],
    { maxBuffer: 5 * 1024 * 1024 }
  );

  const result = JSON.parse(stdout);
  if (!result.ok) throw new Error(result.error || 'Grenny cache operation failed');
  return result;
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
    defaultPath: lastWrlDirectory ||
      (await readExplorerSettings()).sourceDirectory ||
      undefined,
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




async function copyDirectoryContents(sourceDir, destinationDir) {
  const entries = await fs.readdir(sourceDir, { withFileTypes: true });

  for (const entry of entries) {
    const source = path.join(sourceDir, entry.name);
    const destination = path.join(destinationDir, entry.name);

    if (entry.isDirectory()) {
      await fs.mkdir(destination);
      await copyDirectoryContents(source, destination);
    } else if (entry.isFile()) {
      await pipeline(
        createReadStream(source),
        createWriteStream(destination, { flags: 'wx' })
      );
    } else {
      throw new Error(`Unsupported filesystem entry during publication: ${source}`);
    }
  }
}


async function validatePublishedScene(exportsDir) {
  const root = path.resolve(exportsDir);

  for (const name of [
    'component_hierarchy.json',
    'geometry_catalogue.json',
    'geometry_manifest.json'
  ]) {
    await fs.access(path.join(root, name));
  }

  const manifest = JSON.parse(
    await fs.readFile(path.join(root, 'geometry_manifest.json'), 'utf8')
  );

  if (!manifest.resources || typeof manifest.resources !== 'object' ||
      Array.isArray(manifest.resources)) {
    throw new Error('Invalid geometry resources manifest');
  }

  const resolveResource = (filename, expectedDirectory, extension) => {
    if (typeof filename !== 'string') {
      throw new Error('Resource filename is missing or invalid');
    }

    const relative = filename.split(/[\\/]/);

    if (
      path.isAbsolute(filename) ||
      relative.length !== 2 ||
      relative[0] !== expectedDirectory ||
      relative[1] === '.' ||
      relative[1] === '..' ||
      !relative[1].endsWith(extension)
    ) {
      throw new Error(`Unsafe resource filename: ${filename}`);
    }

    const resolved = path.resolve(root, filename);
    const fromRoot = path.relative(root, resolved);

    if (
      !fromRoot ||
      fromRoot.startsWith('..') ||
      path.isAbsolute(fromRoot)
    ) {
      throw new Error(`Resource path escapes publication: ${filename}`);
    }

    return resolved;
  };

  for (const [id, resource] of Object.entries(manifest.resources)) {
    if (!resource || typeof resource !== 'object') {
      throw new Error(`Invalid geometry resource: ${id}`);
    }

    const filename = resolveResource(
      resource.filename,
      'geometries',
      '.obj'
    );

    const stat = await fs.stat(filename);
    if (!stat.isFile()) {
      throw new Error(`Geometry resource is not a file: ${filename}`);
    }
  }

  const hoseResources = manifest.hose_resources || {};

  if (
    typeof hoseResources !== 'object' ||
    Array.isArray(hoseResources)
  ) {
    throw new Error('Invalid hose resources manifest');
  }

  for (const [id, resource] of Object.entries(hoseResources)) {
    if (
      !resource ||
      typeof resource !== 'object' ||
      resource.node_type !== 'HoseSplineFlow2' ||
      typeof resource.component_id !== 'string' ||
      !resource.component_id
    ) {
      throw new Error(`Invalid hose resource entry: ${id}`);
    }

    const filename = resolveResource(
      resource.filename,
      'hose_resources',
      '.json'
    );

    const stat = await fs.stat(filename);
    if (!stat.isFile()) {
      throw new Error(`Hose resource is not a file: ${filename}`);
    }

    const data = JSON.parse(await fs.readFile(filename, 'utf8'));

    const isPlaceholder =
      data.status === 'placeholder' &&
      data.reason === 'hose geometry export deferred';

    const hasGeometry =
      Array.isArray(data.sampled_spine) &&
      data.sampled_spine.length > 0;

    if (
      data.format !== 'hose-spline-flow2-v1' ||
      data.component_id !== resource.component_id ||
      !(isPlaceholder || hasGeometry)
    ) {
      throw new Error(`Invalid hose resource contents: ${filename}`);
    }
  }

  if (
    !manifest.components ||
    typeof manifest.components !== 'object' ||
    Array.isArray(manifest.components)
  ) {
    throw new Error('Invalid component geometry manifest');
  }

  for (const [def, component] of Object.entries(manifest.components)) {
    if (!component || typeof component !== 'object') {
      throw new Error(`Invalid component manifest entry: ${def}`);
    }

    if (component.geometry_id == null) {
      if (component.geometry_type != null) {
        throw new Error(
          `Component ${def} declares geometry type ${component.geometry_type} but has no geometry mapping`
        );
      }
      continue;
    }

    const resource = manifest.resources[component.geometry_id];

    if (!resource) {
      throw new Error(
        `Component ${def} references missing geometry resource: ${component.geometry_id}`
      );
    }

    if (
      typeof component.filename !== 'string' ||
      component.filename !== resource.filename
    ) {
      throw new Error(
        `Component ${def} has an invalid geometry filename mapping`
      );
    }
  }

  return true;
}


async function publishSceneExports(
  exportsDir,
  outputRoot,
  safeName,
  sourceHash,
  source,
  sourceStat
) {
  const publicationName = `${safeName}-${sourceHash.slice(0, 12)}`;
  const publicationDir = path.join(outputRoot, publicationName);
  const markerPath = path.join(publicationDir, 'publication.json');

  // Reuse a valid publication; preserve invalid matching publications.
  try {
    const marker = JSON.parse(await fs.readFile(markerPath, 'utf8'));

    if (
      marker.sourceHash !== sourceHash ||
      marker.sourceSize !== sourceStat.size
    ) {
      throw new Error(
        `An existing publication conflicts with this source: ${publicationDir}`
      );
    }

    try {
      await validatePublishedScene(publicationDir);
      return publicationDir;
    } catch (validationError) {
      const backupDir = `${publicationDir}.invalid-${Date.now()}`;
      await fs.rename(publicationDir, backupDir);
      console.warn(
        `Preserved invalid publication at ${backupDir}: ${validationError.message}`
      );
    }
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }

  // Never merge with or overwrite an existing directory.
  try {
    await fs.access(publicationDir);
    throw new Error(
      `Output already exists without a matching publication record: ${publicationDir}`
    );
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }

  const stagingDir = path.join(
    outputRoot,
    `.publishing-${publicationName}-${process.pid}-${Date.now()}`
  );

  try {
    await fs.mkdir(stagingDir);

    await copyDirectoryContents(exportsDir, stagingDir);

    await validatePublishedScene(stagingDir);

    const publication = {
      format: 'wrl-component-explorer-publication-v1',
      sourceHash,
      sourcePath: source,
      sourceSize: sourceStat.size,
      publishedAt: new Date().toISOString()
    };

    await fs.writeFile(
      path.join(stagingDir, 'publication.json'),
      JSON.stringify(publication, null, 2) + '\n',
      { flag: 'wx' }
    );

    await fs.rename(stagingDir, publicationDir);
    return publicationDir;
  } catch (error) {
    try {
      await fs.rm(stagingDir, { recursive: true, force: true });
    } catch {}
    throw new Error(
      `Could not publish scene to ${publicationDir}: ${error.message}`
    );
  }
}

// GRENNY WORKBENCH — OPTIONAL, READ-ONLY LIBRARY
async function getGrennyLibraryRoot() {
  const settings = await readExplorerSettings();
  if (!settings.grennyLibraryRoot) {
    throw new Error('Grenny Workbench is not configured. Select its library folder in Folder Setup to use this optional feature.');
  }
  return settings.grennyLibraryRoot;
}

ipcMain.handle('grenny-publications', async () => {
  const root = await getGrennyLibraryRoot();
  return (await runGrennyCache(['publications'], root)).publications;
});

ipcMain.handle('grenny-files', async (_event, options = {}) => {
  const root = await getGrennyLibraryRoot();
  const args = ['files', '--limit', '200'];

  if (options.folder) args.push('--folder', String(options.folder));
  if (options.search) args.push('--search', String(options.search));
  if (Number.isInteger(options.offset) && options.offset > 0) {
    args.push('--offset', String(options.offset));
  }

  return (await runGrennyCache(args, root)).files;
});

ipcMain.handle('grenny-stage-file', async (_event, selection) => {
  if (!selection || typeof selection.folder !== 'string' ||
      typeof selection.name !== 'string' ||
      typeof selection.last_modified !== 'string') {
    throw new Error('Invalid Grenny cache selection');
  }

  const settings = await readExplorerSettings();
  const validation = await validateExplorerSettings();

  if (!validation.valid) {
    throw new Error(
      'Folder setup is incomplete or invalid:\n' +
      validation.errors.join('\n')
    );
  }

  const libraryRoot = await getGrennyLibraryRoot();

  const result = await runGrennyCache([
    'stage',
    '--folder', selection.folder,
    '--name', selection.name,
    '--last-modified', selection.last_modified,
    '--destination-root', settings.workingDirectory
  ], libraryRoot);

  return result.staged;
});

ipcMain.handle('process-wrl', async (event, sourcePath, sourceOrigin = 'local') => {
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
  const workingRoot = path.resolve(settings.workingDirectory);
  const outputRoot = path.resolve(settings.outputDirectory);

  if (sourceOrigin === 'grenny') {
    const validation = await validateExplorerSettings();
    if (!validation.valid) {
      throw new Error(
        'Folder setup is incomplete or invalid:\n' +
        validation.errors.join('\n')
      );
    }

    const importRoot = path.resolve(workingRoot, 'Grenny Imports');
    const realImportRoot = await fs.realpath(importRoot);
    const realSource = await fs.realpath(source);

    if (!pathIsWithin(realImportRoot, realSource)) {
      throw new Error('Grenny source is outside the staged import folder');
    }
  } else if (sourceOrigin === 'local') {
    const validation = await validateExplorerSettings(source);
    if (!validation.valid) {
      throw new Error(
        'Folder setup is incomplete or invalid:\n' +
        validation.errors.join('\n')
      );
    }
  } else {
    throw new Error('Unknown WRL source type');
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
        metadata.cacheVersion !== 4 ||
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

      let publishedExports;
      try {
        publishedExports = await publishSceneExports(
          exportsDir,
          outputRoot,
          safeName,
          sourceHash,
          source,
          sourceStat
        );
      } catch (error) {
        error.publicationFailure = true;
        throw error;
      }

      activeWorkspaceExports = publishedExports;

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
        exportsDirectory: publishedExports,
        workspaceExportsDirectory: exportsDir,
        componentCount: manifest.component_count ??
          Object.keys(manifest.components || {}).length,
        geometryCount:
          Object.keys(resources).length + Object.keys(hoseResources).length,
        objGeometryCount: Object.keys(resources).length,
        hoseResourceCount: Object.keys(hoseResources).length
      };
    } catch (error) {
      if (error.publicationFailure) throw error;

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

  const python = getPythonExecutable();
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

    // Cross-source topic metadata reuse.
    // Reuse only when both topic identity and preprocessed content match.
    const topicMatch = path.basename(source).match(/(TOPIC_\d+)/i);
    const topicId = topicMatch ? topicMatch[1].toUpperCase() : null;

    const preprocessedHash = createHash('sha256')
      .update(await fs.readFile(staticWrl))
      .digest('hex');

    let reusedTopicMetadata = false;

    if (topicId) {
      const topicCandidates = await fs.readdir(workingRoot, {
        withFileTypes: true
      });

      for (const entry of topicCandidates) {
        if (!entry.isDirectory() || entry.name === path.basename(workspace)) {
          continue;
        }

        const candidateWorkspace = path.join(workingRoot, entry.name);
        const candidateExports = path.join(candidateWorkspace, 'exports');

        try {
          const candidateInfo = JSON.parse(await fs.readFile(
            path.join(candidateWorkspace, 'workspace.json'), 'utf8'
          ));

          const candidateSource = candidateInfo.sourcePath;
          if (typeof candidateSource !== 'string') continue;

          const candidateTopicMatch =
            path.basename(candidateSource).match(/(TOPIC_\d+)/i);
          const candidateTopicId = candidateInfo.topicId ||
            (candidateTopicMatch
              ? candidateTopicMatch[1].toUpperCase()
              : null);

          if (candidateTopicId !== topicId) continue;

          const candidateStaticName =
            `${path.basename(candidateSource, path.extname(candidateSource))}.static.wrl`;
          const candidateStatic = path.join(
            candidateWorkspace, candidateStaticName
          );

          const candidateHash = createHash('sha256')
            .update(await fs.readFile(candidateStatic))
            .digest('hex');

          if (candidateHash !== preprocessedHash) continue;

          const metadataFiles = [
            'component_inventory.json',
            'component_hierarchy.json',
            'geometry_catalogue.json'
          ];

          // Confirm all three files are present and valid JSON before reuse.
          for (const filename of metadataFiles) {
            const data = await fs.readFile(
              path.join(candidateExports, filename), 'utf8'
            );
            JSON.parse(data);
          }

          for (const filename of metadataFiles) {
            await fs.copyFile(
              path.join(candidateExports, filename),
              path.join(exportsDir, filename)
            );
          }

          reusedTopicMetadata = true;
          console.log(
            `Reused metadata for ${topicId} from ${candidateWorkspace}`
          );
          break;
        } catch {
          // Ignore incomplete or unreadable candidate workspaces.
        }
      }
    }

    if (reusedTopicMetadata) {
      for (const stageIndex of [2, 3, 4]) {
        sendProgress({
          type: 'stage-complete',
          status: 'metadata-cache-hit',
          stageIndex,
          stageCount,
          stageName: stageNames[stageIndex - 1],
          percent: (stageIndex / stageCount) * 100,
          ...progressDetails()
        });
      }
    } else {
      await run('inventory_wrl.py', [staticWrl, inventory], 2);
      await run('build_hierarchy.py', [inventory, hierarchy], 3);
      await run('build_geometry_catalogue.py', [inventory, catalogue], 4);
    }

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
      cacheVersion: 4,
      sourceHash,
      sourcePath: source,
      sourceSize: sourceStat.size,
      sourceMtimeMs: sourceStat.mtimeMs,
      topicId,
      preprocessedHash
    };

    await fs.writeFile(
      path.join(workspace, 'workspace.json'),
      JSON.stringify(metadata, null, 2) + '\n'
    );

    const publishedExports = await publishSceneExports(
      exportsDir,
      outputRoot,
      safeName,
      sourceHash,
      source,
      sourceStat
    );

    activeWorkspaceExports = publishedExports;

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
      exportsDirectory: publishedExports,
      workspaceExportsDirectory: exportsDir,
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

  await execFileAsync(getPythonExecutable(), [
    path.join(getBackendDirectory(), 'preprocess_wrl.py'),
    sourcePath,
    staticPath
  ]);

  await execFileAsync(getPythonExecutable(), [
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


async function saveExplorerSettings(settings) {
  const settingsPath = path.join(app.getPath('userData'), 'settings.json');
  await fs.mkdir(path.dirname(settingsPath), { recursive: true });
  await fs.writeFile(settingsPath, JSON.stringify(settings, null, 2), 'utf8');
}


function pathIsWithin(parent, child) {
  const relative = path.relative(parent, child);
  return relative === '' ||
    (!relative.startsWith('..') && !path.isAbsolute(relative));
}

async function checkDirectoryWritable(directory, label) {
  const probe = path.join(
    directory,
    `.wrl-explorer-write-test-${process.pid}-${Date.now()}`
  );

  try {
    await fs.writeFile(probe, 'test', { flag: 'wx' });
    await fs.unlink(probe);
  } catch (error) {
    try { await fs.unlink(probe); } catch {}
    throw new Error(`${label} is not writable: ${error.message}`);
  }
}

async function validateExplorerSettings(sourceFile = null) {
  const settings = await readExplorerSettings();
  const errors = [];
  const required = [
    ['sourceDirectory', 'Source assets (topics)'],
    ['workingDirectory', 'Local processing workspace'],
    ['outputDirectory', 'Persistent scene output (meta)']
  ];

  for (const [key, label] of required) {
    if (!settings[key]) errors.push(`${label} folder has not been selected.`);
  }

  if (errors.length) return { valid: false, errors };

  const directories = {};

  for (const [key, label] of required) {
    try {
      const resolved = path.resolve(settings[key]);
      const stat = await fs.stat(resolved);

      if (!stat.isDirectory()) {
        errors.push(`${label} is not a directory.`);
        continue;
      }

      directories[key] = resolved;
    } catch (error) {
      errors.push(`${label} cannot be accessed: ${error.message}`);
    }
  }

  if (errors.length) return { valid: false, errors };

  const { sourceDirectory, workingDirectory, outputDirectory } = directories;

  try {
    await fs.readdir(sourceDirectory);
  } catch (error) {
    errors.push(`Source assets folder cannot be read: ${error.message}`);
  }

  if (sourceFile) {
    const resolvedSource = path.resolve(sourceFile);
    if (!pathIsWithin(sourceDirectory, resolvedSource)) {
      errors.push('The selected WRL file is outside the configured topics folder.');
    }
  }

  if (workingDirectory.includes('/gvfs/') ||
      workingDirectory.startsWith('/run/user/') &&
      workingDirectory.includes('smb-share:')) {
    errors.push('The processing workspace must be on local storage, not a GVFS/SMB mount.');
  } else {
    try {
      await checkDirectoryWritable(workingDirectory, 'Processing workspace');
    } catch (error) {
      errors.push(error.message);
    }
  }

  try {
    await checkDirectoryWritable(outputDirectory, 'Persistent scene output');
  } catch (error) {
    errors.push(error.message);
  }

  const keys = Object.keys(directories);
  for (let i = 0; i < keys.length; i++) {
    for (let j = i + 1; j < keys.length; j++) {
      const a = directories[keys[i]];
      const b = directories[keys[j]];

      if (pathIsWithin(a, b) || pathIsWithin(b, a)) {
        errors.push('Source, workspace and output folders must be separate and must not contain one another.');
      }
    }
  }

  return { valid: errors.length === 0, errors };
}

const EXPLORER_DIRECTORY_SETTINGS = {
  sourceDirectory: {
    title: 'Select Workshop Source Assets (topics)'
  },
  workingDirectory: {
    title: 'Select Local Processing Workspace'
  },
  outputDirectory: {
    title: 'Select Persistent Generated Scene Output (meta)'
  }
};

async function selectGrennyLibraryDirectory() {
  const settings = await readExplorerSettings();
  const options = {
    title: 'Select Grenny Workbench Library Root (contains wbfiles and wbcache)',
    properties: ['openDirectory']
  };

  if (settings.grennyLibraryRoot) {
    options.defaultPath = settings.grennyLibraryRoot;
  }

  const result = await dialog.showOpenDialog(mainWindow, options);
  if (result.canceled || !result.filePaths.length) return null;

  const selectedPath = path.resolve(result.filePaths[0]);

  // Validate the library before persisting it.
  await runGrennyCache(['publications'], selectedPath);

  settings.grennyLibraryRoot = selectedPath;
  await saveExplorerSettings(settings);
  return selectedPath;
}

async function selectExplorerDirectory(settingKey) {
  const definition = EXPLORER_DIRECTORY_SETTINGS[settingKey];

  if (!definition) {
    throw new Error('Invalid folder setting');
  }

  const settings = await readExplorerSettings();
  const options = {
    title: definition.title,
    properties: ['openDirectory', 'createDirectory']
  };

  if (settings[settingKey]) {
    options.defaultPath = settings[settingKey];
  }

  const result = await dialog.showOpenDialog(mainWindow, options);

  if (result.canceled || !result.filePaths.length) return null;

  const selectedPath = path.resolve(result.filePaths[0]);
  const stat = await fs.stat(selectedPath);

  if (!stat.isDirectory()) {
    throw new Error('The selected location is not a directory');
  }

  settings[settingKey] = selectedPath;
  await saveExplorerSettings(settings);

  return selectedPath;
}

ipcMain.handle('validate-explorer-settings', async () => {
  return validateExplorerSettings();
});

ipcMain.handle('get-explorer-settings', async () => {
  const settings = await readExplorerSettings();

  return {
    sourceDirectory: settings.sourceDirectory || null,
    workingDirectory: settings.workingDirectory || null,
    outputDirectory: settings.outputDirectory || null,
    grennyLibraryRoot: settings.grennyLibraryRoot || null
  };
});

ipcMain.handle('select-explorer-directory', async (_event, settingKey) => {
  return selectExplorerDirectory(settingKey);
});

ipcMain.handle('select-grenny-library', async () => {
  return selectGrennyLibraryDirectory();
});

// Retain the existing handlers until the new setup interface replaces them.
ipcMain.handle('get-working-directory', async () => {
  const settings = await readExplorerSettings();
  return settings.workingDirectory || null;
});

ipcMain.handle('select-working-directory', async () => {
  return selectExplorerDirectory('workingDirectory');
});


function crc32(buffer) {
  let crc = 0xffffffff;

  for (const byte of buffer) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) {
      crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
    }
  }

  return (crc ^ 0xffffffff) >>> 0;
}

function createZipArchive(entries) {
  const localParts = [];
  const centralParts = [];
  let offset = 0;

  const now = new Date();
  const dosTime =
    (now.getHours() << 11) |
    (now.getMinutes() << 5) |
    Math.floor(now.getSeconds() / 2);
  const dosDate =
    ((Math.max(1980, now.getFullYear()) - 1980) << 9) |
    ((now.getMonth() + 1) << 5) |
    now.getDate();

  for (const entry of entries) {
    const name = Buffer.from(entry.name, 'utf8');
    const data = Buffer.isBuffer(entry.data)
      ? entry.data
      : Buffer.from(entry.data, 'utf8');
    const compressed = deflateRawSync(data);
    const checksum = crc32(data);

    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0x0800, 6);
    local.writeUInt16LE(8, 8);
    local.writeUInt16LE(dosTime, 10);
    local.writeUInt16LE(dosDate, 12);
    local.writeUInt32LE(checksum, 14);
    local.writeUInt32LE(compressed.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(name.length, 26);
    local.writeUInt16LE(0, 28);

    localParts.push(local, name, compressed);

    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0x0800, 8);
    central.writeUInt16LE(8, 10);
    central.writeUInt16LE(dosTime, 12);
    central.writeUInt16LE(dosDate, 14);
    central.writeUInt32LE(checksum, 16);
    central.writeUInt32LE(compressed.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(name.length, 28);
    central.writeUInt16LE(0, 30);
    central.writeUInt16LE(0, 32);
    central.writeUInt16LE(0, 34);
    central.writeUInt16LE(0, 36);
    central.writeUInt32LE(0, 38);
    central.writeUInt32LE(offset, 42);

    centralParts.push(central, name);
    offset += local.length + name.length + compressed.length;
  }

  const centralDirectory = Buffer.concat(centralParts);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(0, 4);
  end.writeUInt16LE(0, 6);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(centralDirectory.length, 12);
  end.writeUInt32LE(offset, 16);
  end.writeUInt16LE(0, 20);

  return Buffer.concat([...localParts, centralDirectory, end]);
}

ipcMain.handle('save-visible-obj-zip', async (_event, payload) => {
  if (
    !payload ||
    !Array.isArray(payload.files) ||
    payload.files.length === 0 ||
    payload.files.length > 10000 ||
    !payload.manifest ||
    typeof payload.manifest !== 'object'
  ) {
    throw new Error('Invalid OBJ ZIP export data');
  }

  const entries = [];
  const names = new Set();

  for (const file of payload.files) {
    if (
      !file ||
      typeof file.filename !== 'string' ||
      typeof file.content !== 'string'
    ) {
      throw new Error('Invalid OBJ export entry');
    }

    const filename = path.basename(file.filename);
    if (
      !filename.toLowerCase().endsWith('.obj') ||
      filename !== file.filename ||
      names.has(filename.toLowerCase())
    ) {
      throw new Error(`Invalid or duplicate OBJ filename: ${file.filename}`);
    }

    names.add(filename.toLowerCase());
    entries.push({ name: filename, data: file.content });
  }

  entries.push({
    name: 'export_manifest.json',
    data: JSON.stringify(payload.manifest, null, 2)
  });

  const result = await dialog.showSaveDialog(mainWindow, {
    title: 'Export Visible Component Objects',
    defaultPath: 'visible_components.zip',
    filters: [{ name: 'ZIP archive', extensions: ['zip'] }]
  });

  if (result.canceled || !result.filePath) {
    return { saved: false };
  }

  const archive = createZipArchive(entries);
  await fs.writeFile(result.filePath, archive);

  return {
    saved: true,
    path: result.filePath,
    fileCount: payload.files.length,
    archiveBytes: archive.length
  };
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
