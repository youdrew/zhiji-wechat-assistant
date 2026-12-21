// Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0
const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = readFileSync(path.join(__dirname, "../chatui/message-links.js"), "utf8");

function harness(desktopHost) {
  const made = [];
  class Element {
    constructor(tag) { this.tag = tag; this.children = []; this.ownText = ""; this.listeners = {}; this.attributes = {}; made.push(this); }
    set textContent(value) { this.ownText = String(value); this.children = []; }
    get textContent() { return this.ownText + this.children.map(child => child.textContent).join(""); }
    get childNodes() { return this.children; }
    appendChild(child) { this.children.push(child); child.parent = this; return child; }
    append(...children) { children.forEach(child => this.appendChild(child)); }
    replaceChildren() { this.children = []; }
    remove() { if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this); this.parent = null; }
    setAttribute(name, value) { this.attributes[name] = String(value); }
    showModal() { this.open = true; }
    close() { this.open = false; }
    find(className) { return this.all(className)[0] || null; }
    all(className) { return this.children.flatMap(child => [child, ...child.all("*")]).filter(child => className === "*" || String(child.className).split(" ").includes(className)); }
    addEventListener(type, callback) { this.listeners[type] = callback; }
    emit(type, button = 0) {
      const event = { type, button, prevented: false, preventDefault() { this.prevented = true; } };
      this.listeners[type]?.(event); return event;
    }
  }
  const body = new Element("body");
  const window = { desktopHost }, document = { body, createElement: tag => new Element(tag),
    createTextNode: text => Object.assign(new Element("#text"), { textContent: text }) };
  vm.runInNewContext(source, { window, document, URL, URLSearchParams });
  return { render: (message, scope) => window.MessageLinks.render(message, scope), made, body,
    renderText: (text, className) => window.MessageLinks.renderText(text, className),
    noticeText: text => window.MessageLinks.noticeText(text) };
}

test("share cards retain title, description and source as text and link to the real URL", () => {
  const h = harness(), card = h.render({ kind: "other", text: "old title", link: {
    title: "合成分享 <img src=x onerror=alert(1)>", description: "第一行\n第二行", source: "小红书",
    url: "https://example.com/note?x=1&y=2",
  } });
  assert.equal(card.tag, "a");
  assert.equal(card.href, "https://example.com/note?x=1&y=2");
  assert.equal(card.target, "_blank"); assert.equal(card.rel, "noopener noreferrer");
  assert.equal(card.referrerPolicy, "no-referrer");
  assert.equal(card.children[0].textContent, "合成分享 <img src=x onerror=alert(1)>");
  assert.equal(card.children[1].className, "msg-link-body");
  assert.equal(card.children[1].textContent, "第一行\n第二行");
  assert.equal(card.children[2].textContent, "小红书");
  assert.equal(h.made.some(node => ["img", "iframe", "script"].includes(node.tag)), false, "no preview without a media scope");
  assert.equal(card.emit("click").prevented, false, "browser anchors retain native navigation");
});

test("missing or unsafe share URLs remain recognizable cards without navigation", () => {
  const h = harness();
  for (const url of [null, "", "javascript:alert(1)", "file:///C:/secret", "weixin://open", "//example.com",
    "https://user:pass@example.com/", "https://example.com\\@evil.invalid/", "https://example.com/\nfoo", "https://example.com/a b"]) {
    const card = h.render({ text: "合成标题", link: { url } });
    assert.equal(card.tag, "div", String(url));
    assert.equal(card.children[0].textContent, "合成标题");
    assert.equal(card.className, "msg-bubble msg-link-card");
    assert.equal(card.href, undefined);
  }
});

test("a card shows WeChat's cached preview from local media only once it loads", () => {
  const h = harness(), id = "a".repeat(64);
  const card = h.render({ id, link: { title: "合成分享", url: "https://example.com/", source: "小红书" } },
    { account: "synthetic-account", user: "synthetic-friend" });
  const image = card.children[1].children.find(node => node.tag === "img");
  assert.equal(image.className, "msg-link-thumb");
  assert.equal(image.src, `/api/media?account=synthetic-account&user=synthetic-friend&id=${id}&variant=thumbnail`);
  assert.equal(image.hidden, true);
  image.emit("load");
  assert.equal(image.hidden, false);
  for (const scope of [null, { account: "a" }, { account: "a", user: "b\n" }]) {
    const bare = h.render({ id, link: { title: "合成分享" } }, scope);
    assert.equal(bare.children[1].children.some(node => node.tag === "img"), false);
  }
  const unsourced = h.render({ id, link: { title: "合成分享" } });
  assert.equal(unsourced.children.length, 2, "no source line without a source app");
});

test("red packets render a static WeChat-style card without amount, receipt state or actions", () => {
  const h = harness(), card = h.render({ kind: "other", text: "[红包]", redPacket: {
    title: "恭喜发财，大吉大利", greeting: "合成祝福 <img src=x>", amount: "88.00", state: "accepted",
  } });
  assert.equal(card.tag, "div");
  assert.equal(card.className, "msg-bubble msg-red-packet-card");
  assert.equal(card.find("msg-red-packet-greeting").textContent, "合成祝福 <img src=x>");
  assert.equal(card.find("msg-red-packet-footer").textContent, "微信红包");
  assert.equal(card.attributes["aria-label"], "微信红包：合成祝福 <img src=x>");
  assert.equal(card.textContent.includes("88.00"), false);
  assert.equal(card.textContent.includes("accepted"), false);
  assert.equal(card.all("*").some(node => ["a", "button", "img", "script"].includes(node.tag)), false);
  assert.equal(h.render({ kind: "other", redPacket: {} }).find("msg-red-packet-greeting").textContent, "微信红包");
});

// Added 2026-12-02: forwarded chat records (合并转发).
const record = { title: "合成群 甲和乙的聊天记录", items: [
  { kind: "text", sender: "甲", text: "第一句\n换行", time: Date.UTC(2026, 11, 2, 3, 59), timeText: "2026-12-02 11:59" },
  { kind: "text", sender: "乙", text: "第二句 [强]", timeText: "2026-12-02 12:00" },
  { kind: "image", sender: "甲", text: "[图片]" },
  { kind: "record", sender: "乙", text: "[聊天记录] 内层", record: { title: "内层记录", items: [{ sender: "丙", text: "内层内容" }] } },
  { kind: "text", sender: "甲", text: "第五句不在预览里" },
] };

test("a forwarded record is a card with its title, first four lines and a 聊天记录 footer", () => {
  const h = harness(), card = h.render({ kind: "other", text: "fallback", record });
  assert.equal(card.tag, "button");
  assert.equal(card.className, "msg-bubble msg-link-card msg-record-card");
  assert.equal(card.find("msg-link-title").textContent, "合成群 甲和乙的聊天记录");
  assert.deepEqual(card.all("msg-record-line").map(line => line.textContent),
    ["甲: 第一句 换行", "乙: 第二句 👍", "甲: [图片]", "乙: [聊天记录] 内层"]);
  assert.equal(card.find("msg-link-source").textContent, "聊天记录");
  assert.equal(h.body.children.length, 0, "rendering opens nothing");
});

test("opening a record lists every entry, steps into nested records and back, and closes", () => {
  const h = harness(), card = h.render({ kind: "other", text: "fallback", record });
  card.emit("click");
  const dialog = h.body.find("msg-record-dialog");
  assert.equal(dialog.open, true);
  assert.equal(dialog.find("msg-record-title").textContent, "合成群 甲和乙的聊天记录");
  const entries = dialog.all("msg-record-entry");
  assert.equal(entries.length, 5);
  assert.equal(entries[0].find("msg-record-sender").textContent, "甲");
  assert.match(entries[0].find("msg-record-time").textContent, /^2026年12月2日 \d\d:59$/);
  assert.equal(entries[0].find("msg-record-text").textContent, "第一句\n换行", "line breaks are kept");
  assert.equal(entries[1].find("msg-record-time").textContent, "2026-12-02 12:00", "WeChat's own time text without a timestamp");
  assert.equal(dialog.find("msg-record-back").hidden, true);
  entries[3].find("msg-record-nested").emit("click");
  assert.equal(dialog.find("msg-record-title").textContent, "内层记录");
  assert.equal(dialog.all("msg-record-entry").length, 1);
  assert.equal(dialog.find("msg-record-text").textContent, "内层内容");
  assert.equal(dialog.find("msg-record-back").hidden, false);
  dialog.find("msg-record-back").emit("click");
  assert.equal(dialog.find("msg-record-title").textContent, "合成群 甲和乙的聊天记录");
  card.emit("click");
  assert.equal(h.body.all("msg-record-dialog").length, 1, "reopening replaces the open record");
  h.body.find("msg-record-dialog").find("msg-record-close").emit("click");
  assert.equal(h.body.children.length, 0);
});

test("an empty record still opens with a note, and a missing title falls back to the message text", () => {
  const h = harness(), card = h.render({ kind: "other", text: "群聊的聊天记录", record: { title: "", items: [] } });
  assert.equal(card.find("msg-link-title").textContent, "群聊的聊天记录");
  assert.equal(card.find("msg-record-preview"), null);
  card.emit("click");
  assert.equal(h.body.find("msg-record-empty").textContent, "这条聊天记录没有可显示的内容");
});

test("pat tips turn WeChat emoji codes with a Unicode counterpart into emoji", () => {
  const h = harness();
  assert.equal(h.noticeText('"合成好友" 拍了拍我;return [Fireworks];'), '"合成好友" 拍了拍我;return 🎆;');
  assert.equal(h.noticeText("[烟花][未知代码][Smile]"), "🎆[未知代码]🙂");
  assert.equal(h.noticeText(null), "");
});

test("plain text links keep all original text including whitespace and sentence punctuation", () => {
  const h = harness(), text = "查看（https://example.com/a_(b)）。\n还有 http://example.org/?a=1&b=2!\n<img src=x>";
  const bubble = h.render({ kind: "text", text });
  assert.equal(bubble.textContent, text);
  const links = bubble.children.filter(node => node.tag === "a");
  assert.deepEqual(links.map(node => node.href), ["https://example.com/a_(b)", "http://example.org/?a=1&b=2"]);
  assert.equal(links.every(node => node.className === "msg-text-link"), true);
  assert.equal(h.made.some(node => node.tag === "img"), false);
});

test("plain text without links uses the same safe bubble and other media stay with their renderer", () => {
  const h = harness();
  for (const text of ["好的\n明天见", "javascript:alert(1) file:///secret https://u:p@example.com/"]) {
    const bubble = h.render({ kind: "text", text });
    assert.equal(bubble.tag, "div");
    assert.equal(bubble.textContent, text);
    assert.equal(bubble.children.some(node => node.tag === "a"), false);
  }
  for (const message of [{ kind: "image", text: "https://example.com" },
    { kind: "other", text: "<msg><url>https://example.com</url></msg>" }]) {
    assert.equal(h.render(message), null);
  }
});

test("plain text links and WeChat emoji keep their original order and unknown codes unchanged", () => {
  const h = harness(), text = "先[捂脸]看 https://example.com/a_(b)，再[烟花][未知代码]结束";
  const bubble = h.render({ kind: "text", text });
  assert.equal(bubble.textContent, "先🤦看 https://example.com/a_(b)，再🎆[未知代码]结束");
  assert.deepEqual(bubble.children.map(node => [node.tag, node.textContent]), [
    ["#text", "先"], ["#text", "🤦"], ["#text", "看 "], ["a", "https://example.com/a_(b)"],
    ["#text", "，再"], ["#text", "🎆"], ["#text", "[未知代码]结束"],
  ]);
  const quote = h.renderText("合成好友：[捂脸] https://example.org/quote [未知]", "msg-quote");
  assert.equal(quote.className, "msg-quote");
  assert.equal(quote.textContent, "合成好友：🤦 https://example.org/quote [未知]");
  assert.equal(quote.children.filter(node => node.tag === "a").length, 1);
});

test("Chinese sentence punctuation separates the URL from the following words", () => {
  const h = harness(), text = "请看 https://example.com，周末再聊。还有 https://example.org/说明。";
  const bubble = h.render({ kind: "text", text });
  assert.equal(bubble.textContent, text);
  assert.deepEqual(bubble.children.filter(node => node.tag === "a").map(node => node.href),
    ["https://example.com/", "https://example.org/%E8%AF%B4%E6%98%8E"]);
});

test("desktop clicks use the controlled opener, and rendering alone never opens links", async () => {
  const calls = [], h = harness({ openChatLink: url => { calls.push(url); return Promise.resolve(true); } });
  const card = h.render({ link: { title: "合成分享", url: "https://example.com/" } });
  const bubble = h.render({ kind: "text", text: "http://example.org" });
  assert.deepEqual(calls, []);
  assert.equal(card.emit("click").prevented, true);
  assert.equal(bubble.children.find(node => node.tag === "a").emit("auxclick", 1).prevented, true);
  assert.equal(card.emit("auxclick", 2).prevented, false);
  await Promise.resolve();
  assert.deepEqual(calls, ["https://example.com/", "http://example.org/"]);
});

test("link renderer loads before app and is used inside messageNode", () => {
  const html = readFileSync(path.join(__dirname, "../chatui/index.html"), "utf8");
  const app = readFileSync(path.join(__dirname, "../chatui/app.js"), "utf8");
  assert.ok(html.indexOf('src="message-links.js"') < html.indexOf('src="app.js"'));
  const start = app.indexOf("function messageNode(");
  assert.match(app.slice(start, app.indexOf("function renderMessages(", start)), /window\.MessageLinks\?\.render\(message\)/);
});
