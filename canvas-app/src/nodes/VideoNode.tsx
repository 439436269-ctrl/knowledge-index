import { useState } from "react";
import { Handle, Position, type NodeProps } from "@xyflow/react";

const FRAMES = [
  [73, "3.0s"],
  [39, "1.6s"],
  [22, "0.9s"],
  [107, "4.5s"],
  [124, "5.2s"],
  [158, "6.6s"],
];

const SIZES = [
  ["480x864", "9:16 竖"],
  ["864x480", "16:9 横"],
  ["736x416", "16:9 小"],
  ["608x352", "16:9 最小"],
];

export default function VideoNode({ id, data, selected }: NodeProps) {
  const brands = (data.brands as string[]) || ["Seedance 1.5"];
  const [brand, setBrand] = useState((data.brand as string) || brands[0]);
  const [prompt, setPrompt] = useState((data.prompt as string) || "");
  const [size, setSize] = useState(`${data.width || 480}x${data.height || 864}`);
  const [length, setLength] = useState(String(data.length || 73));
  const [steps, setSteps] = useState(String(data.steps || 4));
  const [seed, setSeed] = useState(String(data.seed ?? -1));

  const running = !!data.running;
  const status = (data.status as string) || "";
  const video = (data.videoUrl as string) || "";
  const refImage = (data.refImage as string) || "";
  const history = (data.history as string[]) || [];
  const onGenerate = data.onGenerate as ((id: string) => void) | undefined;
  const onField = data.onField as ((id: string, key: string, value: unknown) => void) | undefined;

  return (
    <div className={"node video" + (selected ? " selected" : "")}>
      <div className="node-label">🎬 {brand}</div>
      {refImage ? (
        <div className="node-ref"><img src={refImage} alt="参考图" /><span>参考图</span></div>
      ) : null}
      <div className="node-canvas">
        {video ? (
          <video className="node-image" src={video} controls loop muted playsInline />
        ) : (
          <div className="node-placeholder">
            <span className="ph-icon">🎬</span>
            <em>{running ? "生成中…" : "视频生成"}</em>
          </div>
        )}
      </div>
      <div className="node-foot">
        <span className="node-status">{status}</span>
        <button className="node-run nodrag" disabled={running} onClick={() => onGenerate?.(id)}>
          {running ? "…" : "▶"}
        </button>
      </div>

      {selected ? (
        <div className="node-chat">
          <textarea
            className="chat-input nodrag"
            value={prompt}
            placeholder="描述镜头、动作、运镜与声音，例如：9:16 竖屏构图，海浪缓慢推近，远处海鸥掠过"
            onChange={(event) => {
              setPrompt(event.target.value);
              onField?.(id, "prompt", event.target.value);
            }}
          />
          <div className="chat-row">
            <select className="nodrag" value={brand.startsWith("本地") ? "local:h3" : "brand:" + brand} onChange={(event) => {
              const value = event.target.value;
              if (value.startsWith("local:")) {
                setBrand("本地 · H3（8190）");
                onField?.(id, "brand", "本地 · H3（8190）");
              } else {
                const name = value.slice("brand:".length);
                setBrand(name);
                onField?.(id, "brand", name);
              }
            }}>
              <optgroup label="自家模型">
                {brands.map((name) => <option key={name} value={"brand:" + name}>{name}</option>)}
              </optgroup>
              <optgroup label="本地模型">
                <option value="local:h3">本地 · H3（8190）</option>
              </optgroup>
            </select>
            <select className="nodrag" value={size} onChange={(event) => {
              const [w, h] = event.target.value.split("x").map(Number);
              setSize(event.target.value);
              onField?.(id, "size", { width: w, height: h });
            }}>
              {SIZES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <select className="nodrag" value={length} onChange={(event) => {
              setLength(event.target.value);
              onField?.(id, "length", Number(event.target.value));
            }}>
              {FRAMES.map(([value, label]) => <option key={String(value)} value={String(value)}>{label}</option>)}
            </select>
            <button className="nodrag chat-send" disabled={running} onClick={() => onGenerate?.(id)}>↑</button>
          </div>
          <details className="node-params nodrag">
            <summary>步数 / 种子</summary>
            <div className="row">
              <label className="field">步数<input className="nodrag" type="number" value={steps} onChange={(event) => {
                setSteps(event.target.value);
                onField?.(id, "steps", Number(event.target.value) || 4);
              }} /></label>
              <label className="field">种子<input className="nodrag" type="number" value={seed} onChange={(event) => {
                setSeed(event.target.value);
                onField?.(id, "seed", Number(event.target.value));
              }} /></label>
            </div>
          </details>
          {history.length ? (
            <div className="chat-history">
              {history.slice(-3).map((item, index) => (
                <button key={index} className="chat-history-item nodrag" onClick={() => {
                  setPrompt(item);
                  onField?.(id, "prompt", item);
                }}>{item}</button>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      <Handle type="target" position={Position.Left} id="text" />
    </div>
  );
}
