"use strict";

const $ = (sel) => document.querySelector(sel);
const canvas = $("#canvas");
const nodesBox = $("#nodes");
const svg = $("#edges");
const STORE = "canvas.v1";

const state = {
  nodes: [],
  edges: [],
  tx: 0,
  ty: 0,
  scale: 1,
  seq: 1,
  models: [],
  link: null,
  drag: null,
  pan: null,
};

/* ---------- 基础 ---------- */

function uid(prefix) {
  return prefix + "-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 6);
}

function save() {
  try {
    localStorage.setItem(STORE, JSON.stringify({ nodes: state.nodes, edges: state.edges, tx: state.tx, ty: state.ty, scale: state.scale, seq: state.seq }));
  } catch { /* ignore */ }
}

function load() {
  try {
    const raw = localStorage.getItem(STORE);
    if (!raw) return false;
    const data = JSON.parse(raw);
    state.nodes = data.nodes || [];
    state.edges = data.edges || [];
    state.tx = data.tx || 0;
    state.ty = data.ty || 0;
    state.scale = data.scale || 1;
    state.seq = data.seq || 1;
    return true;
  } catch {
    return false;
  }
}

function applyTransform() {
  const t = `translate(${state.tx}px, ${state.ty}px) scale(${state.scale})`;
  nodesBox.style.transform = t;
  svg.style.transform = t;
}

function screenToCanvas(sx, sy) {
  const rect = canvas.getBoundingClientRect();
  return { x: (sx - rect.left - state.tx) / state.scale, y: (sy - rect.top - state.ty) / state.scale };
}

function addNode(type, x, y, data = {}) {
  const node = { id: uid(type), type, x: Math.round(x), y: Math.round(y), data };
  state.nodes.push(node);
  render();
  save();
  return node;
}

function removeNode(id) {
  state.nodes = state.nodes.filter((n) => n.id !== id);
  state.edges = state.edges.filter((e) => e.from !== id && e.to !== id);
  render();
  save();
}

function findNode(id) {
  return state.nodes.find((n) => n.id === id);
}

function nodeEl(id) {
  return nodesBox.querySelector(`[data-id="${id}"]`);
}

/* ---------- 渲染 ---------- */

function render() {
  nodesBox.textContent = "";
  for (const node of state.nodes) nodesBox.append(buildNode(node));
  drawEdges();
  applyTransform();
}

function buildNode(node) {
  const tpl = document.getElementById("tpl-" + node.type);
  const el = tpl.content.firstElementChild.cloneNode(true);
  el.dataset.id = node.id;
  el.style.left = node.x + "px";
  el.style.top = node.y + "px";

  const head = el.querySelector(".node-head");
  head.addEventListener("mousedown", (event) => startNodeDrag(event, node));

  el.querySelector(".node-x").addEventListener("click", (event) => {
    event.stopPropagation();
    removeNode(node.id);
  });

  if (node.type === "prompt") {
    const textarea = el.querySelector(".prompt-text");
    textarea.value = node.data.text || "";
    textarea.addEventListener("input", () => { node.data.text = textarea.value; save(); });
    bindOutPort(el.querySelector(".port.out"), node);
  }

  if (node.type === "gen") {
    const model = el.querySelector(".g-model");
    for (const name of state.models) {
      const option = document.createElement("option");
      option.value = name;
      option.textContent = name.replace(/\.safetensors$/, "");
      model.append(option);
    }
    if (node.data.model) model.value = node.data.model;
    model.addEventListener("change", () => { node.data.model = model.value; save(); });

    const size = el.querySelector(".g-size");
    size.value = `${node.data.width || 1024}x${node.data.height || 1024}`;
    size.addEventListener("change", () => {
      const [w, h] = size.value.split("x").map(Number);
      node.data.width = w; node.data.height = h; save();
    });

    const steps = el.querySelector(".g-steps");
    steps.value = node.data.steps || 28;
    steps.addEventListener("input", () => { node.data.steps = Number(steps.value) || 28; save(); });
    const cfg = el.querySelector(".g-cfg");
    cfg.value = node.data.cfg != null ? node.data.cfg : 6;
    cfg.addEventListener("input", () => { node.data.cfg = Number(cfg.value) || 6; save(); });
    const seed = el.querySelector(".g-seed");
    seed.value = node.data.seed != null ? node.data.seed : -1;
    seed.addEventListener("input", () => { node.data.seed = Number(seed.value); save(); });
    const prompt = el.querySelector(".g-prompt");
    prompt.value = node.data.prompt || "";
    prompt.addEventListener("input", () => { node.data.prompt = prompt.value; save(); });
    const negative = el.querySelector(".g-negative");
    negative.value = node.data.negative || "";
    negative.addEventListener("input", () => { node.data.negative = negative.value; save(); });

    const btn = el.querySelector(".gen-btn");
    btn.addEventListener("click", () => runGen(node, el));
    const status = el.querySelector(".gen-status");
    status.textContent = node.data.status || "";
    const img = el.querySelector(".gen-result");
    if (node.data.result) {
      img.src = viewUrl(node.data.result);
      img.classList.add("show");
    }
    bindInPort(el.querySelector(".port.in"), node);
  }

  if (node.type === "image") {
    const input = el.querySelector(".img-url");
    input.value = node.data.src || "";
    const img = el.querySelector(".img-view");
    const show = (src) => {
      if (!src) return;
      img.src = src;
      img.classList.add("show");
      el.querySelector(".image-empty").style.display = "none";
    };
    input.addEventListener("input", () => { node.data.src = input.value; show(input.value); save(); });
    show(node.data.src);
    el.addEventListener("dragover", (event) => event.preventDefault());
    el.addEventListener("drop", (event) => {
      event.preventDefault();
      const file = event.dataTransfer.files[0];
      if (!file || !file.type.startsWith("image/")) return;
      const reader = new FileReader();
      reader.onload = () => { node.data.src = reader.result; input.value = ""; show(reader.result); save(); };
      reader.readAsDataURL(file);
    });
  }

  return el;
}

function drawEdges() {
  svg.textContent = "";
  const defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
  svg.append(defs);
  for (const edge of state.edges) {
    const from = findNode(edge.from);
    const to = findNode(edge.to);
    if (!from || !to) continue;
    svg.append(edgePath(from, to));
  }
  if (state.link) svg.append(state.link.path);
}

function edgePath(from, to) {
  const x1 = from.x + 260;
  const y1 = from.y + 40;
  const x2 = to.x;
  const y2 = to.y + 40;
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", `M ${x1} ${y1} C ${x1 + 70} ${y1}, ${x2 - 70} ${y2}, ${x2} ${y2}`);
  return path;
}

/* ---------- 拖拽 / 缩放 / 平移 ---------- */

function startNodeDrag(event, node) {
  if (event.button !== 0) return;
  event.preventDefault();
  state.drag = { node, sx: event.clientX, sy: event.clientY, nx: node.x, ny: node.y };
}

function startLink(event, node) {
  event.preventDefault();
  const path = edgePath(node, node);
  path.classList.add("temp");
  state.link = { from: node, path, x: event.clientX, y: event.clientY };
}

function finishLink(targetNode) {
  if (!state.link) return;
  const from = state.link.from;
  const exists = state.edges.some((e) => e.from === from.id && e.to === targetNode.id);
  if (targetNode.id !== from.id && !exists) {
    state.edges.push({ from: from.id, to: targetNode.id });
    save();
  }
  state.link = null;
  render();
}

function bindOutPort(port, node) {
  port.addEventListener("mousedown", (event) => { event.stopPropagation(); startLink(event, node); });
}

function bindInPort(port, node) {
  port.addEventListener("mouseup", (event) => { event.stopPropagation(); finishLink(node); });
}

canvas.addEventListener("mousedown", (event) => {
  if (event.target !== canvas && event.target !== nodesBox && !event.target.closest(".node")) {
    state.pan = { sx: event.clientX, sy: event.clientY, tx: state.tx, ty: state.ty };
    canvas.classList.add("panning");
  }
});

canvas.addEventListener("wheel", (event) => {
  event.preventDefault();
  const rect = canvas.getBoundingClientRect();
  const mx = event.clientX - rect.left;
  const my = event.clientY - rect.top;
  const scale = Math.min(2.5, Math.max(0.25, state.scale * (event.deltaY < 0 ? 1.1 : 0.9)));
  state.tx = mx - (mx - state.tx) * (scale / state.scale);
  state.ty = my - (my - state.ty) * (scale / state.scale);
  state.scale = scale;
  applyTransform();
}, { passive: false });

window.addEventListener("mousemove", (event) => {
  if (state.drag) {
    const { node } = state.drag;
    node.x = Math.round(state.drag.nx + (event.clientX - state.drag.sx) / state.scale);
    node.y = Math.round(state.drag.ny + (event.clientY - state.drag.sy) / state.scale);
    const el = nodeEl(node.id);
    if (el) { el.style.left = node.x + "px"; el.style.top = node.y + "px"; }
    drawEdges();
  } else if (state.pan) {
    state.tx = state.pan.tx + (event.clientX - state.pan.sx);
    state.ty = state.pan.ty + (event.clientY - state.pan.sy);
    applyTransform();
  } else if (state.link) {
    const point = screenToCanvas(event.clientX, event.clientY);
    const from = state.link.from;
    const x1 = from.x + 260;
    const y1 = from.y + 40;
    state.link.path.setAttribute("d", `M ${x1} ${y1} C ${x1 + 70} ${y1}, ${point.x - 70} ${point.y}, ${point.x} ${point.y}`);
  }
});

window.addEventListener("mouseup", (event) => {
  if (state.drag) { state.drag = null; save(); }
  if (state.pan) { state.pan = null; canvas.classList.remove("panning"); save(); }
  if (state.link) {
    const port = document.elementFromPoint(event.clientX, event.clientY);
    const target = port && port.closest(".port.in");
    const nodeEl = target && target.closest(".node");
    const targetNode = nodeEl && findNode(nodeEl.dataset.id);
    if (targetNode) finishLink(targetNode);
    else { state.link = null; render(); }
  }
});

/* ---------- ComfyUI ---------- */

function viewUrl(image) {
  const query = new URLSearchParams({ filename: image.filename, subfolder: image.subfolder || "", type: image.type || "output" });
  return "/api/comfy/view?" + query.toString();
}

async function loadModels() {
  const pill = $("#comfy");
  try {
    const data = await fetch("/api/comfy/models").then((r) => r.json());
    state.models = data.checkpoints || [];
    if (state.models.length) {
      pill.textContent = "ComfyUI 8188 · " + state.models.length + " 个模型";
      pill.classList.add("ok");
      for (const node of state.nodes) {
        if (node.type === "gen" && !node.data.model) node.data.model = state.models[0];
      }
      render();
    } else {
      pill.textContent = "ComfyUI 已连，但没模型";
    }
  } catch {
    pill.textContent = "ComfyUI 未连接";
  }
}

function connectedPrompt(genNode) {
  const edge = state.edges.find((e) => e.to === genNode.id);
  if (!edge) return "";
  const from = findNode(edge.from);
  return from && from.data.text ? from.data.text.trim() : "";
}

function randSeed() {
  return Math.floor(Math.random() * 1e15);
}

async function runGen(node, el) {
  const btn = el.querySelector(".gen-btn");
  const status = el.querySelector(".gen-status");
  const img = el.querySelector(".gen-result");
  const model = node.data.model || state.models[0];
  if (!model) { status.textContent = "没有可用模型"; return; }
  const promptText = (connectedPrompt(node) || node.data.prompt || "").trim();
  if (!promptText) { status.textContent = "提示词为空（连一个提示词节点或填写输入框）"; return; }
  const seed = node.data.seed && node.data.seed >= 0 ? node.data.seed : randSeed();
  const width = node.data.width || 1024;
  const height = node.data.height || 1024;
  const workflow = {
    "1": { class_type: "CheckpointLoaderSimple", inputs: { ckpt_name: model } },
    "2": { class_type: "CLIPTextEncode", inputs: { text: promptText, clip: ["1", 1] } },
    "3": { class_type: "CLIPTextEncode", inputs: { text: node.data.negative || "lowres, bad anatomy, bad hands, watermark", clip: ["1", 1] } },
    "4": { class_type: "EmptyLatentImage", inputs: { width, height, batch_size: 1 } },
    "5": { class_type: "KSampler", inputs: {
      seed, steps: node.data.steps || 28, cfg: node.data.cfg != null ? node.data.cfg : 6,
      sampler_name: "euler", scheduler: "normal", denoise: 1,
      model: ["1", 0], positive: ["2", 0], negative: ["3", 0], latent_image: ["4", 0],
    } },
    "6": { class_type: "VAEDecode", inputs: { samples: ["5", 0], vae: ["1", 2] } },
    "7": { class_type: "SaveImage", inputs: { filename_prefix: "canvas", images: ["6", 0] } },
  };
  btn.disabled = true;
  status.textContent = "提交中…";
  try {
    const res = await fetch("/api/comfy/prompt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: workflow, client_id: "canvas-" + Math.random().toString(36).slice(2) }),
    }).then((r) => r.json());
    if (res.error) throw new Error(res.error.message || JSON.stringify(res.error));
    if (!res.prompt_id) throw new Error("没有 prompt_id");
    status.textContent = "排队中…";
    node.data.status = "排队中…";
    await poll(res.prompt_id, node, status, img);
    btn.disabled = false;
  } catch (err) {
    status.textContent = "失败：" + err.message;
    node.data.status = status.textContent;
    btn.disabled = false;
    save();
  }
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function poll(promptId, node, status, img) {
  for (let i = 0; i < 240; i++) {
    await sleep(1500);
    const hist = await fetch("/api/comfy/history/" + encodeURIComponent(promptId)).then((r) => r.json());
    const item = hist[promptId];
    if (!item) { status.textContent = "排队中…（" + Math.round((i + 1) * 1.5) + "s）"; continue; }
    const stateStr = item.status && item.status.status_str;
    if (stateStr === "error") throw new Error("ComfyUI 执行失败");
    const outputs = item.outputs || {};
    for (const key of Object.keys(outputs)) {
      const images = outputs[key].images;
      if (images && images.length) {
        node.data.result = images[0];
        node.data.status = "完成";
        status.textContent = "完成";
        img.src = viewUrl(images[0]);
        img.classList.add("show");
        save();
        return;
      }
    }
    status.textContent = "生成中…（" + Math.round((i + 1) * 1.5) + "s）";
    node.data.status = status.textContent;
  }
  throw new Error("超时（6 分钟）");
}

/* ---------- 工具栏 ---------- */

function centerPosition() {
  const rect = canvas.getBoundingClientRect();
  const point = screenToCanvas(rect.left + rect.width / 2, rect.top + rect.height / 2);
  return { x: point.x - 130 + (Math.random() * 40 - 20), y: point.y - 80 + (Math.random() * 40 - 20) };
}

$("#addPrompt").addEventListener("click", () => { const p = centerPosition(); addNode("prompt", p.x, p.y, { text: "" }); });
$("#addGen").addEventListener("click", () => { const p = centerPosition(); addNode("gen", p.x, p.y, { model: state.models[0] || "", width: 1024, height: 1024, steps: 28, cfg: 6, seed: -1, negative: "lowres, bad anatomy, bad hands, watermark" }); });
$("#addImage").addEventListener("click", () => { const p = centerPosition(); addNode("image", p.x, p.y, {}); });
$("#save").addEventListener("click", () => { save(); flash("已保存"); });
$("#clear").addEventListener("click", () => {
  if (!confirm("清空画布？")) return;
  state.nodes = []; state.edges = []; state.tx = 0; state.ty = 0; state.scale = 1;
  render(); save();
});

const hint = document.querySelector(".hint");
let hintTimer = null;
function flash(text) {
  hint.textContent = text;
  clearTimeout(hintTimer);
  hintTimer = setTimeout(() => {
    hint.textContent = "滚轮缩放 · 拖空白平移 · 从节点输出端口拖到输入端口连线 · 生成节点调本机 ComfyUI";
  }, 1400);
}

/* ---------- 启动 ---------- */

load();
loadModels();
if (!state.nodes.length) {
  const promptNode = addNode("prompt", 80, 140, { text: "1girl, solo, illustration, best quality, detailed eyes" });
  const genNode = addNode("gen", 420, 110, { model: "", width: 1024, height: 1024, steps: 28, cfg: 6, seed: -1, negative: "lowres, bad anatomy, bad hands, watermark" });
  state.edges.push({ from: promptNode.id, to: genNode.id });
} else if (!state.edges.length) {
  // 自愈：历史上保存过「节点有、连线没存」的状态
  const promptNode = state.nodes.find((n) => n.type === "prompt");
  const genNode = state.nodes.find((n) => n.type === "gen");
  if (promptNode && genNode) state.edges.push({ from: promptNode.id, to: genNode.id });
}
save();
render();
