import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  ReactFlow,
  addEdge,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
} from "@xyflow/react";
import { buildImageWorkflow, buildVideoWorkflow, fetchModels, pollHistory, sleep, submitPrompt, viewUrl } from "./api";
import { loadProjects, newProjectId, saveProjects, type Project } from "./projects";
import GenNode from "./nodes/GenNode";
import ImageNode from "./nodes/ImageNode";
import PromptNode from "./nodes/PromptNode";
import VideoNode from "./nodes/VideoNode";

const nodeTypes = { prompt: PromptNode, gen: GenNode, image: ImageNode, video: VideoNode };

const IMAGE_SIZES: [string, string][] = [
  ["1024x1024", "1:1 · 1K"],
  ["832x1216", "3:4 竖"],
  ["1216x832", "4:3 横"],
  ["768x768", "1:1 · 768"],
];
const VIDEO_SIZES: [string, string][] = [
  ["480x864", "9:16 竖"],
  ["864x480", "16:9 横"],
  ["736x416", "16:9 小"],
  ["608x352", "16:9 最小"],
];

/** 对外只暴露「自家模型」品牌；底层的本地 ComfyUI 模型名不展示。 */
const IMAGE_BRANDS = ["Seedream 5.5", "Seedream 4.0"];
const VIDEO_BRANDS = ["Seedance 1.5", "Seedance 1.0"];

const makeInitialNodes = (): Node[] => [
  { id: "img1", type: "image", position: { x: 80, y: 120 }, data: { src: "/api/comfy/8188/view?filename=canvas_00004_.png&subfolder=&type=output" } },
  { id: "g1", type: "gen", position: { x: 560, y: 120 }, data: { width: 1024, height: 1024, steps: 28, cfg: 6, seed: -1, brand: "Seedream 5.5", prompt: "" } },
  { id: "v1", type: "video", position: { x: 560, y: 760 }, data: { width: 480, height: 864, length: 73, steps: 4, seed: -1, brand: "Seedance 1.5", prompt: "" } },
];

const makeInitialEdges = (): Edge[] => [];

export default function App() {
  const [projectsState] = useState(() => loadProjects());
  const [projects, setProjects] = useState<Project[]>(projectsState.projects);
  const [activeId, setActiveId] = useState<string>(projectsState.active);
  const active = projects.find((project) => project.id === activeId) || projects[0];

  const [nodes, setNodes, onNodesChange] = useNodesState<Node>(active.nodes.length ? active.nodes : makeInitialNodes());
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(active.edges.length ? active.edges : makeInitialEdges());
  const [models, setModels] = useState<string[]>([]);
  const [menuOpen, setMenuOpen] = useState(false);
  const [toast, setToast] = useState("");

  const [barPrompt, setBarPrompt] = useState("");
  const [barMode, setBarMode] = useState<"image" | "video">("image");
  const [barSize, setBarSize] = useState("1024x1024");
  const [barModel, setBarModel] = useState("brand:" + IMAGE_BRANDS[0]);

  const showToast = useCallback((text: string) => {
    setToast(text);
    window.setTimeout(() => setToast(""), 1800);
  }, []);

  useEffect(() => {
    fetchModels("8188").then(setModels);
  }, []);

  useEffect(() => {
    setProjects((prev) => prev.map((project) => (project.id === activeId ? { ...project, nodes, edges, updatedAt: Date.now() } : project)));
  }, [nodes, edges, activeId]);

  useEffect(() => {
    saveProjects({ active: activeId, projects });
  }, [projects, activeId]);

  const updateNode = useCallback((id: string, patch: Record<string, unknown>) => {
    setNodes((current) => current.map((node) => (node.id === id ? { ...node, data: { ...node.data, ...patch } } : node)));
  }, [setNodes]);

  const onChangeText = useCallback((id: string, text: string) => updateNode(id, { text }), [updateNode]);
  const onField = useCallback((id: string, key: string, value: unknown) => {
    if (key === "size" && value && typeof value === "object") {
      const size = value as { width: number; height: number };
      updateNode(id, { width: size.width, height: size.height });
      return;
    }
    updateNode(id, { [key]: value });
  }, [updateNode]);

  const promptFor = useCallback((node: Node): string => {
    const edge = edges.find((item) => item.target === node.id);
    const source = edge ? nodes.find((item) => item.id === edge.source) : undefined;
    return ((source?.data?.text as string) || (node.data.prompt as string) || "").trim();
  }, [edges, nodes]);

  const runImage = useCallback(async (id: string, opts: {
    prompt: string; model?: string; width: number; height: number; steps?: number; cfg?: number; seed?: number;
  }) => {
    const model = opts.model || models[0];
    if (!model) { updateNode(id, { status: "没有可用模型" }); return; }
    const seedValue = opts.seed ?? -1;
    const seed = seedValue >= 0 ? seedValue : Math.floor(Math.random() * 1e15);
    updateNode(id, { running: true, status: "提交中…" });
    try {
      const promptId = await submitPrompt(buildImageWorkflow({
        model, prompt: opts.prompt,
        width: opts.width, height: opts.height,
        steps: opts.steps ?? 28, cfg: opts.cfg ?? 6, seed,
      }));
      updateNode(id, { status: "排队中…" });
      for (let i = 0; i < 300; i += 1) {
        await sleep(1500);
        const image = await pollHistory(promptId);
        if (image) {
          updateNode(id, { image: viewUrl(image), status: "完成", running: false, seed });
          return;
        }
        updateNode(id, { status: `生成中… ${Math.round((i + 1) * 1.5)}s` });
      }
      throw new Error("超时（6 分钟）");
    } catch (error) {
      updateNode(id, { status: "失败：" + (error as Error).message, running: false });
    }
  }, [models, updateNode]);

  const runVideo = useCallback(async (id: string, opts: {
    prompt: string; width: number; height: number; length?: number; steps?: number; seed?: number;
  }) => {
    const seedValue = opts.seed ?? -1;
    const seed = seedValue >= 0 ? seedValue : Math.floor(Math.random() * 1e15);
    updateNode(id, { running: true, status: "提交中…（8190）" });
    try {
      const promptId = await submitPrompt(buildVideoWorkflow({
        prompt: opts.prompt,
        width: opts.width, height: opts.height,
        length: opts.length ?? 73, steps: opts.steps ?? 4, seed,
      }), "8190");
      updateNode(id, { status: "排队中…" });
      for (let i = 0; i < 900; i += 1) {
        await sleep(2000);
        const video = await pollHistory(promptId, "8190");
        if (video) {
          const duration = video.metadata?.duration ? " · " + video.metadata.duration.toFixed(1) + "s" : "";
          updateNode(id, { videoUrl: viewUrl(video, "8190"), status: "完成" + duration, running: false, seed });
          return;
        }
        updateNode(id, { status: `生成中… ${Math.round((i + 1) * 2)}s` });
      }
      throw new Error("超时（30 分钟）");
    } catch (error) {
      updateNode(id, { status: "失败：" + (error as Error).message, running: false });
    }
  }, [updateNode]);

  const onGenerateImage = useCallback((id: string) => {
    const node = nodes.find((item) => item.id === id);
    if (!node) return;
    const prompt = promptFor(node);
    if (!prompt) { updateNode(id, { status: "先写提示词（点选节点，在下方输入）" }); return; }
    const history = [...((node.data.history as string[]) || []), prompt].slice(-20);
    updateNode(id, { history });
    runImage(id, {
      prompt,
      model: node.data.model as string,
      width: (node.data.width as number) || 1024,
      height: (node.data.height as number) || 1024,
      steps: (node.data.steps as number) || 28,
      cfg: (node.data.cfg as number) ?? 6,
      seed: node.data.seed as number,
    });
  }, [nodes, promptFor, runImage, updateNode]);

  const onGenerateVideo = useCallback((id: string) => {
    const node = nodes.find((item) => item.id === id);
    if (!node) return;
    const prompt = promptFor(node);
    if (!prompt) { updateNode(id, { status: "先写提示词（点选节点，在下方输入）" }); return; }
    const history = [...((node.data.history as string[]) || []), prompt].slice(-20);
    updateNode(id, { history });
    runVideo(id, {
      prompt,
      width: (node.data.width as number) || 480,
      height: (node.data.height as number) || 864,
      length: (node.data.length as number) || 73,
      steps: (node.data.steps as number) || 4,
      seed: node.data.seed as number,
    });
  }, [nodes, promptFor, runVideo, updateNode]);

  const spawnFromNode = useCallback((type: "gen" | "video", sourceId: string, refImage: string) => {
    const source = nodes.find((item) => item.id === sourceId);
    const id = type + "-" + Date.now().toString(36);
    const data = type === "gen"
      ? { width: 1024, height: 1024, steps: 28, cfg: 6, seed: -1, brand: IMAGE_BRANDS[0], prompt: "", refImage }
      : { width: 480, height: 864, length: 73, steps: 4, seed: -1, brand: VIDEO_BRANDS[0], prompt: "", refImage };
    setNodes((current) => [...current, {
      id, type,
      position: { x: (source?.position.x || 0) + 320, y: (source?.position.y || 0) + 20 },
      data,
    }]);
    setEdges((current) => [...current, {
      id: "e-" + sourceId + "-" + id,
      source: sourceId,
      target: id,
      sourceHandle: "image",
    }]);
    showToast(type === "gen" ? "已从图片创建图片节点" : "已从图片创建视频节点");
  }, [nodes, setNodes, setEdges, showToast]);

  const displayNodes = useMemo(() => nodes.map((node) => {
    if (node.type === "prompt") return { ...node, data: { ...node.data, onChange: onChangeText } };
    if (node.type === "gen") return { ...node, data: { ...node.data, brands: IMAGE_BRANDS, models, onGenerate: onGenerateImage, onField } };
    if (node.type === "video") return { ...node, data: { ...node.data, brands: VIDEO_BRANDS, onGenerate: onGenerateVideo, onField } };
    if (node.type === "image") return { ...node, data: { ...node.data, onField, onSpawn: spawnFromNode } };
    return node;
  }), [nodes, onGenerateImage, onGenerateVideo, onField, onChangeText, spawnFromNode]);

  const onConnect = useCallback((connection: Connection) => {
    setEdges((current) => addEdge({ ...connection, id: "e-" + connection.source + "-" + connection.target }, current));
  }, [setEdges]);

  const addNode = useCallback((type: "prompt" | "gen" | "image" | "video", extra: Record<string, unknown> = {}) => {
    const id = type + "-" + Date.now().toString(36);
    const data = type === "prompt" ? { text: "" }
      : type === "gen" ? { width: 1024, height: 1024, steps: 28, cfg: 6, seed: -1, brand: IMAGE_BRANDS[0], prompt: "" }
      : type === "video" ? { width: 480, height: 864, length: 73, steps: 4, seed: -1, brand: VIDEO_BRANDS[0], prompt: "" }
      : { src: "" };
    setNodes((current) => [...current, {
      id, type,
      position: { x: 900 + (current.length % 4) * 50, y: 90 + (current.length % 4) * 50 },
      data: { ...data, ...extra },
    }]);
    return id;
  }, [setNodes]);

  const refCount = useMemo(() => nodes.filter((node) => node.type === "image").length, [nodes]);

  const imageModelOptions = useMemo(() => [
    ...IMAGE_BRANDS.map((name) => ({ value: "brand:" + name, label: name })),
    ...models.map((name) => ({ value: "local:" + name, label: "本地 · " + name.replace(/\.safetensors$/, "") })),
  ], [models]);

  const resolveImageModel = useCallback((value: string): { model: string; brand: string } => {
    if (value.startsWith("local:")) {
      const name = value.slice("local:".length);
      return { model: name, brand: "本地 · " + name.replace(/\.safetensors$/, "") };
    }
    return { model: models[0] || "", brand: value.slice("brand:".length) };
  }, [models]);

  const submitFromBar = useCallback(async () => {
    const prompt = barPrompt.trim();
    if (!prompt) { showToast("先写提示词"); return; }
    const [width, height] = barSize.split("x").map(Number);
    if (barMode === "image") {
      const resolved = resolveImageModel(barModel);
      if (!resolved.model) { showToast("没有可用模型"); return; }
      const id = addNode("gen", { width, height, model: resolved.model, brand: resolved.brand, prompt });
      await runImage(id, { prompt, model: resolved.model, width, height, steps: 28, cfg: 6, seed: -1 });
    } else {
      const brand = barModel.startsWith("local:") ? "本地 · H3（8190）" : barModel.slice("brand:".length);
      const id = addNode("video", { width, height, length: 73, steps: 4, brand, prompt });
      await runVideo(id, { prompt, width, height, length: 73, steps: 4, seed: -1 });
    }
    setBarPrompt("");
  }, [barPrompt, barSize, barMode, barModel, models, addNode, runImage, runVideo, showToast]);

  const switchProject = useCallback((id: string) => {
    const project = projects.find((item) => item.id === id);
    if (!project) return;
    setActiveId(id);
    setNodes(project.nodes.length ? project.nodes : makeInitialNodes());
    setEdges(project.edges.length ? project.edges : makeInitialEdges());
    setMenuOpen(false);
  }, [projects, setNodes, setEdges]);

  const newProject = useCallback(() => {
    const id = newProjectId();
    const project: Project = { id, name: "画布 " + (projects.length + 1), nodes: makeInitialNodes(), edges: makeInitialEdges(), updatedAt: Date.now() };
    setProjects((prev) => [...prev, project]);
    setActiveId(id);
    setNodes(project.nodes);
    setEdges(project.edges);
    setMenuOpen(false);
    showToast("已新建画布");
  }, [projects.length, setNodes, setEdges, showToast]);

  const renameProject = useCallback(() => {
    const name = window.prompt("画布名称", active.name);
    if (!name) return;
    setProjects((prev) => prev.map((project) => (project.id === activeId ? { ...project, name } : project)));
    setMenuOpen(false);
  }, [active.name, activeId]);

  const deleteProject = useCallback(() => {
    if (projects.length <= 1) { window.alert("至少保留一个画布"); return; }
    if (!window.confirm(`删除画布「${active.name}」？`)) return;
    const rest = projects.filter((project) => project.id !== activeId);
    setProjects(rest);
    setActiveId(rest[0].id);
    setNodes(rest[0].nodes.length ? rest[0].nodes : makeInitialNodes());
    setEdges(rest[0].edges.length ? rest[0].edges : makeInitialEdges());
    setMenuOpen(false);
  }, [projects, activeId, active.name, setNodes, setEdges]);

  const clearBoard = useCallback(() => {
    if (!window.confirm("清空当前画布？")) return;
    setNodes([]);
    setEdges([]);
    showToast("画布已清空");
  }, [setNodes, setEdges, showToast]);

  const sizes = barMode === "image" ? IMAGE_SIZES : VIDEO_SIZES;

  return (
    <div className="app">
      <header className="topbar">
        <div className="top-left">
          <span className="logo-dot" />
          <span className="brand">AI 画布</span>
          <span className="proj-wrap">
            <button className="chip" onClick={() => setMenuOpen((open) => !open)}>
              {active?.name || "画布"} <span className="caret">▾</span>
            </button>
            {menuOpen ? (
              <div className="proj-menu">
                {projects.map((project) => (
                  <button
                    key={project.id}
                    className={"proj-item" + (project.id === activeId ? " active" : "")}
                    onClick={() => switchProject(project.id)}
                  >
                    {project.name}
                  </button>
                ))}
                <div className="proj-sep" />
                <button className="proj-item" onClick={newProject}>＋ 新建画布</button>
                <button className="proj-item" onClick={renameProject}>重命名当前</button>
                <button className="proj-item danger" onClick={deleteProject}>删除当前</button>
              </div>
            ) : null}
          </span>
          <button className="chip ghost" onClick={newProject}>新版画布</button>
        </div>
        <div className="top-right">
          <button className="chip ghost">社区</button>
          <button className="chip ghost">分享</button>
        </div>
      </header>

      <aside className="rail">
        <button className="rail-btn primary" title="生成" onClick={() => setBarPrompt("")}>＋</button>
        <button className="rail-btn" title="加提示词节点" onClick={() => addNode("prompt")}>T</button>
        <button className="rail-btn" title="加图片节点" onClick={() => addNode("image")}>▣</button>
        <button className="rail-btn" title="清空" onClick={clearBoard}>⌫</button>
        <div className="rail-avatar">N</div>
      </aside>

      <div className="flow-wrap">
        <ReactFlow
          nodes={displayNodes}
          edges={edges}
          nodeTypes={nodeTypes}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onConnect={onConnect}
          fitView
          fitViewOptions={{ padding: 0.35 }}
          proOptions={{ hideAttribution: true }}
          minZoom={0.2}
          maxZoom={2.5}
        >
          <Background variant={BackgroundVariant.Dots} gap={24} size={1.2} color="rgba(255,255,255,.14)" />
          <Controls position="top-right" showInteractive={false} />
        </ReactFlow>
      </div>

      <div className="prompt-bar">
        <div className="pb-top">
          <span className="pb-chip">✦</span>
          <span className="pb-refs">参考图 {refCount} 张</span>
        </div>
        <textarea
          className="pb-input"
          value={barPrompt}
          onChange={(event) => setBarPrompt(event.target.value)}
          placeholder="描述任何你想要生成的内容，按 @ 引用素材，/ 呼出指令"
        />
        <div className="pb-bottom">
          <select className="pb-select" value={barMode} onChange={(event) => {
            const mode = event.target.value as "image" | "video";
            setBarMode(mode);
            setBarSize(mode === "image" ? "1024x1024" : "480x864");
            setBarModel("brand:" + (mode === "image" ? IMAGE_BRANDS[0] : VIDEO_BRANDS[0]));
          }}>
            <option value="image">图片</option>
            <option value="video">视频</option>
          </select>
          <select className="pb-select" value={barSize} onChange={(event) => setBarSize(event.target.value)}>
            {sizes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
          <select className="pb-select" value={barModel} onChange={(event) => setBarModel(event.target.value)}>
            {barMode === "image"
              ? imageModelOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)
              : [
                  ...VIDEO_BRANDS.map((name) => ({ value: "brand:" + name, label: name })),
                  { value: "local:h3", label: "本地 · H3（8190）" },
                ].map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
          </select>
          <button className="pb-send" onClick={submitFromBar} title="生成">↑</button>
        </div>
      </div>

      {toast ? <div className="toast">{toast}</div> : null}
    </div>
  );
}
