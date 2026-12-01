export type ImageOut = { filename: string; subfolder?: string; type?: string };

export function viewUrl(image: ImageOut): string {
  const query = new URLSearchParams({
    filename: image.filename,
    subfolder: image.subfolder || "",
    type: image.type || "output",
  });
  return `/api/comfy/view?${query.toString()}`;
}

export async function fetchModels(): Promise<string[]> {
  try {
    const res = await fetch("/api/comfy/models");
    const data = await res.json();
    return data.checkpoints || [];
  } catch {
    return [];
  }
}

export async function submitPrompt(workflow: Record<string, unknown>): Promise<string> {
  const res = await fetch("/api/comfy/prompt", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt: workflow, client_id: "canvas-" + Math.random().toString(36).slice(2) }),
  });
  const data = await res.json();
  if (data.error) throw new Error(data.error.message || JSON.stringify(data.error));
  if (!data.prompt_id) throw new Error("没有 prompt_id");
  return data.prompt_id as string;
}

export async function pollHistory(promptId: string): Promise<ImageOut | null> {
  const res = await fetch("/api/comfy/history/" + encodeURIComponent(promptId));
  const hist = await res.json();
  const item = hist[promptId];
  if (!item) return null;
  if (item.status && item.status.status_str === "error") throw new Error("ComfyUI 执行失败");
  const outputs = item.outputs || {};
  for (const key of Object.keys(outputs)) {
    const images = outputs[key].images;
    if (images && images.length) return images[0] as ImageOut;
  }
  return null;
}

export function buildWorkflow(opts: {
  model: string;
  prompt: string;
  negative?: string;
  width: number;
  height: number;
  steps: number;
  cfg: number;
  seed: number;
}): Record<string, unknown> {
  const negative = opts.negative || "lowres, bad anatomy, bad hands, watermark";
  return {
    "1": { class_type: "CheckpointLoaderSimple", inputs: { ckpt_name: opts.model } },
    "2": { class_type: "CLIPTextEncode", inputs: { text: opts.prompt, clip: ["1", 1] } },
    "3": { class_type: "CLIPTextEncode", inputs: { text: negative, clip: ["1", 1] } },
    "4": { class_type: "EmptyLatentImage", inputs: { width: opts.width, height: opts.height, batch_size: 1 } },
    "5": { class_type: "KSampler", inputs: {
      seed: opts.seed, steps: opts.steps, cfg: opts.cfg,
      sampler_name: "euler", scheduler: "normal", denoise: 1,
      model: ["1", 0], positive: ["2", 0], negative: ["3", 0], latent_image: ["4", 0],
    } },
    "6": { class_type: "VAEDecode", inputs: { samples: ["5", 0], vae: ["1", 2] } },
    "7": { class_type: "SaveImage", inputs: { filename_prefix: "canvas", images: ["6", 0] } },
  };
}

export function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
