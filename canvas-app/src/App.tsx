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

const makeInitialNodes = (): Node[] => [
  { id: "p1", type: "prompt", position: { x: 120, y: 170 }, data: { text: "1girl, solo, illustration, best quality, detailed eyes, cherry blossoms" } },
  { id: "g1", type: "gen", position: { x: 520, y: 120 }, data: { width: 1024, height: 1024, steps: 28, cfg: 6, seed: -1 } },
  { id: "v1", type: "video", position: { x: 520, y: 560 }, data: { width: 480, height: 864, length: 73, steps: 4, seed: -1 } },
];

const makeInitialEdges = (): Edge[] => [
  { id: "e-p1-g1", source: "p1", target: "g1", sourceHandle: "text" },
  { id: "e-p1-v1", source: "p1", target: "v1", sourceHandle: "text" },
];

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

  const promptFor = useCallback((nodeId: string): string => {
    const edge = edges.find((item) => item.target === nodeId);
    const source = edge ? nodes.find((node) => node.id === edge.source) : undefined;
    return ((source?.data?.text as string) || "").trim();
  }, [edges, nodes]);

  const onGenerateImage = useCallback(async (id: string) => {
    const node = nodes.find((item) => item.id === id);
    if (!node) return;
    const prompt = promptFor(id);
    if (!prompt) { updateNode(id, { status: "提示词为空（从提示词节点连线）" }); return; }
    const model = (node.data.model as string) || models[0];
    if (!model) { updateNode(id, { status: "没有可用模型" }); return; }
    const seedValue = (node.data.seed as number) ?? -1;
    const seed = seedValue >= 0 ? seedValue : Math.floor(Math.random() * 1e15);
    updateNode(id, { running: true, status: "提交中…" });
    try {
      const promptId = await submitPrompt(buildImageWorkflow({
        model, prompt,
        width: (node.data.width as number) || 1024,
        height: (node.data.height as number) || 1024,
        steps: (node.data.steps as number) || 28,
        cfg: (node.data.cfg as number) ?? 6,
        seed,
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
  }, [nodes, models, promptFor, updateNode]);

  const onGenerateVideo = useCallback(async (id: string) => {
    const node = nodes.find((item) => item.id === id);
    if (!node) return;
    const prompt = promptFor(id);
    if (!prompt) { updateNode(id, { status: "提示词为空（从提示词节点连线）" }); return; }
    const seedValue = (node.data.seed as number) ?? -1;
    const seed = seedValue >= 0 ? seedValue : Math.floor(Math.random() * 1e15);
    updateNode(id, { running: true, status: "提交中…（8190）" });
    try {
      const promptId = await submitPrompt(buildVideoWorkflow({
        prompt,
        width: (node.data.width as number) || 480,
        height: (node.data.height as number) || 864,
        length: (node.data.length as number) || 73,
        steps: (node.data.steps as number) || 4,
        seed,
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
  }, [nodes, promptFor, updateNode]);

  const displayNodes = useMemo(() => nodes.map((node) => {
    if (node.type === "prompt") return { ...node, data: { ...node.data, onChange: onChangeText } };
    if (node.type === "gen") return { ...node, data: { ...node.data, models, onGenerate: onGenerateImage, onField } };
    if (node.type === "video") return { ...node, data: { ...node.data, onGenerate: onGenerateVideo, onField } };
    if (node.type === "image") return { ...node, data: { ...node.data, onField } };
    return node;
  }), [nodes, models, onGenerateImage, onGenerateVideo, onField, onChangeText]);

  const onConnect = useCallback((connection: Connection) => {
    setEdges((current) => addEdge({ ...connection, id: "e-" + connection.source + "-" + connection.target }, current));
  }, [setEdges]);

  const addNode = useCallback((type: "prompt" | "gen" | "image" | "video") => {
    const id = type + "-" + Date.now().toString(36);
    const data = type === "prompt" ? { text: "" }
      : type === "gen" ? { width: 1024, height: 1024, steps: 28, cfg: 6, seed: -1 }
      : type === "video" ? { width: 480, height: 864, length: 73, steps: 4, seed: -1 }
      : { src: "" };
    setNodes((current) => [...current, { id, type, position: { x: 160 + current.length * 40, y: 120 + current.length * 30 }, data }]);
    showToast("已加节点");
  }, [setNodes, showToast]);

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
          <button className="chip ghost" onClick={() => addNode("video")}>＋ 视频节点</button>
        </div>
        <div className="top-right">
          <span className="chip energy">⚡ 200</span>
          <button className="chip ghost">社区</button>
          <button className="chip ghost">分享</button>
        </div>
      </header>

      <aside className="rail">
        <button className="rail-btn primary" title="加生成节点" onClick={() => addNode("gen")}>＋</button>
        <button className="rail-btn" title="加视频节点" onClick={() => addNode("video")}>▶</button>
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
          <Controls position="bottom-center" showInteractive={false} />
        </ReactFlow>
      </div>

      {toast ? <div className="toast">{toast}</div> : null}
    </div>
  );
}
