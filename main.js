import { app, BrowserWindow, dialog, ipcMain } from 'electron';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs/promises';

import { execFile } from "node:child_process";
import { promisify } from "node:util";
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const execFileAsync = promisify(execFile);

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

  win.loadFile(path.join(__dirname, 'frontend', 'index.html'));
}

ipcMain.handle('select-wrl', async () => {
  const result = await dialog.showOpenDialog({
    title: 'Open Cortona3D WRL file',
    properties: ['openFile'],
    filters: [
      { name: 'VRML files', extensions: ['wrl', 'wrz'] },
      { name: 'All files', extensions: ['*'] }
    ]
  });

  if (result.canceled || !result.filePaths.length) return null;

  const filePath = result.filePaths[0];
  const stat = await fs.stat(filePath);

  return {
    name: path.basename(filePath),
    path: filePath,
    size: stat.size
  };
});
ipcMain.handle('load-test-obj', async () => {
  return await fs.readFile(path.join(__dirname, 'exports', 'oil_sump_pan.obj'), 'utf8');
});
ipcMain.handle('load-geometry-catalogue', async () => {
  return await fs.readFile(
    path.join(__dirname, 'exports', 'geometry_catalogue.json'),
    'utf8'
  );
});

ipcMain.handle('load-component-hierarchy', async () => {
  return await fs.readFile(
    path.join(__dirname, 'exports', 'component_hierarchy.json'),
    'utf8'
  );
});

ipcMain.handle('load-geometry-manifest', async () => {
  return await fs.readFile(
    path.join(__dirname, 'exports', 'geometry_manifest.json'),
    'utf8'
  );
});

ipcMain.handle('load-shared-geometry', async (_event, geometryId) => {
  if (typeof geometryId !== 'string' || !/^_[A-Za-z0-9_]+$/.test(geometryId)) {
    throw new Error('Invalid geometry ID');
  }

  const objPath = path.join(
    __dirname,
    'exports',
    'geometries',
    `${geometryId}.obj`
  );

  return await fs.readFile(objPath, 'utf8');
});
ipcMain.handle('load-geometry-resource', async (_event, geometryId) => {
  if (typeof geometryId !== 'string' || !geometryId.trim()) {
    throw new Error('Invalid geometry ID');
  }

  const exportsDir = path.resolve(__dirname, 'exports');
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

ipcMain.handle('extract-oil-pan', async (_event, sourcePath) => {
  const staticPath = path.join(app.getPath('temp'), 'wrl-component-explorer-static.wrl');
  const objPath = path.join(__dirname, 'exports', 'oil_sump_pan.obj');

  await execFileAsync('python3', [
    path.join(__dirname, 'backend', 'preprocess_wrl.py'),
    sourcePath,
    staticPath
  ]);

  await execFileAsync('python3', [
    path.join(__dirname, 'backend', 'export_oil_pan.py'),
    staticPath,
    objPath
  ]);

  return await fs.readFile(objPath, 'utf8');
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
