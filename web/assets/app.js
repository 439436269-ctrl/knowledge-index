"use strict";

const $ = (sel) => document.querySelector(sel);
const state = { q: "", source: "all", includeHidden: false };
const initial = new URLSearchParams(location.search);
state.q = initial.get("q") || "";
state.source = initial.get("source") || "all";
const SOURCE_LABEL = {
  skills: "技能", repos: "仓库", feishu: "飞书",
  zspace: "NAS", local: "本地", manual: "手工",
};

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

async function loadStats() {
  const stats = await api("/api/stats");
  $("#total").textContent = stats.total + " 条";
  const when = (stats.generated_at || "").replace("T", " ").slice(0, 16);
  $("#meta").textContent = "手工 " + stats.manual + " 条 · 隐藏 " + stats.hidden + " 条 · 索引生成 " + (when || "未知");
  renderSources(stats.sources || {});
}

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
    await loadStats();
    search();
  } catch (err) {
    alert(err.message);
  }
}

async function removeManual(entry) {
  if (!confirm("删除「" + entry.title + "」？")) return;
  try {
    await api("/api/manual/" + encodeURIComponent(entry.id), { method: "DELETE" });
    await loadStats();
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
    await loadStats();
    search();
  } catch (err) {
    alert(err.message);
  }
}

let timer = null;
$("#q").addEventListener("input", () => {
  state.q = $("#q").value;
  clearTimeout(timer);
  timer = setTimeout(search, 180);
});
$("#source")?.addEventListener("change", search);
$("#showHidden").addEventListener("change", () => {
  state.includeHidden = $("#showHidden").checked;
  search();
});
$("#refresh").addEventListener("click", () => { loadStats().catch(() => {}); search(); });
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

$("#q").value = state.q;
loadStats().catch((err) => { $("#meta").textContent = "读取索引失败：" + err.message; });
search();
