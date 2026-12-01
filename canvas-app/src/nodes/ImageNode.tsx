import { useEffect, useState } from "react";
import { Handle, Position, type NodeProps } from "@xyflow/react";
import { viewUrl } from "../api";

export default function ImageNode({ id, data, selected }: NodeProps) {
  const [src, setSrc] = useState((data.src as string) || "");
  const [url, setUrl] = useState((data.src as string)?.startsWith("data:") ? "" : ((data.src as string) || ""));
  const [menuOpen, setMenuOpen] = useState(false);
  const onField = data.onField as ((id: string, key: string, value: unknown) => void) | undefined;
  const onSpawn = data.onSpawn as ((type: "gen" | "video", sourceId: string, src: string) => void) | undefined;

  useEffect(() => {
    if (!menuOpen) return;
    const onUp = (event: PointerEvent) => {
      const hit = document.elementFromPoint(event.clientX, event.clientY);
      const target = hit?.closest("[data-spawn]");
      const type = target?.getAttribute("data-spawn");
      if (type === "gen" || type === "video") onSpawn?.(type, id, src);
      if (!hit?.closest(".spawn-btn")) setMenuOpen(false);
    };
    window.addEventListener("pointerup", onUp);
    return () => window.removeEventListener("pointerup", onUp);
  }, [menuOpen, onSpawn, id, src]);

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
      .then((payload: { name?: string; subfolder?: string }) => {
        if (payload && payload.name) {
          update(viewUrl({ filename: payload.name, subfolder: payload.subfolder || "", type: "input" }));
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

  const name = (() => {
    if (!src) return "图片 / 素材";
    if (src.startsWith("data:")) return "上传的图片";
    try {
      const parsed = new URL(src, window.location.origin);
      return decodeURIComponent(parsed.searchParams.get("filename") || "图片 / 素材");
    } catch {
      return "图片 / 素材";
    }
  })();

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
      <div className="node-label">🖼 {name}</div>
      <div className="node-canvas">
        {src ? (
          <img className="node-image" src={src} alt={name} />
        ) : (
          <div className="node-placeholder">
            <span className="ph-icon">🖼</span>
            <em>把图片拖进来</em>
          </div>
        )}
      </div>
      {selected ? (
        <div className="node-chat">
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
      ) : null}

      <div className="spawn">
        <button
          className="spawn-btn nodrag"
          title="从这里生成图片 / 视频"
          onPointerDown={(event) => { event.stopPropagation(); setMenuOpen(true); }}
          onPointerUp={(event) => event.stopPropagation()}
        >＋</button>
        {menuOpen ? (
          <div className="spawn-menu">
            <button className="spawn-item" data-spawn="gen">🖼 图片生成</button>
            <button className="spawn-item" data-spawn="video">🎬 视频生成</button>
          </div>
        ) : null}
      </div>

      <Handle type="source" position={Position.Right} id="image" />
    </div>
  );
}
