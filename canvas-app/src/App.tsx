import { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
import { buildWorkflow, fetchModels, pollHistory, sleep, submitPrompt, viewUrl } from "./api";
import PromptNode from "./nodes/PromptNode";
import GenNode from "./nodes/GenNode";

const STORE = "canvas.flow.v1";

const nodeTypes = { prompt: PromptNode, gen: GenNode };

const initialNodes: Node[] = [
  { id: "p1", type: "prompt", position: { x: 120, y: 170 }, data: { text: "1girl, solo, illustration, best quality, detailed eyes, cherry blossoms" } },
  { id: "g1", type: "gen", position: { x: 520, y: 120 }, data: { width: 1024, height: 1024, steps: 28, cfg: 6, seed: -1 } },
];

const initialEdges: Edge[] = [{ id: "e-p1-g1", source: "p1", target: "g1", sourceHandle: "text" }];

export default function App() {
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>(initialNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initialEdges);
  const [models, setModels] = useState<string[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [toast, setToast] = useState("");
  const toastTimer = useRef<number | undefined>(undefined);

  const showToast = useCallback((text: string) => {
    setToast(text);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(""), 1800);
  }, []);

  const updateNode = useCallback((id: string, patch: Record<string, unknown>) => {
    setNodes((current) => current.map((node) => (node.id === id ? { ...node, data: { ...node.data, ...patch } } : node)));
  }, [setNodes]);

  const onChangeText = useCallback((id: string, text: string) => updateNode(id, { text }), [updateNode]);
  const onField = useCallback((id: string, key: string, value: unknown) => updateNode(id, { [key]: value }), [updateNode]);

  useEffect(() => {
    fetchModels().then(setModels);
  }, []);

  useEffect(() => {
    if (loaded) return;
    try {
      const raw = localStorage.getItem(STORE);
      if (raw) {
        const data = JSON.parse(raw);
        if (Array.isArray(data.nodes) && data.nodes.length) setNodes(data.nodes);
        if (Array.isArray(data.edges)) setEdges(data.edges);
      }
    } catch { /* ignore */ }
    setLoaded(true);
  }, [loaded, setNodes, setEdges]);

  useEffect(() => {
    if (!loaded) return;
    try {
      localStorage.setItem(STORE, JSON.stringify({ nodes, edges }));
    } catch { /* ignore */ }
  }, [nodes, edges, loaded]);

  const onGenerate = useCallback(async (id: string) => {
    const gen = nodes.find((node) => node.id === id);
    if (!gen) return;
    const edge = edges.find((item) => item.target === id);
    const source = edge ? nodes.find((node) => node.id === edge.source) : undefined;
    const prompt = ((source?.data?.text as string) || "").trim();
    if (!prompt) {
      updateNode(id, { status: "提示词为空（从提示词节点连一条线到生成节点）" });
      return;
    }
    const model = (gen.data.model as string) || models[0];
    if (!model) {
      updateNode(id, { status: "没有可用模型" });
      return;
    }
    const seedValue = (gen.data.seed as number) ?? -1;
    const seed = seedValue >= 0 ? seedValue : Math.floor(Math.random() * 1e15);
    const width = (gen.data.width as number) || 1024;
    const height = (gen.data.height as number) || 1024;
    updateNode(id, { running: true, status: "提交中…" });
    try {
      const promptId = await submitPrompt(buildWorkflow({
        model, prompt, width, height,
        steps: (gen.data.steps as number) || 28,
        cfg: (gen.data.cfg as number) ?? 6,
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
  }, [nodes, edges, models, updateNode]);

  const displayNodes = useMemo(() => nodes.map((node) => {
    if (node.type === "prompt") return { ...node, data: { ...node.data, onChange: onChangeText } };
    if (node.type === "gen") return { ...node, data: { ...node.data, models, onGenerate, onField } };
    return node;
  }), [nodes, models, onGenerate, onField, onChangeText]);

  const onConnect = useCallback((connection: Connection) => {
    setEdges((current) => addEdge({ ...connection, id: "e-" + connection.source + "-" + connection.target }, current));
  }, [setEdges]);

  const addNode = useCallback((type: "prompt" | "gen") => {
    const id = type + "-" + Date.now().toString(36);
    setNodes((current) => [
      ...current,
      {
        id,
        type,
        position: { x: 160 + current.length * 40, y: 120 + current.length * 30 },
        data: type === "prompt" ? { text: "" } : { width: 1024, height: 1024, steps: 28, cfg: 6, seed: -1 },
      },
    ]);
    showToast(type === "prompt" ? "已加提示词节点" : "已加生成节点");
  }, [setNodes, showToast]);

  const resetView = useCallback(() => {
    setNodes((current) => current.map((node) => ({ ...node })));
    showToast("视图已重置");
  }, [setNodes, showToast]);

  const clearBoard = useCallback(() => {
    if (!window.confirm("清空画布？")) return;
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
          <button className="chip">自由练习 <span className="caret">▾</span></button>
          <button className="chip ghost">新版画布</button>
        </div>
        <div className="top-right">
          <span className="chip energy">⚡ 200</span>
          <button className="chip ghost">社区</button>
          <button className="chip ghost">分享</button>
        </div>
      </header>

      <aside className="rail">
        <button className="rail-btn primary" title="加生成节点" onClick={() => addNode("gen")}>＋</button>
        <button className="rail-btn" title="加提示词节点" onClick={() => addNode("prompt")}>T</button>
        <button className="rail-btn" title="重置视图" onClick={resetView}>⌖</button>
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
