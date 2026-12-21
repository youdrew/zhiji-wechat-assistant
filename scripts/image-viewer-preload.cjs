"use strict";
// Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0
// Added 2026-12-14: the image viewer's only bridge. It starts or abandons a drag of the image this window
// already shows; the main process knows which image that is, so nothing is passed from the page.
const { contextBridge, ipcRenderer } = require("electron");
const topFrame = () => window.top === window;
contextBridge.exposeInMainWorld("imageViewerHost", Object.freeze({
  startDrag() { if (topFrame()) ipcRenderer.send("image-viewer:drag"); },
  releaseDrag() { if (topFrame()) ipcRenderer.send("image-viewer:release"); },
}));
