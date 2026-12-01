export type ImageOut = {
  filename: string;
  subfolder?: string;
  type?: string;
  metadata?: { kind?: string; width?: number; height?: number; duration?: number; fps?: number; frame_count?: number };
};

export function viewUrl(image: ImageOut, port = "8188"): string {
  const query = new URLSearchParams({
    filename: image.filename,
    subfolder: image.subfolder || "",
    type: image.type || "output",
  });
  return `/api/comfy/${port}/view?${query.toString()}`;
}

export async function fetchModels(port = "8188"): Promise<string[]> {
  try {
    const res = await fetch(`/api/comfy/${port}/models`);
    const data = await res.json();
    return data.checkpoints || [];
  } catch {
    return [];
  }
}

export async function submitPrompt(workflow: Record<string, unknown>, port = "8188"): Promise<string> {
  const res = await fetch(`/api/comfy/${port}/prompt`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt: workflow, client_id: "canvas-" + Math.random().toString(36).slice(2) }),
  });
  const data = await res.json();
  if (data.error) throw new Error(data.error.message || JSON.stringify(data.error));
  if (!data.prompt_id) throw new Error("没有 prompt_id");
  return data.prompt_id as string;
}

export async function pollHistory(promptId: string, port = "8188"): Promise<ImageOut | null> {
  const res = await fetch(`/api/comfy/${port}/history/${encodeURIComponent(promptId)}`);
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

export function buildImageWorkflow(opts: {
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

/** H3 文生视频（8190）。工作流与 skill h3-t2v 的脚本一致。 */
export function buildVideoWorkflow(opts: {
  prompt: string;
  width: number;
  height: number;
  length: number;
  steps: number;
  seed: number;
}): Record<string, unknown> {
  return {
    "1": { class_type: "UNETLoader", inputs: { unet_name: "minimax_h3_fl2va_int8_convrot.safetensors", weight_dtype: "default" } },
    "2": { class_type: "CLIPLoader", inputs: { clip_name: "qwen3vl_32b_minimax_h3_int8_convrot.safetensors", type: "minimax" } },
    "3": { class_type: "VAELoader", inputs: { vae_name: "minimax_h3_video_vae_fp16.safetensors" } },
    "4": { class_type: "VAELoader", inputs: { vae_name: "minimax_h3_audio_vae_fp32.safetensors" } },
    "5": { class_type: "LoraLoaderModelOnly", inputs: { model: ["1", 0], lora_name: "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors", strength_model: 1.0 } },
    "6": { class_type: "MiniMaxH3ImageToVideo", inputs: { clip: ["2", 0], vae: ["3", 0], prompt: opts.prompt, width: opts.width, height: opts.height, length: opts.length } },
    "7": { class_type: "KSamplerSelect", inputs: { sampler_name: "res_multistep" } },
    "8": { class_type: "BasicScheduler", inputs: { model: ["5", 0], scheduler: "simple", steps: opts.steps, denoise: 1.0 } },
    "9": { class_type: "RandomNoise", inputs: { noise_seed: opts.seed } },
    "10": { class_type: "BasicGuider", inputs: { model: ["5", 0], conditioning: ["6", 0] } },
    "11": { class_type: "SamplerCustomAdvanced", inputs: { noise: ["9", 0], guider: ["10", 0], sampler: ["7", 0], sigmas: ["8", 0], latent_image: ["6", 1] } },
    "12": { class_type: "VAEDecode", inputs: { samples: ["11", 0], vae: ["3", 0] } },
    "13": { class_type: "VAEDecodeAudio", inputs: { samples: ["11", 0], vae: ["4", 0] } },
    "14": { class_type: "CreateVideo", inputs: { images: ["12", 0], audio: ["13", 0], fps: 24 } },
    "15": { class_type: "SaveVideo", inputs: { video: ["14", 0], filename_prefix: "video/canvas", format: "auto", codec: "auto" } },
  };
}

export function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
