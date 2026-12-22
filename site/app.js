// Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0
'use strict';

const featureButtons = [...document.querySelectorAll('[data-feature]')];
const screenPanels = [...document.querySelectorAll('.screen-panel')];
function selectFeature(button, focus = false) {
  for (const item of featureButtons) {
    const selected = item === button;
    item.setAttribute('aria-selected', String(selected));
    item.tabIndex = selected ? 0 : -1;
  }
  for (const panel of screenPanels) panel.hidden = panel.id !== button.getAttribute('aria-controls');
  if (focus) button.focus();
  try {
    const url = new URL(location.href);
    url.searchParams.set('demo',button.dataset.feature);
    history.replaceState(null,'',url);
  } catch {}
}
featureButtons.forEach((button, index) => {
  button.addEventListener('click', () => selectFeature(button));
  button.addEventListener('keydown', event => {
    let next;
    if (event.key === 'ArrowRight') next = (index + 1) % featureButtons.length;
    if (event.key === 'ArrowLeft') next = (index + featureButtons.length - 1) % featureButtons.length;
    if (event.key === 'Home') next = 0;
    if (event.key === 'End') next = featureButtons.length - 1;
    if (next === undefined) return;
    event.preventDefault();
    selectFeature(featureButtons[next], true);
  });
});

// Keep each iframe mounted to preserve the visitor's selection and drafts.
const showcase = document.querySelector('#showcase');
const expand = document.querySelector('#expand');
const outside = document.querySelectorAll('.skip-link,.site-header,.hero,.practical,.site-footer');
const install = document.querySelector('#agent-install');
const installLink = document.querySelector('#ai-install');
const requestedDemo = new URLSearchParams(location.search).get('demo');
const initial = featureButtons.find(item => item.dataset.feature === requestedDemo);
if (initial) selectFeature(initial);

function setExpanded(active) {
  showcase.classList.toggle('expanded', active);
  for (const area of outside) area.inert = active;
  const label = active ? '退出放大' : '放大体验';
  expand.setAttribute('aria-pressed',String(active));
  expand.setAttribute('aria-label',label);
  expand.title = label;
  expand.querySelector('span').textContent = label;
  expand.focus({preventScroll: true});
  if (!active) expand.scrollIntoView({ block: 'nearest' });
}
expand.addEventListener('click', () => setExpanded(!showcase.classList.contains('expanded')));
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && showcase.classList.contains('expanded')) setExpanded(false);
});

function openInstaller(){
  if (install.open) return;
  document.querySelector('#agent-copy-status').textContent = '';
  install.showModal();
}
if (typeof install.showModal === 'function') {
  installLink.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openInstaller();
  });
  document.querySelector('#close-install').addEventListener('click', () => install.close());
  install.addEventListener('click', event => {
    if (event.target !== install) return;
    const rect = install.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) install.close();
  });
  install.addEventListener('close', () => {
    if (location.hash === '#agent-install') {
      try { history.replaceState(null, '', location.pathname + location.search); } catch {}
    }
    installLink.focus({preventScroll: true});
  });
  if (location.hash === '#agent-install') openInstaller();
  window.addEventListener('hashchange', () => {
    if (location.hash === '#agent-install') openInstaller();
  });
}


const releaseButtons = [...document.querySelectorAll('[data-download]')];
function showReleaseFallback() {
  for (const button of releaseButtons) {
    button.dataset.pending = 'true';
    button.href = 'https://github.com/youdrew/zhiji-wechat-assistant/releases';
    button.querySelector('[data-label]').textContent = '前往下载页 ↗';
  }
}

function trustedRelease(release) {
  if (release.state !== 'published') return false;
  if (!/^\d+\.\d+\.\d+$/.test(release.version)) return false;
  const filename = `Zhiji-WeChat-Assistant-${release.version}-Setup-x64.exe`;
  const prefix = 'https://github.com/youdrew/zhiji-wechat-assistant/releases/';
  return release.filename === filename &&
    release.downloadUrl === `${prefix}download/v${release.version}/${filename}` &&
    release.notesUrl === `${prefix}tag/v${release.version}` &&
    /^[a-f0-9]{64}$/.test(release.sha256) &&
    Number.isSafeInteger(release.sizeBytes) && release.sizeBytes > 0 &&
    typeof release.signed === 'boolean';
}

async function loadRelease() {
  showReleaseFallback();
  try {
    const response = await fetch('release.json', { cache: 'no-cache' });
    if (!response.ok) return;
    const release = await response.json();
    if (!trustedRelease(release)) return;
    for (const button of releaseButtons) {
      delete button.dataset.pending;
      button.href = release.downloadUrl;
      button.querySelector('[data-label]').textContent = '下载 Windows 版';
      button.setAttribute('aria-label', `直接下载 Windows x64 安装包 ${release.version}`);
    }
    const notes = document.querySelector('[data-release-notes]');
    notes.href = release.notesUrl;
    notes.textContent = '版本说明与校验文件 ↗';
    document.querySelector('[data-release-meta]').textContent =
      `v${release.version} · Windows 10/11 x64 · ${(release.sizeBytes / 1024 / 1024).toFixed(1)} MB`;
    document.querySelector('[data-sha256]').textContent = release.sha256;
    document.querySelector('.checksum').hidden = false;
    const signing = document.querySelector('[data-signing-note]');
    signing.textContent = release.signed ? '' : '当前安装包未做 Windows 发布者签名，系统可能提示未知发布者。SHA-256 用于核对文件一致性。';
    signing.hidden = release.signed;
  } catch {
    // Keep the release page fallback usable; never invent an installer URL.
  }
}

document.querySelector('.copy-checksum').addEventListener('click', async event => {
  const button = event.currentTarget;
  const checksum = document.querySelector('[data-sha256]').textContent;
  if (!/^[a-f0-9]{64}$/.test(checksum)) return;
  try {
    await navigator.clipboard.writeText(checksum);
    button.textContent = '已复制';
    document.querySelector('[data-copy-status]').textContent = 'SHA-256 已复制';
  } catch {
    document.querySelector('[data-copy-status]').textContent = '请手动选择并复制上方 SHA-256';
  }
});

loadRelease();

// The website stays dark. The embedded client follows its own theme.
const themeButton = document.querySelector('#app-theme');
const frames = Array.from(document.querySelectorAll('.demo-frame'));
const systemTheme = matchMedia('(prefers-color-scheme: dark)');
const themeParam = new URL(location.href).searchParams.get('theme');
let chosenTheme = ['light','dark'].includes(themeParam) ? themeParam : null;
function demoTheme(){return chosenTheme || (systemTheme.matches ? 'dark' : 'light');}
function syncFrame(frame) {
  // Frames have a sandboxed opaque origin. Only the presentation mode crosses the boundary.
  frame.contentWindow?.postMessage({ type:'zhiji-demo-theme', theme:demoTheme() },'*');
}
function syncTheme(){
  const next = demoTheme() === 'dark' ? '浅色' : '深色';
  themeButton.dataset.mode = demoTheme();
  themeButton.title = '切换到' + next + '演示';
  themeButton.setAttribute('aria-label',themeButton.title);
  frames.forEach(syncFrame);
}
themeButton.addEventListener('click', () => {
  chosenTheme = demoTheme() === 'dark' ? 'light' : 'dark';
  syncTheme();
  try {
    const u = new URL(location.href);
    u.searchParams.set('theme', chosenTheme);
    history.replaceState(null,'',u);
  } catch {}
});
systemTheme.addEventListener('change',syncTheme);
frames.forEach(frame=>frame.addEventListener('load',()=>syncFrame(frame)));
syncTheme();
window.addEventListener('message',event=>{
  const chat = document.querySelector('#demo-chat iframe');
  if (!chat.contentWindow || chat.contentWindow !== event.source || event.data?.type !== 'zhiji-demo-open') return;
  const key=event.data.page;
  if(!['self','friend','extensions'].includes(key))return;
  const sourceTab = featureButtons.find(item=>item.dataset.feature===key);
  if(sourceTab)selectFeature(sourceTab,true);
});
