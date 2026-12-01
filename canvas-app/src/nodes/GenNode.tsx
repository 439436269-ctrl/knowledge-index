import { useState } from "react";
import { Handle, Position, type NodeProps } from "@xyflow/react";

const SIZES = [
  ["1024x1024", "1:1 · 1K"],
  ["832x1216", "3:4 竖"],
  ["1216x832", "4:3 横"],
  ["768x768", "1:1 · 768"],
];

export default function GenNode({ id, data, selected }: NodeProps) {
  const brands = (data.brands as string[]) || ["Seedream 5.5"];
  const localModels = (data.models as string[]) || [];
  const [brand, setBrand] = useState((data.brand as string) || brands[0]);
  const [prompt, setPrompt] = useState((data.prompt as string) || "");
  const [size, setSize] = useState(`${data.width || 1024}x${data.height || 1024}`);
  const [steps, setSteps] = useState(String(data.steps || 28));
  const [cfg, setCfg] = useState(String(data.cfg ?? 6));
  const [seed, setSeed] = useState(String(data.seed ?? -1));

  const image = (data.image as string) || "";
  const refImage = (data.refImage as string) || "";
  const status = (data.status as string) || "";
  const running = !!data.running;
  const history = (data.history as string[]) || [];
  const onGenerate = data.onGenerate as ((id: string) => void) | undefined;
  const onField = data.onField as ((id: string, key: string, value: unknown) => void) | undefined;

  return (
    <div className={"node gen" + (selected ? " selected" : "")}>
      <div className="node-label">🖼 {brand}</div>
      {refImage ? (
        <div className="node-ref"><img src={refImage} alt="参考图" /><span>参考图</span></div>
      ) : null}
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

      {selected ? (
        <div className="node-chat">
          <textarea
            className="chat-input nodrag"
            value={prompt}
            placeholder="描述任何你想要生成的内容，按 @ 引用素材，/ 呼出指令"
            onChange={(event) => {
              setPrompt(event.target.value);
              onField?.(id, "prompt", event.target.value);
            }}
          />
          <div className="chat-row">
            <select className="nodrag" value={brand.startsWith("本地") ? "local:" + ((data.model as string) || "") : "brand:" + brand} onChange={(event) => {
              const value = event.target.value;
              if (value.startsWith("local:")) {
                const name = value.slice("local:".length);
                setBrand("本地 · " + name.replace(/\.safetensors$/, ""));
                onField?.(id, "model", name);
                onField?.(id, "brand", "本地 · " + name.replace(/\.safetensors$/, ""));
              } else {
                const name = value.slice("brand:".length);
                setBrand(name);
                onField?.(id, "brand", name);
                onField?.(id, "model", localModels[0] || "");
              }
            }}>
              <optgroup label="自家模型">
                {brands.map((name) => <option key={name} value={"brand:" + name}>{name}</option>)}
              </optgroup>
              <optgroup label="本地模型">
                {localModels.map((name) => (
                  <option key={name} value={"local:" + name}>本地 · {name.replace(/\.safetensors$/, "")}</option>
                ))}
              </optgroup>
            </select>
            <select className="nodrag" value={size} onChange={(event) => {
              const [w, h] = event.target.value.split("x").map(Number);
              setSize(event.target.value);
              onField?.(id, "size", { width: w, height: h });
            }}>
              {SIZES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <input className="nodrag chat-seed" type="number" value={seed} title="种子"
              onChange={(event) => {
                setSeed(event.target.value);
                onField?.(id, "seed", Number(event.target.value));
              }} />
            <button className="nodrag chat-send" disabled={running} onClick={() => onGenerate?.(id)}>↑</button>
          </div>
          <details className="node-params nodrag">
            <summary>步数 / CFG</summary>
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
