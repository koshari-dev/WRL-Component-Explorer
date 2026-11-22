const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('wrlExplorer', {
  selectWrlFile: () => ipcRenderer.invoke('select-wrl'),
  loadTestObj: () => ipcRenderer.invoke('load-test-obj'),
  extractOilPan: (sourcePath) => ipcRenderer.invoke('extract-oil-pan', sourcePath),
  loadGeometryCatalogue: () => ipcRenderer.invoke('load-geometry-catalogue'),
  loadComponentHierarchy: () => ipcRenderer.invoke('load-component-hierarchy'),
  loadGeometryManifest: () => ipcRenderer.invoke('load-geometry-manifest'),
  loadSharedGeometry: (geometryId) => ipcRenderer.invoke('load-shared-geometry', geometryId),
  loadGeometryResource: (geometryId) => ipcRenderer.invoke('load-geometry-resource', geometryId),
});
