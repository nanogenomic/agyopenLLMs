"use strict";

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("swarmDesktop", {
  callTool: (name, args = {}) => ipcRenderer.invoke("mcp:call-tool", name, args),
  httpGet: (path) => ipcRenderer.invoke("http:get", path),
  subscribeStream: (jobId) => ipcRenderer.invoke("stream:subscribe", jobId),
  unsubscribeStream: (jobId) => ipcRenderer.invoke("stream:unsubscribe", jobId),
  onStreamDelta: (callback) => {
    if (typeof callback !== "function") return () => {};
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on("stream-delta", handler);
    return () => ipcRenderer.removeListener("stream-delta", handler);
  },
  onJobStatus: (callback) => {
    if (typeof callback !== "function") return () => {};
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on("job-status", handler);
    return () => ipcRenderer.removeListener("job-status", handler);
  },
  setConnectionMode: (mode, remoteUrl) => ipcRenderer.invoke("app:set-connection-mode", mode, remoteUrl),
  setTopologyPreset: (preset) => ipcRenderer.invoke("app:set-preset", preset),
  getConfig: () => ipcRenderer.invoke("app:get-config"),
  notify: (title, body) => ipcRenderer.invoke("app:notify", title, body),
  openExternal: (url) => ipcRenderer.invoke("app:open-external", url),
  openTmux: (sessionName) => ipcRenderer.invoke("tmux:open", sessionName),
  runExternalHandoff: (req) => ipcRenderer.invoke("handoff:run", req),
  listHandoffs: () => ipcRenderer.invoke("handoff:list"),
  cancelHandoff: (jobId) => ipcRenderer.invoke("handoff:cancel", jobId),
  getSecretNames: () => ipcRenderer.invoke("handoff:secret-names"),
});
