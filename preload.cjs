const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('wrlExplorer', {
  selectWrlFile: () => ipcRenderer.invoke('select-wrl'),
  loadTestObj: () => ipcRenderer.invoke('load-test-obj'),
  extractOilPan: (sourcePath) => ipcRenderer.invoke('extract-oil-pan', sourcePath),
  loadGeometryCatalogue: () => ipcRenderer.invoke('load-geometry-catalogue'),
  loadSharedGeometry: (geometryId) => ipcRenderer.invoke('load-shared-geometry', geometryId),
});
