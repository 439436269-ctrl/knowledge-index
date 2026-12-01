import { useEffect, useState } from "react";
import { Handle, Position, type NodeProps } from "@xyflow/react";

const SIZES = [
  ["1024x1024", "1:1 · 1K"],
  ["832x1216", "3:4 竖"],
  ["1216x832", "4:3 横"],
  ["768x768", "1:1 · 768"],
];

export default function GenNode({ id, data, selected }: NodeProps) {
  const models = (data.models as string[]) || [];
  const [model, setModel] = useState((data.model as string) || "");
  const [size, setSize] = useState(`${data.width || 1024}x${data.height || 1024}`);
  const [steps, setSteps] = useState(String(data.steps || 28));
  const [cfg, setCfg] = useState(String(data.cfg ?? 6));
  const [seed, setSeed] = useState(String(data.seed ?? -1));

  useEffect(() => {
    if (!model && models.length) setModel(models[0]);
  }, [models, model]);

  const image = (data.image as string) || "";
  const status = (data.status as string) || "";
  const running = !!data.running;
  const onGenerate = data.onGenerate as ((id: string) => void) | undefined;
  const onField = data.onField as ((id: string, key: string, value: unknown) => void) | undefined;

  return (
    <div className={"node gen" + (selected ? " selected" : "")}>
      <div className="node-label">🖼 图片生成</div>
      <div className="node-canvas">
        {image ? (
          <img className="node-image" src={image} alt="生成结果" />
        ) : (
          <div className="node-placeholder">
            <span className="ph-icon">🖼</span>
            <em>{running ? "生成中…" : "图片生成"}</em>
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
        <label className="field">模型
          <select className="nodrag" value={model} onChange={(event) => {
            setModel(event.target.value);
            onField?.(id, "model", event.target.value);
          }}>
            {models.map((name) => <option key={name} value={name}>{name.replace(/\.safetensors$/, "")}</option>)}
          </select>
        </label>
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
          <label className="field">步数<input className="nodrag" type="number" value={steps} onChange={(event) => {
            setSteps(event.target.value);
            onField?.(id, "steps", Number(event.target.value) || 28);
          }} /></label>
          <label className="field">CFG<input className="nodrag" type="number" step="0.5" value={cfg} onChange={(event) => {
            setCfg(event.target.value);
            onField?.(id, "cfg", Number(event.target.value) || 6);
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
