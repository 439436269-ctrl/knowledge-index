import { useState } from "react";
import { Handle, Position, type NodeProps } from "@xyflow/react";
import { viewUrl } from "../api";

export default function ImageNode({ id, data, selected }: NodeProps) {
  const [src, setSrc] = useState((data.src as string) || "");
  const [url, setUrl] = useState((data.src as string)?.startsWith("data:") ? "" : ((data.src as string) || ""));
  const onField = data.onField as ((id: string, key: string, value: unknown) => void) | undefined;

  const update = (value: string) => {
    setSrc(value);
    onField?.(id, "src", value);
  };

  const readFile = (file: File) => {
    const form = new FormData();
    form.append("image", file);
    form.append("overwrite", "true");
    fetch("/api/upload/image", { method: "POST", body: form })
      .then((res) => res.json())
      .then((data: { name?: string; subfolder?: string }) => {
        if (data && data.name) {
          update(viewUrl({ filename: data.name, subfolder: data.subfolder || "", type: "input" }));
        } else {
          fallback(file);
        }
      })
      .catch(() => fallback(file));
  };

  const fallback = (file: File) => {
    const reader = new FileReader();
    reader.onload = () => update(String(reader.result));
    reader.readAsDataURL(file);
  };

  return (
    <div
      className={"node image" + (selected ? " selected" : "")}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        event.preventDefault();
        const file = event.dataTransfer.files?.[0];
        if (file && file.type.startsWith("image/")) readFile(file);
      }}
    >
      <div className="node-head"><span>图片 / 素材</span></div>
      <div className="node-body">
        {src ? <img className="gen-image" src={src} alt="素材" /> : <div className="image-empty">把图片拖进来，或粘贴 URL</div>}
        <label className="field">图片 URL
          <input
            className="nodrag"
            value={url}
            placeholder="https://… 或 /api/comfy/…"
            onChange={(event) => {
              setUrl(event.target.value);
              if (!event.target.value.startsWith("data:")) update(event.target.value);
            }}
          />
        </label>
        <label className="field">本地文件（任意大小）
          <input
            className="nodrag"
            type="file"
            accept="image/*"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) readFile(file);
            }}
          />
        </label>
      </div>
      <Handle type="source" position={Position.Right} id="image" />
    </div>
  );
}
