import type { Edge, Node } from "@xyflow/react";

export type Project = {
  id: string;
  name: string;
  nodes: Node[];
  edges: Edge[];
  updatedAt: number;
};

export type ProjectsState = {
  active: string;
  projects: Project[];
};

const KEY = "canvas.projects.v1";
const LEGACY = "canvas.flow.v1";

export function newProjectId(): string {
  return "p-" + Date.now().toString(36);
}

export function loadProjects(): ProjectsState {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) {
      const data = JSON.parse(raw) as ProjectsState;
      if (data && Array.isArray(data.projects) && data.projects.length) {
        if (!data.projects.some((p) => p.id === data.active)) data.active = data.projects[0].id;
        return data;
      }
    }
  } catch { /* ignore */ }
  // 迁移旧版单画布
  try {
    const legacy = localStorage.getItem(LEGACY);
    if (legacy) {
      const old = JSON.parse(legacy) as { nodes?: Node[]; edges?: Edge[] };
      const id = newProjectId();
      return {
        active: id,
        projects: [{ id, name: "默认画布", nodes: old.nodes || [], edges: old.edges || [], updatedAt: Date.now() }],
      };
    }
  } catch { /* ignore */ }
  const id = newProjectId();
  return {
    active: id,
    projects: [{ id, name: "默认画布", nodes: [], edges: [], updatedAt: Date.now() }],
  };
}

export function saveProjects(state: ProjectsState): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
  } catch { /* 超限（图片 dataURL 过大）时忽略 */ }
}
