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
  const [size, setSize] = useState(`${data.width || 480}x${data.height || 864}`);
  const [length, setLength] = useState(String(data.length || 73));
  const [steps, setSteps] = useState(String(data.steps || 4));
  const [seed, setSeed] = useState(String(data.seed ?? -1));

  const running = !!data.running;
  const status = (data.status as string) || "";
  const video = (data.videoUrl as string) || "";
  const brand = (data.brand as string) || "Seedance 1.5";
  const onGenerate = data.onGenerate as ((id: string) => void) | undefined;
  const onField = data.onField as ((id: string, key: string, value: unknown) => void) | undefined;

  return (
    <div className={"node video" + (selected ? " selected" : "")}>
      <div className="node-label">🎬 {brand}</div>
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
      <details className="node-params nodrag">
        <summary>参数</summary>
        <label className="field">尺寸
          <select className="nodrag" value={size} onChange={(event) => {
            const [w, h] = event.target.value.split("x").map(Number);
            setSize(event.target.value);
            onField?.(id, "size", { width: w, height: h });
          }}>
            {SIZES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <div className="row">
          <label className="field">时长
            <select className="nodrag" value={length} onChange={(event) => {
              setLength(event.target.value);
              onField?.(id, "length", Number(event.target.value));
            }}>
              {FRAMES.map(([value, label]) => <option key={String(value)} value={String(value)}>{label}</option>)}
            </select>
          </label>
          <label className="field">步数<input className="nodrag" type="number" value={steps} onChange={(event) => {
            setSteps(event.target.value);
            onField?.(id, "steps", Number(event.target.value) || 4);
          }} /></label>
        </div>
        <label className="field">种子<input className="nodrag" type="number" value={seed} onChange={(event) => {
          setSeed(event.target.value);
          onField?.(id, "seed", Number(event.target.value));
        }} /></label>
      </details>
      <Handle type="target" position={Position.Left} id="text" />
    </div>
  );
}
