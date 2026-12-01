import { useState } from "react";
import { Handle, Position, type NodeProps } from "@xyflow/react";

const FRAMES = [
  [73, "73 帧 · 3.0s"],
  [39, "39 帧 · 1.6s"],
  [22, "22 帧 · 0.9s"],
  [107, "107 帧 · 4.5s"],
  [124, "124 帧 · 5.2s"],
  [158, "158 帧 · 6.6s"],
];

const SIZES = [
  ["480x864", "480×864 竖"],
  ["864x480", "864×480 横"],
  ["736x416", "736×416 横"],
  ["608x352", "608×352 小横"],
];

export default function VideoNode({ id, data, selected }: NodeProps) {
  const [size, setSize] = useState(`${data.width || 480}x${data.height || 864}`);
  const [length, setLength] = useState(String(data.length || 73));
  const [steps, setSteps] = useState(String(data.steps || 4));
  const [seed, setSeed] = useState(String(data.seed ?? -1));

  const running = !!data.running;
  const status = (data.status as string) || "";
  const video = (data.videoUrl as string) || "";
  const onGenerate = data.onGenerate as ((id: string) => void) | undefined;
  const onField = data.onField as ((id: string, key: string, value: unknown) => void) | undefined;

  return (
    <div className={"node video" + (selected ? " selected" : "")}>
      <div className="node-head"><span>生成视频 · H3</span></div>
      <div className="node-body">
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
          <label className="field">帧数
            <select className="nodrag" value={length} onChange={(event) => {
              setLength(event.target.value);
              onField?.(id, "length", Number(event.target.value));
            }}>
              {FRAMES.map(([value, label]) => <option key={String(value)} value={String(value)}>{label}</option>)}
            </select>
          </label>
          <label className="field">步数
            <input className="nodrag" type="number" value={steps} onChange={(event) => {
              setSteps(event.target.value);
              onField?.(id, "steps", Number(event.target.value) || 4);
            }} />
          </label>
        </div>
        <label className="field">种子
          <input className="nodrag" type="number" value={seed} onChange={(event) => {
            setSeed(event.target.value);
            onField?.(id, "seed", Number(event.target.value));
          }} />
        </label>
        <button className="gen-btn nodrag" disabled={running} onClick={() => onGenerate?.(id)}>
          {running ? "生成中…" : "生成视频"}
        </button>
        <div className="gen-status">{status}</div>
        {video ? <video className="gen-image" src={video} controls loop muted playsInline /> : null}
      </div>
      <Handle type="target" position={Position.Left} id="text" />
    </div>
  );
}
