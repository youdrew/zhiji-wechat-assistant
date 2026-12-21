"use strict";
// Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0
// Added 2026-12-14: drag a chat image out of the app (into WeChat, Explorer, a document) like WeChat does.
// Pages never see a path: the main process reads the scoped original through the same local media endpoint
// the viewer uses (it re-checks account, conversation and message identity), writes it to a private temp
// folder and hands the OS a real file. Dropped files stay a day because targets such as WeChat's composer
// read them only when the message is sent.
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

const MAX_BYTES = 64 * 1024 * 1024;
const KEEP_MS = 24 * 60 * 60 * 1000;
const FETCH_MS = 15000;
const CACHE_LIMIT = 24;
const TYPES = Object.freeze({ "image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp", "image/bmp": "bmp" });

function sniff(bytes) {
  if (bytes.length >= 3 && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return "jpg";
  if (bytes.length >= 8 && bytes.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))) return "png";
  if (bytes.length >= 6 && /^GIF8[79]a$/u.test(bytes.subarray(0, 6).toString("latin1"))) return "gif";
  if (bytes.length >= 12 && bytes.subarray(0, 4).toString("latin1") === "RIFF" && bytes.subarray(8, 12).toString("latin1") === "WEBP") return "webp";
  if (bytes.length >= 2 && bytes[0] === 0x42 && bytes[1] === 0x4d) return "bmp";
  return null;
}

function createImageTransfer({ clientUrl, nativeImage, fallbackIcon, fetchImpl = fetch,
  tempRoot = path.join(os.tmpdir(), "kyf-image-drag"), now = Date.now }) {
  const prepared = new Map();
  const pending = new WeakMap();

  function sweep() {
    let names = [];
    try { names = fs.readdirSync(tempRoot); } catch { return; }
    for (const name of names) {
      if (!/^图片_[a-f0-9]{12}\.(?:png|jpg|gif|webp|bmp)$/u.test(name)) continue;
      const file = path.join(tempRoot, name);
      try { if (now() - fs.statSync(file).mtimeMs > KEEP_MS) fs.rmSync(file, { force: true }); } catch { /* best effort */ }
    }
  }

  async function original(scope) {
    const target = new URL("/api/media", clientUrl);
    target.search = new URLSearchParams({ ...scope, variant: "original" }).toString();
    const response = await fetchImpl(target.href, { signal: AbortSignal.timeout(FETCH_MS), redirect: "error" });
    if (!response.ok) throw new Error(`media ${response.status}`);
    const length = Number(response.headers.get("content-length"));
    if (Number.isFinite(length) && length > MAX_BYTES) throw new Error("media too large");
    const bytes = Buffer.from(await response.arrayBuffer());
    if (!bytes.length || bytes.length > MAX_BYTES) throw new Error("media size");
    const declared = TYPES[String(response.headers.get("content-type") || "").split(";")[0].trim().toLowerCase()];
    const extension = sniff(bytes) || declared;
    if (!extension) throw new Error("not an image");
    return { bytes, extension };
  }

  function icon(bytes) {
    let image = nativeImage.createFromBuffer(bytes);
    if (image.isEmpty()) image = nativeImage.createFromPath(fallbackIcon);
    const { width, height } = image.getSize();
    return width > 128 || height > 128 ? image.resize(width >= height ? { width: 128 } : { height: 128 }) : image;
  }

  function prepare(scope) {
    const key = JSON.stringify([scope.account, scope.user, scope.id]);
    let entry = prepared.get(key);
    if (entry) return entry;
    entry = (async () => {
      const { bytes, extension } = await original(scope);
      fs.mkdirSync(tempRoot, { recursive: true });
      sweep();
      const file = path.join(tempRoot, `图片_${scope.id.slice(0, 12)}.${extension}`);
      fs.writeFileSync(file, bytes);
      return { file, icon: icon(bytes) };
    })();
    prepared.set(key, entry);
    entry.catch(() => { if (prepared.get(key) === entry) prepared.delete(key); });
    while (prepared.size > CACHE_LIMIT) prepared.delete(prepared.keys().next().value);
    return entry;
  }

  // The page has already cancelled its own drag. The OS drag starts only while the press that began it
  // continues: a release reported by the page before the file is ready abandons it.
  async function drag(contents, scope) {
    const token = {};
    pending.set(contents, token);
    let ready;
    try {
      ready = await prepare(scope);
      // A file removed since it was prepared (the day-old sweep, the user) is written again.
      if (!fs.existsSync(ready.file)) {
        prepared.delete(JSON.stringify([scope.account, scope.user, scope.id]));
        ready = await prepare(scope);
      }
    } catch { ready = null; }
    if (!ready || pending.get(contents) !== token || contents.isDestroyed()) {
      if (pending.get(contents) === token) pending.delete(contents);
      return false;
    }
    pending.delete(contents);
    contents.startDrag({ file: ready.file, icon: ready.icon });
    return true;
  }
  function release(contents) { pending.delete(contents); }

  return { drag, release, prepare };
}

// The image under the viewer's visible area: the viewer centres it in its scroll canvas, so the middle of
// the visible part always lies on the image once it has loaded.
const VIEWER_POINT = `(() => {
  const image = document.getElementById("previewImage"), view = document.getElementById("imageViewport");
  if (!image || !view || image.hidden || !image.complete || !image.naturalWidth) return null;
  const a = image.getBoundingClientRect(), b = view.getBoundingClientRect();
  const left = Math.max(a.left, b.left), right = Math.min(a.right, b.right);
  const top = Math.max(a.top, b.top), bottom = Math.min(a.bottom, b.bottom);
  return right > left && bottom > top ? [Math.floor((left + right) / 2), Math.floor((top + bottom) / 2)] : null;
})()`;

// Ctrl+C in an image viewer copies the image itself, the same as the browser's "copy image".
async function copyViewerImage(contents) {
  let point;
  try { point = await contents.executeJavaScript(VIEWER_POINT, false); } catch { return false; }
  if (!Array.isArray(point) || point.length !== 2 || !point.every(value => Number.isInteger(value) && value >= 0 && value < 100000) ||
      contents.isDestroyed()) return false;
  contents.copyImageAt(point[0], point[1]);
  return true;
}

module.exports = { createImageTransfer, copyViewerImage, sniff };
