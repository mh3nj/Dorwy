export type GraphNodeKind = "media" | "tag" | "collection" | "person" | "other";

export interface RawGraphNode {
  id: string;
  kind: GraphNodeKind;
  entityId: number;
  label: string;
  sublabel?: string;
}

export interface GraphNode extends RawGraphNode {
  x: number;
  y: number;
  vx: number;
  vy: number;
  degree: number;
  radius: number;
}

export interface GraphLink {
  id: string;
  source: string;
  target: string;
  label: string;
  kind: "link" | "tag" | "collection" | "person" | "semantic";
}

export interface CameraState {
  x: number; // world coordinate at viewport center
  y: number;
  zoom: number; // scale factor (1.0 = default)
}

const RING_RADIUS: Record<GraphNodeKind, number> = {
  media: 140,
  collection: 230,
  tag: 280,
  person: 320,
  other: 360,
};

export function buildGraphNodes(rawNodes: RawGraphNode[], links: GraphLink[]): GraphNode[] {
  const degrees = new Map<string, number>();
  for (const edge of links) {
    degrees.set(edge.source, (degrees.get(edge.source) ?? 0) + 1);
    degrees.set(edge.target, (degrees.get(edge.target) ?? 0) + 1);
  }

  const kindTotals: Record<GraphNodeKind, number> = { media: 0, tag: 0, collection: 0, person: 0, other: 0 };
  const kindCursor: Record<GraphNodeKind, number> = { media: 0, tag: 0, collection: 0, person: 0, other: 0 };
  for (const n of rawNodes) kindTotals[n.kind]++;

  return rawNodes.map((n) => {
    const idx = kindCursor[n.kind]++;
    const total = Math.max(1, kindTotals[n.kind]);
    const angleOffset = n.kind === "tag" ? 0.35 : n.kind === "collection" ? 0.7 : 0.12;
    const angle = (idx / total) * Math.PI * 2 + angleOffset;
    const radiusOrbit = RING_RADIUS[n.kind] + (idx % 3) * 32;
    const degree = degrees.get(n.id) ?? 0;
    const radius = n.kind === "media" ? Math.min(15, 7 + degree * 0.65) : 6.5;
    return {
      ...n,
      degree,
      radius,
      x: Math.cos(angle) * radiusOrbit,
      y: Math.sin(angle) * radiusOrbit * 0.8,
      vx: 0,
      vy: 0,
    };
  });
}

/**
 * Spatial-grid accelerated force simulation step: avoids O(N^2) slowdown on
 * large graphs while keeping spring clustering crisp and deterministic.
 */
export function stepForceSimulation(
  nodes: GraphNode[],
  links: GraphLink[],
  alpha = 0.65,
  pinnedId?: string | null,
): void {
  if (nodes.length === 0) return;

  const cellSize = 165;
  const grid = new Map<string, number[]>();
  const posIndex = new Map<string, number>();

  for (let i = 0; i < nodes.length; i++) {
    const n = nodes[i];
    posIndex.set(n.id, i);
    const gx = Math.floor(n.x / cellSize);
    const gy = Math.floor(n.y / cellSize);
    const key = `${gx},${gy}`;
    const bucket = grid.get(key);
    if (bucket) bucket.push(i);
    else grid.set(key, [i]);
  }

  // Local spatial repulsion across neighboring 3x3 grid cells
  for (let i = 0; i < nodes.length; i++) {
    const a = nodes[i];
    const gx = Math.floor(a.x / cellSize);
    const gy = Math.floor(a.y / cellSize);

    for (let ox = -1; ox <= 1; ox++) {
      for (let oy = -1; oy <= 1; oy++) {
        const bucket = grid.get(`${gx + ox},${gy + oy}`);
        if (!bucket) continue;
        for (const j of bucket) {
          if (j <= i) continue;
          const b = nodes[j];
          const dx = b.x - a.x || 0.4;
          const dy = b.y - a.y || 0.4;
          const distSq = dx * dx + dy * dy;
          if (distSq < cellSize * cellSize) {
            const dist = Math.sqrt(distSq) || 1;
            const force = ((cellSize - dist) / cellSize) * 5.4 * alpha;
            const fx = (dx / dist) * force;
            const fy = (dy / dist) * force;
            if (a.id !== pinnedId) {
              a.vx -= fx;
              a.vy -= fy;
            }
            if (b.id !== pinnedId) {
              b.vx += fx;
              b.vy += fy;
            }
          }
        }
      }
    }
  }

  // Spring attraction along edges
  for (const edge of links) {
    const si = posIndex.get(edge.source);
    const ti = posIndex.get(edge.target);
    if (si === undefined || ti === undefined) continue;
    const a = nodes[si];
    const b = nodes[ti];
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const dist = Math.sqrt(dx * dx + dy * dy) || 1;
    const desired = edge.kind === "semantic" ? 190 : 155;
    const strength = edge.kind === "semantic" ? 0.015 : 0.032;
    const force = (dist - desired) * strength * alpha;
    const fx = (dx / dist) * force;
    const fy = (dy / dist) * force;
    if (a.id !== pinnedId) {
      a.vx += fx;
      a.vy += fy;
    }
    if (b.id !== pinnedId) {
      b.vx -= fx;
      b.vy -= fy;
    }
  }

  // Gravity toward origin + velocity integration with damping
  for (const n of nodes) {
    if (n.id === pinnedId) {
      n.vx = 0;
      n.vy = 0;
      continue;
    }
    n.vx = (n.vx - n.x * 0.004 * alpha) * 0.82;
    n.vy = (n.vy - n.y * 0.004 * alpha) * 0.82;
    n.x += n.vx;
    n.y += n.vy;
  }
}

export function runForceLayout(nodes: GraphNode[], links: GraphLink[], iterations = 75): GraphNode[] {
  for (let i = 0; i < iterations; i++) {
    const alpha = Math.max(0.12, 1 - i / iterations);
    stepForceSimulation(nodes, links, alpha);
  }
  return nodes;
}

export function screenToWorld(
  screenX: number,
  screenY: number,
  width: number,
  height: number,
  camera: CameraState,
): { x: number; y: number } {
  return {
    x: (screenX - width / 2) / camera.zoom + camera.x,
    y: (screenY - height / 2) / camera.zoom + camera.y,
  };
}

export function worldToScreen(
  worldX: number,
  worldY: number,
  width: number,
  height: number,
  camera: CameraState,
): { x: number; y: number } {
  return {
    x: (worldX - camera.x) * camera.zoom + width / 2,
    y: (worldY - camera.y) * camera.zoom + height / 2,
  };
}

export function hitTestNode(
  nodes: GraphNode[],
  worldX: number,
  worldY: number,
  zoom = 1,
): GraphNode | null {
  const pad = 6 / Math.max(0.25, zoom);
  for (let i = nodes.length - 1; i >= 0; i--) {
    const node = nodes[i];
    const r = node.radius + pad;
    const dx = worldX - node.x;
    const dy = worldY - node.y;
    if (dx * dx + dy * dy <= r * r) {
      return node;
    }
  }
  return null;
}
