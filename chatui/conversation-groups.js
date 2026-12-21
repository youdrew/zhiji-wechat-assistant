// Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0
// Account-owned groups in the conversation list. Changing the filter never changes the open chat.
(function (host) {
  "use strict";

  const ALL = "全部", PENDING = "待我回复";
  let config, trigger, panel, dialog;
  let account = null, selected = ALL, groups = new Map(), pending = 0;
  let menuOwner = null, dialogOwner = null, anchor = null, menuSignature = "";

  function available() {
    const state = config?.state;
    return !!state?.currentAccount && state.currentAccount === config.preferences?.account &&
      state.selectionLoadedAccount === state.currentAccount && !state.conversationSelectionBusy;
  }
  function current(owner) {
    if (!owner || !available() || owner.account !== config.state.currentAccount ||
        owner.epoch !== (config.state.conversationSelectionEpoch ?? 0)) return false;
    if (!owner.user) return true;
    const session = config.state.sessions.get(owner.user);
    return !!session && config.state.selectedConversations.has(owner.user);
  }
  function closeMenu(focus = false) {
    const owner = menuOwner;
    menuOwner = null;
    panel.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (focus) (owner?.row?.isConnected ? owner.row : trigger).focus();
  }
  function position() {
    if (!menuOwner) return;
    const zoom = Number(document.documentElement.style.zoom) || 1;
    const bounds = panel.getBoundingClientRect();
    const x = menuOwner.user ? anchor.left : trigger.getBoundingClientRect().right - bounds.width;
    const y = menuOwner.user ? anchor.top : trigger.getBoundingClientRect().bottom + 4;
    panel.style.left = Math.max(8, Math.min(x, host.innerWidth - bounds.width - 8)) / zoom + "px";
    panel.style.top = Math.max(8, Math.min(y, host.innerHeight - bounds.height - 8)) / zoom + "px";
  }
  function option(label, role, checked, action) {
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("role", role);
    if (checked !== null) button.setAttribute("aria-checked", String(checked));
    button.textContent = label;
    button.title = label;
    button.addEventListener("click", action);
    return button;
  }
  function changeFilter(name) {
    if (!current(menuOwner)) { closeMenu(); return; }
    selected = name;
    closeMenu(true);
    config.renderSessions({ markRead: false });
  }
  async function changeMember(name, included, button) {
    const owner = menuOwner;
    if (!current(owner)) { closeMenu(); return; }
    button.disabled = true;
    const saved = await config.preferences.setGroupMember(owner.account, name, owner.user, included);
    if (!current(owner)) return;
    if (!saved) config.setStatus("分组保存失败，请重试");
    if (menuOwner === owner && button.isConnected) button.disabled = false;
    config.renderSessions({ markRead: false });
    if (menuOwner === owner && !owner.row.isConnected) closeMenu(true);
  }
  function paintMenu() {
    if (!menuOwner) return;
    const user = menuOwner.user;
    const names = [...groups.keys()].sort((a, b) => a.localeCompare(b, "zh-CN"));
    const signature = JSON.stringify([names, user ? names.map(name => groups.get(name).has(user)) : selected]);
    if (signature !== menuSignature) {
      menuSignature = signature;
      const focused = panel.contains(document.activeElement) ? document.activeElement.dataset.choice : null;
      const buttons = [];
      for (const name of user ? names : [ALL, PENDING, ...names]) {
        const checked = user ? groups.get(name).has(user) : name === selected;
        const button = option(name, user ? "menuitemcheckbox" : "menuitemradio", checked,
          () => user ? changeMember(name, !checked, button) : changeFilter(name));
        button.dataset.choice = "pick:" + name;
        if (!user && name === PENDING) {
          const count = document.createElement("span");
          count.className = "session-pending-count";
          button.append(count);
        }
        buttons.push(button);
      }
      const create = option("新建分组", "menuitem", null, openCreate);
      create.className = "session-group-create";
      create.dataset.choice = "create";
      panel.replaceChildren(...buttons, create);
      if (focused) [...panel.children].find(item => item.dataset.choice === focused)?.focus();
    }
    const count = panel.querySelector(".session-pending-count");
    if (count) count.textContent = String(pending);
    position();
  }
  function openMenu(owner, rect) {
    if (!current(owner)) return;
    menuOwner = owner;
    anchor = rect;
    menuSignature = "";
    panel.hidden = false;
    panel.setAttribute("aria-label", owner.user ? "添加到分组" : "会话分类");
    trigger.setAttribute("aria-expanded", String(!owner.user));
    paintMenu();
    (panel.querySelector('[role="menuitemradio"][aria-checked="true"]') || panel.firstElementChild)?.focus();
  }
  function openCreate() {
    const owner = menuOwner;
    if (!current(owner)) { closeMenu(); return; }
    closeMenu();
    dialogOwner = owner;
    const input = dialog.querySelector("input");
    input.value = "";
    input.setCustomValidity("");
    dialog.querySelector("h2").textContent = owner.user ?
      "为" + (config.state.sessions.get(owner.user)?.name || owner.user) + "新建分组" : "新建分组";
    const submit = dialog.querySelector('[type="submit"]');
    submit.disabled = false;
    submit.textContent = owner.user ? "创建并加入" : "创建";
    dialog.showModal();
    input.focus();
  }
  async function create(event) {
    event.preventDefault();
    const owner = dialogOwner;
    if (!current(owner)) { dialog.close(); return; }
    const input = dialog.querySelector("input"), submit = dialog.querySelector('[type="submit"]');
    if (submit.disabled) return;
    const name = input.value.trim().normalize("NFC");
    const taken = [ALL, PENDING, ...config.preferences.conversationGroups(owner.account).keys()];
    let error = "";
    if (!name) error = "请输入分组名称";
    else if (name.length > 48 || /[\u0000-\u001f\u007f]/.test(name)) error = "请输入有效的分组名称";
    else if (taken.some(existing => existing.toLocaleLowerCase() === name.toLocaleLowerCase())) error = "这个分组名称已存在";
    if (error) {
      input.setCustomValidity(error);
      input.reportValidity();
      return;
    }
    submit.disabled = true;
    const saved = await config.preferences.createGroup(owner.account, name, owner.user ?? null);
    if (!current(owner)) return;
    if (dialogOwner !== owner) {
      if (saved) config.renderSessions({ markRead: false });
      return;
    }
    submit.disabled = false;
    if (!saved) { config.setStatus("分组保存失败，请重试"); return; }
    if (!owner.user) selected = name;
    dialog.close();
    config.renderSessions({ markRead: false });
    config.setStatus(owner.user ? "已加入「" + name + "」" : "已创建「" + name + "」");
  }
  function refresh() {
    if (!trigger) return;
    if (account !== config.state.currentAccount) { selected = ALL; account = config.state.currentAccount; }
    const ready = available();
    groups = ready ? config.preferences.conversationGroups(account) : new Map();
    if (ready && selected !== PENDING && !groups.has(selected)) selected = ALL;
    trigger.disabled = !ready;
    trigger.querySelector("span").textContent = selected;
    trigger.title = "会话分类：" + selected;
    trigger.setAttribute("aria-label", trigger.title);
    if (menuOwner && !current(menuOwner)) closeMenu();
    if (dialogOwner && !current(dialogOwner) && dialog.open) dialog.close();
    pending = 0;
    // The list calls matches once per visible conversation during the remainder of this render.
    if (menuOwner) queueMicrotask(paintMenu);
  }
  function matches(user, unanswered) {
    if (unanswered) pending++;
    return selected === ALL || (selected === PENDING ? !!unanswered : !!groups.get(selected)?.has(user));
  }
  function emptyText() {
    return selected === ALL ? "" : selected === PENDING ? "没有待回复的好友" : "该分组中暂无会话";
  }
  function init(options) {
    const key = account => "conversation-groups-v1:" + account;
    function read(account) {
      const rows = JSON.parse(host.localStorage.getItem(key(account)) || "[]");
      return new Map(rows.filter(item => Array.isArray(item) && typeof item[0] === "string" &&
        Array.isArray(item[1])).map(([name, members]) => [name, new Set(members.filter(user => typeof user === "string"))]));
    }
    function write(account, name, user, add, create) {
      if (!account || account !== options.state.currentAccount) return false;
      try {
        const current = read(account);
        if (create === current.has(name)) return false;
        if (create) current.set(name, new Set());
        if (user) current.get(name)[add ? "add" : "delete"](user);
        host.localStorage.setItem(key(account), JSON.stringify([...current].map(([label, members]) => [label, [...members]])));
        return true;
      } catch { return false; }
    }
    const preferences = {
      get account() { return options.state.currentAccount; },
      conversationGroups(account) { try { return read(account); } catch { return new Map(); } },
      createGroup: (account, name, user) => write(account, name, user, true, true),
      setGroupMember: (account, name, user, included) => write(account, name, user, included, false)
    };
    config = { ...options, preferences };
    if (trigger) return;
    trigger = config.byId("btnSessionCategory");
    if (!trigger) return;
    trigger.replaceChildren(document.createElement("span"));
    panel = document.createElement("div");
    panel.className = "session-context-menu session-group-menu";
    panel.hidden = true;
    panel.id = "sessionGroupMenu";
    panel.setAttribute("role", "menu");
    trigger.setAttribute("aria-controls", panel.id);
    document.body.append(panel);
    dialog = document.createElement("dialog");
    dialog.className = "conversation-action-dialog session-group-dialog";
    dialog.setAttribute("aria-labelledby", "sessionGroupTitle");
    dialog.innerHTML = '<form><h2 id="sessionGroupTitle">新建分组</h2><label>分组名称<input type="text" maxlength="48" required autocomplete="off" placeholder="例如：骑行搭子"></label><div class="conversation-action-buttons"><button type="button" class="settings-action-btn">取消</button><button type="submit" class="settings-action-btn model-source-primary">创建</button></div></form>';
    document.body.append(dialog);
    dialog.querySelector("form").addEventListener("submit", create);
    dialog.querySelector("input").addEventListener("input", event => event.target.setCustomValidity(""));
    dialog.querySelector('[type="button"]').addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => {
      const owner = dialogOwner;
      dialogOwner = null;
      if (current(owner)) (owner.row?.isConnected ? owner.row : trigger).focus();
    });
    trigger.addEventListener("click", () => {
      if (menuOwner && !menuOwner.user) { closeMenu(true); return; }
      openMenu({ account: config.state.currentAccount, epoch: config.state.conversationSelectionEpoch ?? 0 });
    });
    panel.addEventListener("keydown", event => {
      if (event.key === "Escape" || event.key === "Tab") {
        if (event.key === "Escape") event.preventDefault();
        closeMenu(true);
        return;
      }
      const buttons = [...panel.querySelectorAll("button:not(:disabled)")];
      const index = buttons.indexOf(document.activeElement);
      const next = { ArrowUp: (index - 1 + buttons.length) % buttons.length, ArrowDown: (index + 1) % buttons.length,
        Home: 0, End: buttons.length - 1 }[event.key];
      if (next !== undefined) { event.preventDefault(); buttons[next]?.focus(); }
    });
    document.addEventListener("pointerdown", event => {
      if (menuOwner && !panel.contains(event.target) && !trigger.contains(event.target)) closeMenu();
    });
    config.byId("sessionList")?.addEventListener("scroll", () => { if (menuOwner?.user) closeMenu(); });
    host.addEventListener("resize", () => { if (menuOwner) closeMenu(); });
    host.addEventListener("blur", () => { if (menuOwner) closeMenu(); });
    refresh();
  }
  host.ConversationGroups = Object.freeze({ init, refresh, matches, emptyText, available, openFor: openMenu });
})(window);
