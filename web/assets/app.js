"use strict";

const $ = (sel) => document.querySelector(sel);
const state = { q: "", source: "all", includeHidden: false, lanSubnet: "" };
const SOURCE_LABEL = {
  skills: "技能", repos: "仓库", feishu: "飞书",
  zspace: "NAS", local: "本地", manual: "手工",
};
const initial = new URLSearchParams(location.search);
state.q = initial.get("q") || "";
state.source = initial.get("source") || "all";

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let msg = "HTTP " + res.status;
    try { msg = (await res.json()).error || msg; } catch { /* ignore */ }
    throw new Error(msg);
  }
  return res.status === 204 ? null : res.json();
}

function terms() {
  return state.q.toLowerCase().split(/\s+/).filter(Boolean);
}

function highlight(text, words) {
  const frag = document.createDocumentFragment();
  if (!text) return frag;
  if (!words.length) { frag.append(text); return frag; }
  const lower = text.toLowerCase();
  const ranges = [];
  for (const word of words) {
    let at = 0;
    while ((at = lower.indexOf(word, at)) !== -1) {
      ranges.push([at, at + word.length]);
      at += word.length;
    }
  }
  if (!ranges.length) { frag.append(text); return frag; }
  ranges.sort((a, b) => a[0] - b[0]);
  const merged = [];
  for (const range of ranges) {
    const last = merged[merged.length - 1];
    if (last && range[0] <= last[1]) last[1] = Math.max(last[1], range[1]);
    else merged.push([range[0], range[1]]);
  }
  let pos = 0;
  for (const [start, end] of merged) {
    if (start > pos) frag.append(text.slice(pos, start));
    const mark = document.createElement("mark");
    mark.textContent = text.slice(start, end);
    frag.append(mark);
    pos = end;
  }
  if (pos < text.length) frag.append(text.slice(pos));
  return frag;
}

function tick() {
  $("#clock").textContent = new Date().toLocaleString("zh-CN", { hour12: false });
}
setInterval(tick, 1000);
tick();

/* ---------- 总览区块 ---------- */

function renderModels(models) {
  const box = $("#models");
  box.textContent = "";
  const running = models.filter((m) => m.running).length;
  $("#models-sub").textContent = running + " / " + models.length + " 运行中";
  $("#stat-models").textContent = running + " / " + models.length;
  const sorted = models.slice().sort((a, b) => (b.running - a.running) || (a.port - b.port));
  for (const model of sorted) {
    const card = el("div", "model" + (model.running ? " on" : ""));
    const head = el("div", "model-head");
    head.append(el("span", "dot"), el("span", "model-port", ":" + model.port));
    const name = el("div", "model-name", model.name);
    name.title = model.name;
    head.append(name);
    card.append(head);
    const meta = el("div", "model-meta", (model.runtime || "") + (model.script ? " · " + model.script : ""));
    meta.title = (model.runtime || "") + " · " + (model.script || "");
    card.append(meta);
    if (model.speed) card.append(el("div", "model-speed", model.speed + " tok/s"));
    box.append(card);
  }
}

function renderBookmarks(bookmarks) {
  const box = $("#bookmarks");
  box.textContent = "";
  for (const item of bookmarks) {
    const link = el("a", "bookmark");
    link.href = item.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.append(el("span", "", item.name), el("span", "b-tag", item.tag));
    box.append(link);
  }
}

function renderDisks(disks) {
  for (const disk of disks) {
    const key = disk.root.startsWith("E") ? "#stat-disk-e" : "#stat-disk-d";
    const node = $(key);
    if (!node) continue;
    node.textContent = disk.free_gib + " GiB 可用";
    node.title = disk.root + " 共 " + disk.total_gib + " GiB，已用 " + disk.used_pct + "%";
  }
}

function renderSessions(sessions) {
  const box = $("#sessions");
  box.textContent = "";
  for (const session of sessions) {
    const row = el("div", "session");
    row.append(
      el("span", "s-time", session.updated_at.slice(5, 16).replace("T", " ")),
      el("span", "s-name", session.workspace + " · " + session.name)
    );
    box.append(row);
  }
}

function fmtSize(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) { value /= 1024; index += 1; }
  return value.toFixed(value >= 10 || index === 0 ? 0 : 1) + " " + units[index];
}

function renderLan(lan) {
  const box = $("#lan");
  const nets = $("#lan-nets");
  box.textContent = "";
  nets.textContent = "";
  if (!lan || !lan.available) {
    $("#lan-sub").textContent = "未配置设备数据（hub.machine.json 的 lan_devices）";
    return;
  }
  const current = lan.networks.find((n) => n.current) || lan.networks[0];
  const selected = lan.networks.find((n) => n.subnet === state.lanSubnet) || current;
  state.lanSubnet = selected.subnet;
  const hasCurrent = lan.networks.some((n) => n.current);
  $("#lan-sub").textContent = "本机 " + (lan.current_ip || "?") +
    " · 当前网段 " + (lan.current_subnet || "未知") + " · " + lan.networks.length + " 个已扫描网段" +
    (hasCurrent ? "" : " · 当前网络尚未扫描");
  for (const net of lan.networks) {
    const chip = el("button", "chip", "");
    chip.type = "button";
    chip.textContent = net.subnet + " " + net.online + "/" + net.total + (net.current ? " · 当前" : "");
    chip.setAttribute("aria-pressed", String(net.subnet === selected.subnet));
    chip.onclick = () => { state.lanSubnet = net.subnet; renderLan(lan); };
    nets.append(chip);
  }
  const when = (selected.updated_at || "").replace("T", " ").slice(0, 16);
  const table = el("div", "lan-table");
  const head = el("div", "lan-row lan-head");
  for (const title of ["IP", "名称", "类型", "状态", "延迟"]) head.append(el("span", "", title));
  table.append(head);
  for (const dev of selected.devices) {
    const row = el("div", "lan-row" + (dev.online ? "" : " off"));
    row.append(
      el("span", "lan-ip", dev.ip),
      el("span", "lan-name", dev.label || dev.vendor || "—"),
      el("span", "lan-kind", dev.kind || ""),
      el("span", "lan-state", dev.online ? "在线" : "离线"),
      el("span", "lan-latency", dev.latency != null ? dev.latency + " ms" : "")
    );
    row.title = (dev.vendor || "") + (dev.web_url ? "\n" + dev.web_url : "");
    if (dev.web_url) {
      row.style.cursor = "pointer";
      row.onclick = () => window.open(dev.web_url, "_blank", "noopener");
    }
    table.append(row);
  }
  box.append(table);
  const note = el("div", "lan-note", "扫描于 " + when + " · 换网络后数据不同，需重新扫描");
  box.append(note);
}

function renderMedia(media) {
  const box = $("#media");
  box.textContent = "";
  const roots = (media && media.roots) || [];
  if (!roots.length) {
    $("#media-sub").textContent = "未配置素材目录（hub.machine.json 的 media_roots）";
    return;
  }
  $("#media-sub").textContent = roots.length + " 个目录";
  const kindLabel = { video: "视频", script: "剧本", image: "图片", audio: "音频" };
  for (const root of roots) {
    const card = el("div", "media-root");
    const head = el("div", "media-head");
    head.append(
      el("div", "media-title", root.label),
      el("div", "media-meta", root.total + " 个 · " + fmtSize(root.bytes))
    );
    card.append(head);
    const counts = el("div", "media-counts");
    for (const key of ["video", "script", "image", "audio"]) {
      if (root.counts[key]) counts.append(el("span", "media-tag", kindLabel[key] + " " + root.counts[key]));
    }
    card.append(counts);
    const list = el("div", "media-list");
    for (const file of root.recent) {
      const row = el("div", "media-row");
      row.append(
        el("span", "media-kind", kindLabel[file.kind] || file.kind),
        el("span", "media-name", file.name),
        el("span", "media-time", file.mtime.slice(5, 16).replace("T", " "))
      );
      row.title = root.path + "\\" + file.rel;
      row.onclick = () => copy(root.path + "\\" + file.rel, row);
      list.append(row);
    }
    card.append(list);
    box.append(card);
  }
}

function renderPlans(plans) {
  const box = $("#plans");
  box.textContent = "";
  const items = plans || [];
  $("#plans-sub").textContent = items.length ? items.length + " 项" : "未配置";
  if (!items.length) {
    box.append(el("div", "plan-empty", "在 hub.machine.json 的 plans 里添加"));
    return;
  }
  for (const plan of items) {
    const card = el("a", "plan");
    card.href = plan.url;
    card.target = "_blank";
    card.rel = "noopener noreferrer";
    const head = el("div", "plan-head");
    head.append(el("span", "plan-title", plan.title), el("span", "plan-tag", plan.source || "链接"));
    card.append(head);
    if (plan.note) card.append(el("div", "plan-note", plan.note));
    box.append(card);
  }
}

async function loadOverview() {
  try {
    const data = await api("/api/overview");
    renderModels(data.models);
    renderBookmarks(data.bookmarks);
    renderDisks(data.disks);
    renderSessions(data.sessions);
    renderLan(data.lan);
    renderMedia(data.media);
    renderPlans(data.plans);
    const stats = data.index || {};
    $("#total").textContent = (stats.total || 0) + " 条";
    $("#stat-index").textContent = stats.total ? stats.total + " 条" : "不可读";
    renderSources(stats.sources || {});
    const generated = (stats.generated_at || "").replace("T", " ").slice(0, 16);
    $("#meta").textContent = "索引生成 " + (generated || "未知") +
      " · 手工 " + (stats.manual || 0) + " 条 · 隐藏 " + (stats.hidden || 0) +
      " · 刷新 " + data.time.replace("T", " ").slice(5, 19);
  } catch (err) {
    $("#meta").textContent = "读取总览失败：" + err.message;
  }
}

function renderChips(selector, items, handler) {
  const box = $(selector);
  box.textContent = "";
  for (const item of items) {
    const chip = el("span", "domain");
    chip.append(el("span", "", item.name), el("b", "", " " + item.count));
    chip.onclick = () => handler(item.name);
    box.append(chip);
  }
}

async function loadCategories() {
  try {
    const data = await api("/api/categories");
    const total = data.sources.reduce((sum, item) => sum + item.count, 0);
    $("#categories-sub").textContent = total + " 条";
    renderChips("#cat-sources", data.sources, (name) => {
      state.source = name;
      loadOverview();
      search();
    });
    const byQuery = (name) => {
      $("#q").value = name;
      state.q = name;
      search();
    };
    renderChips("#cat-domains", data.domains, byQuery);
    renderChips("#cat-kinds", data.kinds, byQuery);
    renderChips("#cat-tags", data.tags, byQuery);
  } catch {
    $("#categories-sub").textContent = "读取失败";
  }
}

async function loadRepos() {
  try {
    const data = await api("/api/repos");
    const box = $("#repos");
    box.textContent = "";
    for (const repo of data.repos) {
      const row = el("div", "repo");
      const name = el("a", "r-name", repo.title);
      if (repo.url) { name.href = repo.url; name.target = "_blank"; name.rel = "noopener noreferrer"; }
      else { name.href = "#"; name.onclick = (e) => e.preventDefault(); }
      const commit = el("span", "r-commit", repo.last_commit || "");
      commit.title = repo.last_commit || "";
      row.append(name, commit);
      box.append(row);
    }
  } catch { /* ignore */ }
}

/* ---------- 索引搜索 ---------- */

function renderSources(sources) {
  const nav = $("#sources");
  nav.textContent = "";
  const total = Object.values(sources).reduce((sum, n) => sum + n, 0);
  const entries = [["all", "全部", total]].concat(
    Object.keys(SOURCE_LABEL)
      .filter((key) => sources[key] != null)
      .map((key) => [key, SOURCE_LABEL[key], sources[key]])
  );
  for (const [key, label, count] of entries) {
    const chip = el("button", "chip", label + " " + count);
    chip.type = "button";
    chip.setAttribute("aria-pressed", String(state.source === key));
    chip.onclick = () => {
      state.source = key;
      renderSources(sources);
      search();
    };
    nav.append(chip);
  }
}

let seq = 0;
async function search() {
  if (!state.q.trim()) {
    $("#list").textContent = "";
    $("#status").textContent = "";
    $("#empty").hidden = true;
    return;
  }
  const mine = ++seq;
  const started = performance.now();
  $("#status").textContent = "查询中…";
  const params = new URLSearchParams({ q: state.q, source: state.source, limit: 200 });
  if (state.includeHidden) params.set("include_hidden", "1");
  try {
    const res = await api("/api/search?" + params.toString());
    if (mine !== seq) return;
    render(res, Math.round(performance.now() - started));
  } catch (err) {
    if (mine !== seq) return;
    $("#status").textContent = "出错了：" + err.message;
  }
}

function render(res, ms) {
  const list = $("#list");
  list.textContent = "";
  const words = terms();
  const frag = document.createDocumentFragment();
  for (const entry of res.entries) frag.append(card(entry, words));
  list.append(frag);
  $("#empty").hidden = res.entries.length > 0;
  $("#status").textContent = res.entries.length
    ? "共 " + res.total + " 条，当前显示 " + res.entries.length + " 条 · " + ms + " ms"
    : "";
}

function card(entry, words) {
  const box = el("article", "card" + (entry.hidden ? " hidden" : ""));
  const head = el("div", "card-head");
  const kind = el("span", "kind", SOURCE_LABEL[entry.source] || entry.source || "?");
  kind.dataset.k = entry.source || "local";
  const title = el("div", "title");
  title.append(highlight(entry.title || "(无标题)", words));
  head.append(kind, title);
  box.append(head);

  if (entry.summary) {
    const summary = el("div", "summary");
    summary.append(highlight(entry.summary, words));
    box.append(summary);
  }
  if (entry.locator) {
    const loc = el("div", "loc");
    loc.append(highlight(entry.locator, words));
    box.append(loc);
  }
  if (entry.tags && entry.tags.length) {
    const tags = el("div", "tags");
    for (const tag of entry.tags) tags.append(el("span", "tag", tag));
    box.append(tags);
  }

  const actions = el("div", "actions");
  if (entry.url) {
    const link = el("a", "", "打开链接");
    link.href = entry.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    actions.append(link);
  }
  const copyBtn = el("button", "ghost", "复制路径");
  copyBtn.type = "button";
  copyBtn.onclick = () => copy(entry.locator || entry.url || "", copyBtn);
  actions.append(copyBtn);
  if (entry.source === "manual") {
    const edit = el("button", "ghost", "编辑");
    edit.type = "button";
    edit.onclick = () => openEdit(entry);
    const del = el("button", "ghost", "删除");
    del.type = "button";
    del.onclick = () => removeManual(entry);
    actions.append(edit, del);
  } else {
    const toggle = el("button", "ghost", entry.hidden ? "恢复" : "隐藏");
    toggle.type = "button";
    toggle.onclick = () => toggleHidden(entry);
    actions.append(toggle);
  }
  box.append(actions);
  return box;
}

async function copy(text, button) {
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = "已复制";
  } catch {
    button.textContent = "复制失败";
  }
  setTimeout(() => { button.textContent = "复制路径"; }, 1200);
}

let editing = null;
function openAdd() {
  editing = null;
  $("#dlgTitle").textContent = "新增手工条目";
  for (const id of ["#fTitle", "#fLocator", "#fSummary", "#fTags", "#fUrl"]) $(id).value = "";
  $("#dlg").showModal();
  $("#fTitle").focus();
}

function openEdit(entry) {
  editing = entry;
  $("#dlgTitle").textContent = "编辑手工条目";
  $("#fTitle").value = entry.title || "";
  $("#fLocator").value = entry.locator || "";
  $("#fSummary").value = entry.summary || "";
  $("#fTags").value = (entry.tags || []).join(", ");
  $("#fUrl").value = entry.url || "";
  $("#dlg").showModal();
}

async function saveManual(event) {
  event.preventDefault();
  const body = {
    title: $("#fTitle").value.trim(),
    locator: $("#fLocator").value.trim(),
    summary: $("#fSummary").value.trim(),
    tags: $("#fTags").value.trim(),
    url: $("#fUrl").value.trim(),
  };
  const opts = {
    method: editing ? "PATCH" : "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const path = editing ? "/api/manual/" + encodeURIComponent(editing.id) : "/api/manual";
  try {
    await api(path, opts);
    $("#dlg").close();
    await loadOverview();
    search();
  } catch (err) {
    alert(err.message);
  }
}

async function removeManual(entry) {
  if (!confirm("删除「" + entry.title + "」？")) return;
  try {
    await api("/api/manual/" + encodeURIComponent(entry.id), { method: "DELETE" });
    await loadOverview();
    search();
  } catch (err) {
    alert(err.message);
  }
}

async function toggleHidden(entry) {
  try {
    await api("/api/hidden", {
      method: entry.hidden ? "DELETE" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: entry.id }),
    });
    await loadOverview();
    search();
  } catch (err) {
    alert(err.message);
  }
}

let timer = null;
$("#q").value = state.q;
$("#q").addEventListener("input", () => {
  state.q = $("#q").value;
  clearTimeout(timer);
  timer = setTimeout(search, 180);
});
$("#showHidden").addEventListener("change", () => {
  state.includeHidden = $("#showHidden").checked;
  search();
});
$("#refresh").addEventListener("click", () => {
  loadOverview(); loadCategories(); loadRepos(); search();
});
$("#addBtn").addEventListener("click", openAdd);
$("#cancel").addEventListener("click", () => $("#dlg").close());
$("#form").addEventListener("submit", saveManual);

document.addEventListener("keydown", (event) => {
  const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName);
  if (event.key === "/" && !typing) {
    event.preventDefault();
    $("#q").focus();
    $("#q").select();
  }
  if (event.key === "Escape" && document.activeElement === $("#q")) {
    $("#q").value = "";
    state.q = "";
    search();
  }
});

loadOverview();
loadCategories();
loadRepos();
search();
setInterval(loadOverview, 30000);
