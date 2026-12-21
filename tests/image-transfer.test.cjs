// Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { EventEmitter } = require("node:events");
const { createImageTransfer, copyViewerImage, sniff } = require("../scripts/image-transfer.cjs");
const { createImagePreviews } = require("../scripts/image-preview.cjs");

const scope = { account: "synthetic-account", user: "synthetic&friend", id: "c".repeat(64) };
const JPEG = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 4]);
const GIF = Buffer.from("GIF89a-synthetic", "latin1");

function fakeImage(empty = false) {
  return { isEmpty: () => empty, getSize: () => ({ width: 400, height: 200 }), resize(size) { return { resized: size }; } };
}
function harness({ bytes = JPEG, type = "image/jpeg", status = 200, delay = null } = {}) {
  const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), "kyf-image-transfer-test-"));
  const requests = [];
  const fetchImpl = async (url, init) => {
    requests.push({ url, init });
    if (delay) await delay;
    return { ok: status === 200, status, headers: new Map([["content-type", type], ["content-length", String(bytes.length)]]),
      arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length) };
  };
  const nativeImage = { createFromBuffer: () => fakeImage(type !== "image/jpeg"), createFromPath: () => fakeImage() };
  const transfer = createImageTransfer({ clientUrl: "http://127.0.0.1:34567/", nativeImage, fallbackIcon: "icon.png", fetchImpl, tempRoot });
  const drags = [];
  const contents = { destroyed: false, isDestroyed() { return this.destroyed; }, startDrag: value => drags.push(value) };
  return { transfer, requests, tempRoot, contents, drags };
}

test("sniff recognises the image formats WeChat media uses and nothing else", () => {
  assert.equal(sniff(JPEG), "jpg");
  assert.equal(sniff(GIF), "gif");
  assert.equal(sniff(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0])), "png");
  assert.equal(sniff(Buffer.from("RIFF0000WEBPVP8 ", "latin1")), "webp");
  assert.equal(sniff(Buffer.from("<html>", "latin1")), null);
});

test("a drag reads the scoped original from the local endpoint and hands the OS a real file", async () => {
  const h = harness();
  assert.equal(await h.transfer.drag(h.contents, scope), true);
  const url = new URL(h.requests[0].url);
  assert.equal(url.origin, "http://127.0.0.1:34567");
  assert.equal(url.pathname, "/api/media");
  assert.deepEqual(Object.fromEntries(url.searchParams), { ...scope, variant: "original" });
  assert.equal(h.requests[0].init.redirect, "error");
  assert.equal(h.drags.length, 1);
  const { file, icon } = h.drags[0];
  assert.equal(path.dirname(file), h.tempRoot);
  assert.match(path.basename(file), /^图片_c{12}\.jpg$/u);
  assert.deepEqual(fs.readFileSync(file), JPEG);
  assert.deepEqual(icon, { resized: { width: 128 } });
  // The same image is read once; a second drag reuses the file.
  assert.equal(await h.transfer.drag(h.contents, scope), true);
  assert.equal(h.requests.length, 1);
  // A move removes the path immediately, even on Windows with delayed deletion.
  fs.renameSync(file, file + ".moved");
  assert.equal(await h.transfer.drag(h.contents, scope), true, "a removed file is written again");
  assert.equal(h.requests.length, 2);
  assert.ok(fs.existsSync(file));
});

test("animated stickers keep their bytes and use the app icon as the drag image", async () => {
  const h = harness({ bytes: GIF, type: "image/gif" });
  assert.equal(await h.transfer.drag(h.contents, scope), true);
  assert.match(h.drags[0].file, /\.gif$/u);
  assert.deepEqual(fs.readFileSync(h.drags[0].file), GIF);
});

test("releasing before the file is ready, a closed window, or unreadable media start no drag", async () => {
  let resume; const h = harness({ delay: new Promise(resolve => { resume = resolve; }) });
  const started = h.transfer.drag(h.contents, scope);
  h.transfer.release(h.contents);
  resume();
  assert.equal(await started, false);
  assert.equal(h.drags.length, 0);
  h.contents.destroyed = true;
  assert.equal(await h.transfer.drag(h.contents, scope), false);
  for (const options of [{ status: 404 }, { bytes: Buffer.from("<html>"), type: "text/html" }]) {
    const failed = harness(options);
    assert.equal(await failed.transfer.drag(failed.contents, scope), false);
    assert.equal(failed.drags.length, 0);
    assert.deepEqual(fs.readdirSync(failed.tempRoot), []);
  }
});

test("Ctrl+C copies the image at the middle of its visible part; nothing when it is not shown", async () => {
  const copies = [];
  const contents = { result: [400, 300], isDestroyed: () => false,
    executeJavaScript: async () => contents.result, copyImageAt: (x, y) => copies.push([x, y]) };
  assert.equal(await copyViewerImage(contents), true);
  assert.deepEqual(copies, [[400, 300]]);
  for (const result of [null, [1], [-1, 2], ["1", 2], [1.5, 2]]) {
    contents.result = result;
    assert.equal(await copyViewerImage(contents), false);
  }
  assert.equal(copies.length, 1);
});

function previews() {
  const made = [], handlers = new Map(), dragged = [], released = [];
  class Window extends EventEmitter {
    constructor(options) {
      super(); this.options = options; this.webContents = new EventEmitter();
      this.webContents.mainFrame = {};
      this.webContents.setWindowOpenHandler = () => {};
      this.webContents.executeJavaScript = async () => [10, 20];
      this.webContents.copyImageAt = (x, y) => { this.copied = [x, y]; };
      this.webContents.isDestroyed = () => false;
      made.push(this);
    }
    isDestroyed() { return !!this.destroyed; }
    getBounds() { return { x: 0, y: 0, width: 1180, height: 780 }; }
    show() {} focus() {}
    destroy() { this.destroyed = true; this.emit("closed"); }
    close() { this.destroy(); }
    loadURL() { return new Promise(() => {}); }
  }
  const main = new Window({}); main.webContents.session = {};
  const ipcMain = { on: (name, listener) => handlers.set(name, listener),
    removeListener: (name, listener) => { if (handlers.get(name) === listener) handlers.delete(name); } };
  const transfer = { drag: async (contents, value) => { dragged.push([contents, value]); return true; }, release: contents => released.push(contents) };
  const manager = createImagePreviews({ BrowserWindow: Window, mainWindow: main, clientUrl: "http://127.0.0.1:34567/",
    screen: { getDisplayMatching: () => ({ workArea: { x: 0, y: 0, width: 1600, height: 900 } }) },
    ipcMain, transfer, preload: "C:/app/desktop/image-viewer-preload.cjs" });
  return { made, handlers, dragged, released, manager, main };
}

test("a viewer drags only the image it was opened for, and only from its own top frame", () => {
  const h = previews();
  h.manager.open(scope);
  const view = h.made[1];
  assert.equal(view.options.webPreferences.preload, "C:/app/desktop/image-viewer-preload.cjs");
  assert.equal(view.options.webPreferences.sandbox, true);
  h.handlers.get("image-viewer:drag")({ sender: view.webContents, senderFrame: view.webContents.mainFrame });
  assert.deepEqual(h.dragged, [[view.webContents, scope]]);
  h.handlers.get("image-viewer:drag")({ sender: view.webContents, senderFrame: {} });
  h.handlers.get("image-viewer:drag")({ sender: h.main.webContents, senderFrame: h.main.webContents.mainFrame });
  assert.equal(h.dragged.length, 1);
  h.handlers.get("image-viewer:release")({ sender: view.webContents, senderFrame: view.webContents.mainFrame });
  assert.deepEqual(h.released, [view.webContents]);
  h.main.destroy();
  assert.equal(h.handlers.size, 0, "closing the main window removes the listeners");
});

test("Ctrl+C in a viewer copies its image; other keys and Ctrl+Shift+C do not", async () => {
  const h = previews();
  h.manager.open(scope);
  const view = h.made[1];
  const press = input => {
    let prevented = false;
    view.webContents.emit("before-input-event", { preventDefault() { prevented = true; } }, { type: "keyDown", ...input });
    return prevented;
  };
  assert.equal(press({ key: "c", shift: true, control: true }), false);
  assert.equal(press({ key: "v", control: true }), false);
  assert.equal(press({ key: "c", control: true }), true);
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(view.copied, [10, 20]);
});
