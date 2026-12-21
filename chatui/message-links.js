// Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0
(() => {
  "use strict";

  function webUrl(value) {
    if (typeof value !== "string" || value.length > 8192 || /[\s\u0000-\u001f\u007f\\]/u.test(value) ||
        !/^https?:\/\//i.test(value)) return null;
    try {
      const url = new URL(value);
      return ["http:", "https:"].includes(url.protocol) && url.hostname && !url.username && !url.password ? url : null;
    } catch { return null; }
  }

  function node(tag, className, text) {
    const value = document.createElement(tag);
    value.className = className;
    if (text !== undefined) value.textContent = text;
    return value;
  }

  function anchor(url, className, text) {
    const value = node("a", className, text);
    value.href = url.href;
    value.target = "_blank";
    value.rel = "noopener noreferrer";
    value.referrerPolicy = "no-referrer";
    // Desktop navigation is deliberately blocked; use its gesture-checked browser opener.
    const open = event => {
      if (typeof window.desktopHost?.openChatLink !== "function") return;
      if (event.type === "auxclick" && event.button !== 1) return;
      event.preventDefault();
      try { Promise.resolve(window.desktopHost.openChatLink(url.href)).catch(() => {}); } catch { }
    };
    value.addEventListener("click", open);
    value.addEventListener("auxclick", open);
    return value;
  }

  function thumbnailURL(scope, id) {
    if (![scope?.account, scope?.user, id].every(value => typeof value === "string" && value &&
        value.length <= 4096 && !/[\u0000-\u001f\u007f]/u.test(value))) return null;
    return `/api/media?${new URLSearchParams({ account: scope.account, user: scope.user, id, variant: "thumbnail" })}`;
  }

  // Modified 2026-12-02: laid out like WeChat's card — title, description beside WeChat's own
  // cached preview, then the source app under a divider. The preview appears only once it loads.
  function card(message, scope) {
    const link = message.link;
    const url = webUrl(link.url);
    const title = typeof link.title === "string" && link.title.trim() ? link.title : message.text || "分享链接";
    const value = url ? anchor(url, "msg-bubble msg-link-card") : node("div", "msg-bubble msg-link-card");
    value.appendChild(node("span", "msg-link-title", title));
    const body = node("span", "msg-link-body");
    const description = typeof link.description === "string" ? link.description.trim() : "";
    body.appendChild(node("span", "msg-link-description", description));
    const source = thumbnailURL(scope, typeof message.id === "string" ? message.id : null);
    if (source) {
      const image = node("img", "msg-link-thumb");
      image.alt = "";
      // Not lazy: a hidden image is never in view, so a lazy one would never load.
      image.decoding = "async";
      image.draggable = false;
      image.hidden = true;
      image.addEventListener("load", () => { image.hidden = false; }, { once: true });
      image.addEventListener("error", () => image.remove(), { once: true });
      image.src = source;
      body.appendChild(image);
    }
    value.appendChild(body);
    if (typeof link.source === "string" && link.source.trim()) {
      value.appendChild(node("span", "msg-link-source", link.source.trim()));
    }
    if (url) value.title = url.href;
    return value;
  }

  // Added 2026-12-02: a forwarded chat record (合并转发) is a card with its title and first lines,
  // which opens a list of every entry with sender and time, as WeChat's record window does.
  const recordItems = record => Array.isArray(record?.items) ? record.items.filter(item => item && typeof item === "object") : [];
  const recordTitle = (record, fallback) => typeof record?.title === "string" && record.title.trim() ? record.title : fallback || "聊天记录";
  function recordTime(item) {
    if (Number.isFinite(item.time) && item.time > 0) {
      const date = new Date(item.time);
      return `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日 ${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
    }
    return typeof item.timeText === "string" ? item.timeText : "";
  }
  let recordDialog = null;
  function closeRecord() {
    const dialog = recordDialog;
    recordDialog = null;
    if (!dialog) return;
    if (dialog.open) dialog.close();
    dialog.remove();
  }
  function openRecord(record, fallbackTitle) {
    closeRecord();
    const dialog = node("dialog", "msg-record-dialog");
    const stack = [];
    const header = node("div", "msg-record-header");
    const back = node("button", "msg-record-back", "‹");
    back.type = "button";
    back.setAttribute("aria-label", "返回上一层聊天记录");
    const heading = node("h2", "msg-record-title");
    const close = node("button", "msg-record-close", "×");
    close.type = "button";
    close.setAttribute("aria-label", "关闭聊天记录");
    header.append(back, heading, close);
    const list = node("div", "msg-record-list");
    dialog.append(header, list);
    function show(current, title) {
      heading.textContent = title;
      dialog.setAttribute("aria-label", title);
      back.hidden = stack.length < 2;
      list.replaceChildren();
      const items = recordItems(current);
      if (!items.length) list.appendChild(node("p", "msg-record-empty", "这条聊天记录没有可显示的内容"));
      for (const item of items) {
        const entry = node("div", "msg-record-entry");
        const meta = node("div", "msg-record-meta");
        meta.append(node("span", "msg-record-sender", typeof item.sender === "string" ? item.sender : ""),
          node("span", "msg-record-time", recordTime(item)));
        entry.appendChild(meta);
        const text = typeof item.text === "string" ? item.text : "";
        if (item.record && typeof item.record === "object") {
          const nested = node("button", "msg-record-nested");
          nested.type = "button";
          nested.append(node("span", "msg-record-nested-title", recordTitle(item.record, text)),
            node("span", "msg-record-nested-label", "聊天记录"));
          nested.addEventListener("click", () => {
            stack.push([item.record, recordTitle(item.record, text)]);
            show(item.record, recordTitle(item.record, text));
            list.scrollTop = 0;
          });
          entry.appendChild(nested);
        } else {
          entry.appendChild(node("div", "msg-record-text", noticeText(text)));
        }
        list.appendChild(entry);
      }
    }
    back.addEventListener("click", () => {
      if (stack.length < 2) return;
      stack.pop();
      const [current, title] = stack[stack.length - 1];
      show(current, title);
    });
    close.addEventListener("click", closeRecord);
    dialog.addEventListener("cancel", event => { event.preventDefault(); closeRecord(); });
    dialog.addEventListener("click", event => { if (event.target === dialog) closeRecord(); });
    const title = recordTitle(record, fallbackTitle);
    stack.push([record, title]);
    show(record, title);
    recordDialog = dialog;
    document.body.appendChild(dialog);
    dialog.showModal();
  }
  function recordCard(message) {
    const record = message.record;
    const title = recordTitle(record, message.text);
    const value = node("button", "msg-bubble msg-link-card msg-record-card");
    value.type = "button";
    value.setAttribute("aria-label", `打开聊天记录：${title}`);
    value.appendChild(node("span", "msg-link-title", title));
    const preview = node("span", "msg-record-preview");
    for (const item of recordItems(record).slice(0, 4)) {
      const sender = typeof item.sender === "string" ? item.sender : "";
      const text = (typeof item.text === "string" ? item.text : "").replace(/\s+/gu, " ");
      preview.appendChild(node("span", "msg-record-line", noticeText(sender ? `${sender}: ${text}` : text)));
    }
    if (preview.childNodes.length) value.appendChild(preview);
    value.appendChild(node("span", "msg-link-source", "聊天记录"));
    value.addEventListener("click", () => openRecord(record, message.text));
    return value;
  }

  function redPacketCard(message) {
    const packet = message.redPacket;
    const title = typeof packet.title === "string" ? packet.title.trim().slice(0, 512) : "";
    const greeting = (typeof packet.greeting === "string" ? packet.greeting.trim().slice(0, 256) : "") || title || "微信红包";
    const value = node("div", "msg-bubble msg-red-packet-card");
    value.setAttribute("aria-label", `微信红包：${greeting}`);
    const body = node("span", "msg-red-packet-body");
    const icon = node("span", "msg-red-packet-icon", "🧧");
    icon.setAttribute("aria-hidden", "true");
    body.append(icon, node("span", "msg-red-packet-greeting", greeting));
    value.append(body, node("span", "msg-red-packet-footer", "微信红包"));
    return value;
  }

  // WeChat's inline emoji codes that have a clear Unicode counterpart, by Chinese and English name.
  const EMOJI = new Map(Object.entries({
    微笑: "🙂", Smile: "🙂", 色: "😍", Drool: "😍", 得意: "😎", CoolGuy: "😎", 流泪: "😢", Sob: "😢",
    害羞: "😊", Shy: "😊", 闭嘴: "🤐", Silent: "🤐", 睡: "😴", Sleep: "😴", 大哭: "😭", Cry: "😭",
    尴尬: "😅", Awkward: "😅", 发怒: "😡", Angry: "😡", 调皮: "😜", Tongue: "😜", 呲牙: "😁", Grin: "😁",
    惊讶: "😲", Surprise: "😲", 难过: "🙁", Frown: "🙁", 吐: "🤮", Puke: "🤮", 偷笑: "🤭", Chuckle: "🤭",
    白眼: "🙄", Slight: "🙄", 惊恐: "😱", Panic: "😱", 捂脸: "🤦", Facepalm: "🤦", 拥抱: "🤗", Hug: "🤗",
    强: "👍", ThumbsUp: "👍", 弱: "👎", ThumbsDown: "👎", 握手: "🤝", Shake: "🤝", 胜利: "✌️", Peace: "✌️",
    OK: "👌", 合十: "🙏", Worship: "🙏", 爱心: "❤️", Heart: "❤️", 心碎: "💔", BrokenHeart: "💔",
    玫瑰: "🌹", Rose: "🌹", 凋谢: "🥀", Wilt: "🥀", 蛋糕: "🎂", Cake: "🎂", 礼物: "🎁", Gift: "🎁",
    红包: "🧧", Packet: "🧧", 庆祝: "🎉", Party: "🎉", 烟花: "🎆", Fireworks: "🎆", 爆竹: "🧨", Firecracker: "🧨",
    炸弹: "💣", Bomb: "💣", 便便: "💩", Poop: "💩", 太阳: "☀️", Sun: "☀️", 月亮: "🌙", Moon: "🌙",
    咖啡: "☕", Coffee: "☕", 啤酒: "🍺", Beer: "🍺", 西瓜: "🍉", Watermelon: "🍉", 猪头: "🐷", Pig: "🐷",
    菜刀: "🔪", Cleaver: "🔪", 拳头: "👊", Fist: "👊",
  }));
  function noticeText(text) {
    return typeof text === "string" ? text.replace(/\[([^\[\]\s]{1,12})\]/gu, (code, name) => EMOJI.get(name) ?? code) : "";
  }

  function textLinks(text, className = "msg-bubble") {
    const bubble = node("div", className);
    let offset = 0;
    for (const match of text.matchAll(/https?:\/\/[^\s<>"'，。！？；：「」『』【】《》、…\u0000-\u001f\u007f]+|\[[^\[\]\s]{1,12}\]/giu)) {
      const token = match[0];
      if (token.startsWith("[")) {
        const emoji = EMOJI.get(token.slice(1, -1));
        if (!emoji) continue;
        bubble.appendChild(document.createTextNode(text.slice(offset, match.index)));
        bubble.appendChild(document.createTextNode(emoji));
        offset = match.index + token.length;
        continue;
      }
      let candidate = token.replace(/[.,!?;:，。！？；：、…》」』】]+$/u, "");
      // Keep balanced parentheses in URLs, while excluding a surrounding sentence's closing punctuation.
      for (const [left, right] of [["(", ")"], ["（", "）"], ["[", "]"]]) {
        while (candidate.endsWith(right) && candidate.split(right).length > candidate.split(left).length) {
          candidate = candidate.slice(0, -1);
        }
      }
      const url = webUrl(candidate);
      if (!url) continue;
      bubble.appendChild(document.createTextNode(text.slice(offset, match.index)));
      bubble.appendChild(anchor(url, "msg-text-link", candidate));
      offset = match.index + candidate.length;
    }
    bubble.appendChild(document.createTextNode(text.slice(offset)));
    return bubble;
  }

  window.MessageLinks = Object.freeze({
    render(message, scope) {
      if (message.redPacket && typeof message.redPacket === "object" && !Array.isArray(message.redPacket)) return redPacketCard(message);
      if (message.link && typeof message.link === "object" && !Array.isArray(message.link)) return card(message, scope);
      if (message.record && typeof message.record === "object" && !Array.isArray(message.record)) return recordCard(message);
      return message.kind === "text" && typeof message.text === "string" ? textLinks(message.text) : null;
    },
    renderText: textLinks,
    noticeText,
    closeRecord,
  });
})();
