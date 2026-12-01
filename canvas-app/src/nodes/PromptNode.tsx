import { useState } from "react";
import { Handle, Position, type NodeProps } from "@xyflow/react";

export default function PromptNode({ id, data, selected }: NodeProps) {
  const [text, setText] = useState((data.text as string) || "");
  const onChange = data.onChange as ((id: string, text: string) => void) | undefined;

  return (
    <div className={"node prompt" + (selected ? " selected" : "")}>
      <div className="node-head"><span>提示词</span></div>
      <div className="node-body">
        <textarea
          className="nodrag"
          value={text}
          placeholder="正向提示词"
          onChange={(event) => {
            setText(event.target.value);
            onChange?.(id, event.target.value);
          }}
        />
      </div>
      <Handle type="source" position={Position.Right} id="text" />
    </div>
  );
}
