import { useEffect, useState } from "react";
import { Handle, Position, type NodeProps } from "@xyflow/react";

const SIZES = [
  ["1024x1024", "1024×1024"],
  ["832x1216", "832×1216 竖"],
  ["1216x832", "1216×832 横"],
  ["768x768", "768×768"],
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

  const status = (data.status as string) || "";
  const image = (data.image as string) || "";
  const onGenerate = data.onGenerate as ((id: string) => void) | undefined;
  const onField = data.onField as ((id: string, key: string, value: unknown) => void) | undefined;

  return (
    <div className={"node gen" + (selected ? " selected" : "")}>
      <div className="node-head"><span>生成</span></div>
      <div className="node-body">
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
          <label className="field">步数
            <input className="nodrag" type="number" value={steps} onChange={(event) => {
              setSteps(event.target.value);
              onField?.(id, "steps", Number(event.target.value) || 28);
            }} />
          </label>
          <label className="field">CFG
            <input className="nodrag" type="number" step="0.5" value={cfg} onChange={(event) => {
              setCfg(event.target.value);
              onField?.(id, "cfg", Number(event.target.value) || 6);
            }} />
          </label>
        </div>
        <label className="field">种子
          <input className="nodrag" type="number" value={seed} onChange={(event) => {
            setSeed(event.target.value);
            onField?.(id, "seed", Number(event.target.value));
          }} />
        </label>
        <button className="gen-btn nodrag" disabled={!!data.running} onClick={() => onGenerate?.(id)}>
          {data.running ? "生成中…" : "生成"}
        </button>
        <div className="gen-status">{status}</div>
        {image ? <img className="gen-image" src={image} alt="生成结果" /> : null}
      </div>
      <Handle type="target" position={Position.Left} id="text" />
    </div>
  );
}
