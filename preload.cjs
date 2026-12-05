const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('wrlExplorer', {
  selectWrlFile: () => ipcRenderer.invoke('select-wrl'),
  getWorkingDirectory: () => ipcRenderer.invoke('get-working-directory'),
  selectWorkingDirectory: () => ipcRenderer.invoke('select-working-directory'),
  getExplorerSettings: () => ipcRenderer.invoke('get-explorer-settings'),
  validateExplorerSettings: () => ipcRenderer.invoke('validate-explorer-settings'),
  selectExplorerDirectory: (settingKey) => ipcRenderer.invoke('select-explorer-directory', settingKey),
  loadTestObj: () => ipcRenderer.invoke('load-test-obj'),
  extractOilPan: (sourcePath) => ipcRenderer.invoke('extract-oil-pan', sourcePath),
  processWrl: (sourcePath) => ipcRenderer.invoke('process-wrl', sourcePath),
  onWrlProgress: (callback) => {
    const listener = (_event, data) => callback(data);
    ipcRenderer.on('wrl-progress', listener);
    return () => ipcRenderer.removeListener('wrl-progress', listener);
  },
  loadGeometryCatalogue: () => ipcRenderer.invoke('load-geometry-catalogue'),
  loadComponentHierarchy: () => ipcRenderer.invoke('load-component-hierarchy'),
  loadGeometryManifest: () => ipcRenderer.invoke('load-geometry-manifest'),
  loadSharedGeometry: (geometryId) => ipcRenderer.invoke('load-shared-geometry', geometryId),
  loadGeometryResource: (geometryId) => ipcRenderer.invoke('load-geometry-resource', geometryId),
  loadHoseResource: (hoseId) => ipcRenderer.invoke('load-hose-resource', hoseId),
  saveVisibleObjZip: (payload) => ipcRenderer.invoke('save-visible-obj-zip', payload),
});
