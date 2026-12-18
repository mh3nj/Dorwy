import { Download, ExternalLink, Network, RefreshCw, RotateCcw, Sparkles, ZoomIn, ZoomOut } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { EmptyState } from "@/components/EmptyState";
import { useI18n } from "@/i18n";
import {
  buildGraphNodes,
  hitTestNode,
  runForceLayout,
  screenToWorld,
  stepForceSimulation,
  worldToScreen,
  type CameraState,
  type GraphLink,
  type GraphNode,
  type GraphNodeKind,
  type RawGraphNode,
} from "@/lib/graphSimulation";
import {
  findRelatedMedia,
  listBacklinks,
  listCollectionsForMedia,
  listMedia,
  listPeopleForMedia,
  listRelationships,
  listTagsForMedia,
} from "@/lib/tauri";
import { useTheme } from "@/state/ThemeContext";

interface GraphViewProps {
  onSelectMedia: (mediaId: number) => void;
}

const NODE_CSS_COLORS: Record<GraphNodeKind, string> = {
  media: "var(--color-accent)",
  tag: "var(--color-success)",
  collection: "var(--color-warning)",
  person: "var(--color-favorite)",
  other: "var(--color-text-secondary)",
};

function kindLabelKey(kind: GraphNodeKind): string {
  switch (kind) {
    case "media":
      return "Media";
    case "tag":
      return "Tags";
    case "collection":
      return "Collections";
    case "person":
      return "People";
    default:
      return "Other";
  }
}

interface PaletteTokens {
  bgElevated: string;
  borderStrong: string;
  textPrimary: string;
  textSecondary: string;
  accent: string;
  success: string;
  warning: string;
  favorite: string;
  bg: string;
}

function readThemePalette(): PaletteTokens {
  const s = getComputedStyle(document.documentElement);
  const val = (name: string, fallback: string) => s.getPropertyValue(name).trim() || fallback;
  return {
    bg: val("--color-bg", "#ffffff"),
    bgElevated: val("--color-bg-elevated", "#ffffff"),
    borderStrong: val("--color-border-strong", "#d4d4d8"),
    textPrimary: val("--color-text-primary", "#111827"),
    textSecondary: val("--color-text-secondary", "#6b7280"),
    accent: val("--color-accent", "#2563eb"),
    success: val("--color-success", "#16a34a"),
    warning: val("--color-warning", "#d97706"),
    favorite: val("--color-favorite", "#e11d48"),
  };
}

export function GraphView({ onSelectMedia }: GraphViewProps) {
  const { t } = useI18n();
  const { theme } = useTheme();

  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [links, setLinks] = useState<GraphLink[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [showSemanticEdges, setShowSemanticEdges] = useState(true);
  const [visibleKinds, setVisibleKinds] = useState<Record<GraphNodeKind, boolean>>({
    media: true,
    tag: true,
    collection: true,
    person: true,
    other: true,
  });

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const [canvasSize, setCanvasSize] = useState({ width: 880, height: 540 });
  const cameraRef = useRef<CameraState>({ x: 0, y: 0, zoom: 1 });
  const nodesRef = useRef<GraphNode[]>([]);
  const linksRef = useRef<GraphLink[]>([]);
  const paletteRef = useRef<PaletteTokens>(readThemePalette());

  const dragRef = useRef<{
    mode: "none" | "pan" | "node";
    nodeId: string | null;
    startScreenX: number;
    startScreenY: number;
    origCamX: number;
    origCamY: number;
    moved: boolean;
  }>({
    mode: "none",
    nodeId: null,
    startScreenX: 0,
    startScreenY: 0,
    origCamX: 0,
    origCamY: 0,
    moved: false,
  });

  const rafRef = useRef<number | null>(null);
  const physicsAlphaRef = useRef(0);

  // Sync palette when active theme updates
  useEffect(() => {
    paletteRef.current = readThemePalette();
  }, [theme]);

  // Keep canvas sized cleanly to container
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const measure = () => {
      const rect = el.getBoundingClientRect();
      if (rect.width > 0) {
        setCanvasSize({ width: Math.floor(rect.width), height: 540 });
      }
    };
    measure();
    const obs = new ResizeObserver(measure);
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  const loadGraph = useCallback(async () => {
    setLoading(true);
    const mediaList = (await listMedia({ limit: 120, orderBy: "updated_at" })) ?? [];
    const nodeMap = new Map<string, RawGraphNode>();
    const edgeMap = new Map<string, GraphLink>();

    const upsertNode = (id: string, kind: GraphNodeKind, entityId: number, label: string, sublabel?: string) => {
      if (!nodeMap.has(id)) {
        nodeMap.set(id, { id, kind, entityId, label, sublabel });
      }
    };

    const addEdge = (source: string, target: string, label: string, kind: GraphLink["kind"]) => {
      if (source === target) return;
      const key = `${source}->${target}:${label}`;
      if (!edgeMap.has(key)) {
        edgeMap.set(key, { id: key, source, target, label, kind });
      }
    };

    for (const item of mediaList) {
      upsertNode(`media:${item.id}`, "media", item.id, item.title, item.media_type);
    }

    const inspectMedia = mediaList.slice(0, 60);
    for (let i = 0; i < inspectMedia.length; i += 10) {
      const chunk = inspectMedia.slice(i, i + 10);
      await Promise.all(
        chunk.map(async (item) => {
          const sourceKey = `media:${item.id}`;
          const [rels, backlinks, tags, collections, people, related] = await Promise.all([
            listRelationships("media", item.id),
            listBacklinks("media", item.id),
            listTagsForMedia(item.id),
            listCollectionsForMedia(item.id),
            listPeopleForMedia(item.id),
            findRelatedMedia(item.id, 3),
          ]);

          for (const rel of rels ?? []) {
            if (!rel.target_exists) continue;
            const targetKind: GraphNodeKind =
              rel.target_type === "media" ||
              rel.target_type === "tag" ||
              rel.target_type === "collection" ||
              rel.target_type === "person"
                ? rel.target_type
                : "other";
            const targetKey = `${rel.target_type}:${rel.target_id}`;
            upsertNode(
              targetKey,
              targetKind,
              rel.target_id,
              rel.target_label ?? `${rel.target_type} #${rel.target_id}`,
            );
            addEdge(sourceKey, targetKey, rel.relationship_type, "link");
          }

          for (const edge of backlinks ?? []) {
            if (!edge.source_exists) continue;
            const srcKind: GraphNodeKind =
              edge.source_type === "media" ||
              edge.source_type === "tag" ||
              edge.source_type === "collection" ||
              edge.source_type === "person"
                ? edge.source_type
                : "other";
            const srcKey = `${edge.source_type}:${edge.source_id}`;
            upsertNode(
              srcKey,
              srcKind,
              edge.source_id,
              edge.source_label ?? `${edge.source_type} #${edge.source_id}`,
            );
            addEdge(srcKey, sourceKey, edge.relationship_type, "link");
          }

          for (const tag of tags ?? []) {
            const tagKey = `tag:${tag.id}`;
            upsertNode(tagKey, "tag", tag.id, `#${tag.name}`);
            addEdge(sourceKey, tagKey, "tagged", "tag");
          }

          for (const col of collections ?? []) {
            const colKey = `collection:${col.id}`;
            upsertNode(colKey, "collection", col.id, col.name);
            addEdge(sourceKey, colKey, "collection", "collection");
          }

          for (const person of people ?? []) {
            const personKey = `person:${person.id}`;
            upsertNode(personKey, "person", person.id, person.name, person.role);
            addEdge(sourceKey, personKey, person.role ?? "credit", "person");
          }

          for (const sim of related ?? []) {
            if (sim.similarity >= 38 && nodeMap.has(`media:${sim.media_id}`)) {
              const pair = [item.id, sim.media_id].sort((a, b) => a - b);
              addEdge(`media:${pair[0]}`, `media:${pair[1]}`, `${Math.round(sim.similarity)}% similar`, "semantic");
            }
          }
        }),
      );
    }

    const edgeArr = [...edgeMap.values()];
    const built = buildGraphNodes([...nodeMap.values()], edgeArr);
    runForceLayout(built, edgeArr, 85);

    nodesRef.current = built;
    linksRef.current = edgeArr;
    setNodes(built);
    setLinks(edgeArr);
    if (built.length > 0 && !selectedNodeId) {
      setSelectedNodeId(built[0].id);
    }
    setLoading(false);
  }, [selectedNodeId]);

  useEffect(() => {
    loadGraph();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const visibleNodes = useMemo(() => nodes.filter((n) => visibleKinds[n.kind]), [nodes, visibleKinds]);
  const visibleNodeSet = useMemo(() => new Set(visibleNodes.map((n) => n.id)), [visibleNodes]);
  const visibleLinks = useMemo(
    () =>
      links.filter(
        (e) =>
          (showSemanticEdges || e.kind !== "semantic") &&
          visibleNodeSet.has(e.source) &&
          visibleNodeSet.has(e.target),
      ),
    [links, visibleNodeSet, showSemanticEdges],
  );
  const nodeById = useMemo(() => new Map(visibleNodes.map((n) => [n.id, n])), [visibleNodes]);
  const selectedNode = selectedNodeId ? nodeById.get(selectedNodeId) ?? null : null;

  const connectedNeighbors = useMemo(() => {
    if (!selectedNode) return [];
    const list: { node: GraphNode; relation: string }[] = [];
    for (const edge of visibleLinks) {
      if (edge.source === selectedNode.id) {
        const target = nodeById.get(edge.target);
        if (target) list.push({ node: target, relation: edge.label });
      } else if (edge.target === selectedNode.id) {
        const src = nodeById.get(edge.source);
        if (src) list.push({ node: src, relation: edge.label });
      }
    }
    return list;
  }, [selectedNode, visibleLinks, nodeById]);

  const connectedIdSet = useMemo(() => {
    const s = new Set<string>();
    if (selectedNode) {
      s.add(selectedNode.id);
      for (const item of connectedNeighbors) s.add(item.node.id);
    }
    return s;
  }, [selectedNode, connectedNeighbors]);

  const normalizedQuery = searchQuery.trim().toLowerCase();

  // Render high-DPI Canvas frame (runs whenever scene state changes OR during interactive drag physics)
  const drawCanvas = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const { width, height } = canvasSize;
    if (canvas.width !== width * dpr || canvas.height !== height * dpr) {
      canvas.width = width * dpr;
      canvas.height = height * dpr;
    }

    const pal = paletteRef.current;
    const cam = cameraRef.current;
    const kindColor = (kind: GraphNodeKind) => {
      switch (kind) {
        case "media":
          return pal.accent;
        case "tag":
          return pal.success;
        case "collection":
          return pal.warning;
        case "person":
          return pal.favorite;
        default:
          return pal.textSecondary;
      }
    };

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.fillStyle = pal.bgElevated;
    ctx.fillRect(0, 0, width, height);

    // Subtle spatial coordinate grid backdrop
    const gridSpacing = 80 * cam.zoom;
    if (gridSpacing >= 20) {
      ctx.strokeStyle = pal.borderStrong;
      ctx.globalAlpha = 0.14;
      ctx.lineWidth = 1;
      const offsetX = ((-cam.x * cam.zoom + width / 2) % gridSpacing + gridSpacing) % gridSpacing;
      const offsetY = ((-cam.y * cam.zoom + height / 2) % gridSpacing + gridSpacing) % gridSpacing;
      ctx.beginPath();
      for (let gx = offsetX; gx < width; gx += gridSpacing) {
        ctx.moveTo(gx, 0);
        ctx.lineTo(gx, height);
      }
      for (let gy = offsetY; gy < height; gy += gridSpacing) {
        ctx.moveTo(0, gy);
        ctx.lineTo(width, gy);
      }
      ctx.stroke();
    }

    // Draw edges
    for (const edge of visibleLinks) {
      const source = nodeById.get(edge.source);
      const target = nodeById.get(edge.target);
      if (!source || !target) continue;

      const sp = worldToScreen(source.x, source.y, width, height, cam);
      const tp = worldToScreen(target.x, target.y, width, height, cam);
      if (
        (sp.x < -80 && tp.x < -80) ||
        (sp.x > width + 80 && tp.x > width + 80) ||
        (sp.y < -80 && tp.y < -80) ||
        (sp.y > height + 80 && tp.y > height + 80)
      ) {
        continue;
      }

      const isHighlighted =
        selectedNode != null && (edge.source === selectedNode.id || edge.target === selectedNode.id);

      ctx.save();
      ctx.beginPath();
      if (edge.kind === "semantic") {
        ctx.setLineDash([4, 4]);
      }
      ctx.moveTo(sp.x, sp.y);
      ctx.lineTo(tp.x, tp.y);
      ctx.strokeStyle = isHighlighted ? pal.accent : pal.borderStrong;
      ctx.lineWidth = isHighlighted ? 2 : 1;
      ctx.globalAlpha = selectedNode ? (isHighlighted ? 0.92 : 0.16) : edge.kind === "semantic" ? 0.38 : 0.55;
      ctx.stroke();
      ctx.restore();
    }

    // Draw nodes & crisp labels
    ctx.font = '500 11px "Plus Jakarta Sans", system-ui, sans-serif';
    ctx.textBaseline = "middle";

    for (const node of visibleNodes) {
      const pos = worldToScreen(node.x, node.y, width, height, cam);
      const r = Math.max(4, node.radius * Math.min(1.5, Math.sqrt(cam.zoom)));
      if (pos.x < -140 || pos.x > width + 140 || pos.y < -60 || pos.y > height + 60) {
        continue;
      }

      const isSelected = selectedNode?.id === node.id;
      const isHovered = hoveredNodeId === node.id;
      const isNeighbor = connectedIdSet.has(node.id);
      const isSearchHit = normalizedQuery.length > 0 && node.label.toLowerCase().includes(normalizedQuery);
      const dimmed =
        (selectedNode != null && !isNeighbor && !isSearchHit) ||
        (normalizedQuery.length > 0 && !isSearchHit && !isSelected);

      const color = kindColor(node.kind);

      ctx.save();
      ctx.globalAlpha = dimmed ? 0.22 : 1;

      if (isSelected || isHovered || isSearchHit) {
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, r + 5, 0, Math.PI * 2);
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.globalAlpha = dimmed ? 0.3 : 0.72;
        ctx.stroke();
        ctx.globalAlpha = dimmed ? 0.22 : 1;
      }

      ctx.beginPath();
      ctx.arc(pos.x, pos.y, r, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = pal.bg;
      ctx.stroke();

      // Always render labels for selected/hovered/search matches or when zoomed cleanly
      if (isSelected || isHovered || isSearchHit || isNeighbor || cam.zoom >= 0.72 || visibleNodes.length <= 45) {
        const text = node.label.length > 26 ? `${node.label.slice(0, 24)}…` : node.label;
        ctx.fillStyle = pal.textPrimary;
        ctx.textAlign = "left";
        ctx.fillText(text, pos.x + r + 6, pos.y);
      }

      ctx.restore();
    }

    ctx.restore();
  }, [
    canvasSize,
    visibleLinks,
    visibleNodes,
    nodeById,
    selectedNode,
    hoveredNodeId,
    connectedIdSet,
    normalizedQuery,
  ]);

  // Redraw whenever dependencies change
  useEffect(() => {
    drawCanvas();
  }, [drawCanvas, theme, loading]);

  // Interactive physics animation loop when dragging nodes
  const kickPhysicsLoop = useCallback(() => {
    if (rafRef.current !== null) return;
    const tick = () => {
      if (physicsAlphaRef.current <= 0.01 && dragRef.current.mode !== "node") {
        rafRef.current = null;
        return;
      }
      stepForceSimulation(
        nodesRef.current,
        linksRef.current,
        Math.max(0.18, physicsAlphaRef.current),
        dragRef.current.mode === "node" ? dragRef.current.nodeId : null,
      );
      physicsAlphaRef.current *= 0.92;
      drawCanvas();
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  }, [drawCanvas]);

  useEffect(() => {
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    };
  }, []);

  function toggleKind(kind: GraphNodeKind) {
    setVisibleKinds((prev) => ({ ...prev, [kind]: !prev[kind] }));
  }

  function zoom(factor: number, focusScreen?: { x: number; y: number }) {
    const cam = cameraRef.current;
    const nextZoom = Math.max(0.25, Math.min(4.5, cam.zoom * factor));
    if (focusScreen) {
      const before = screenToWorld(focusScreen.x, focusScreen.y, canvasSize.width, canvasSize.height, cam);
      cam.zoom = nextZoom;
      const after = screenToWorld(focusScreen.x, focusScreen.y, canvasSize.width, canvasSize.height, cam);
      cam.x += before.x - after.x;
      cam.y += before.y - after.y;
    } else {
      cam.zoom = nextZoom;
    }
    drawCanvas();
  }

  function focusNode(node: GraphNode) {
    cameraRef.current = { x: node.x, y: node.y, zoom: Math.max(1.15, cameraRef.current.zoom) };
    setSelectedNodeId(node.id);
    drawCanvas();
  }

  function resetView() {
    cameraRef.current = { x: 0, y: 0, zoom: 1 };
    drawCanvas();
  }

  function exportPng() {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const url = canvas.toDataURL("image/png");
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "dorwy-knowledge-graph.png";
    anchor.click();
  }

  if (!loading && nodes.length === 0) {
    return (
      <EmptyState
        icon={Network}
        title={t("Your knowledge graph is empty")}
        description={t("Import media, add tags, collections, people, or [[wiki links]] to explore connections here.")}
      />
    );
  }

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">
            <Network size={20} />
            {t("Knowledge Graph")}
          </h1>
          <p className="view-subheading tabular-nums">
            {loading
              ? t("Mapping library connections…")
              : t("{nodes} nodes · {edges} connections", {
                  nodes: visibleNodes.length,
                  edges: visibleLinks.length,
                })}
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn btn-secondary" onClick={exportPng} disabled={loading || visibleNodes.length === 0}>
            <Download size={14} /> {t("Export PNG")}
          </button>
          <button className="btn btn-secondary" onClick={loadGraph} disabled={loading}>
            <RefreshCw size={14} /> {t("Refresh")}
          </button>
        </div>
      </div>

      <div className="graph-toolbar">
        <div className="graph-filter-group">
          {(["media", "collection", "tag", "person"] as GraphNodeKind[]).map((kind) => (
            <button
              key={kind}
              className="timeline-filter-btn"
              data-active={visibleKinds[kind]}
              onClick={() => toggleKind(kind)}
            >
              {t(kindLabelKey(kind))}
            </button>
          ))}
          <button
            className="timeline-filter-btn"
            data-active={showSemanticEdges}
            onClick={() => setShowSemanticEdges((v) => !v)}
          >
            <Sparkles size={12} style={{ marginInlineEnd: 4 }} />
            {t("Similarity")}
          </button>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <input
            className="input"
            style={{ width: 210 }}
            placeholder={t("Highlight node…")}
            value={searchQuery}
            onChange={(e) => {
              const q = e.target.value;
              setSearchQuery(q);
              const trimmed = q.trim().toLowerCase();
              if (trimmed) {
                const match = visibleNodes.find((n) => n.label.toLowerCase().includes(trimmed));
                if (match) {
                  cameraRef.current.x = match.x;
                  cameraRef.current.y = match.y;
                }
              }
            }}
          />
          <button className="icon-btn" aria-label={t("Zoom in")} onClick={() => zoom(1.25)}>
            <ZoomIn size={15} />
          </button>
          <button className="icon-btn" aria-label={t("Zoom out")} onClick={() => zoom(0.8)}>
            <ZoomOut size={15} />
          </button>
          <button className="icon-btn" aria-label={t("Reset graph view")} onClick={resetView}>
            <RotateCcw size={15} />
          </button>
        </div>
      </div>

      <div className="graph-shell">
        <div className="graph-canvas-wrap" ref={wrapRef}>
          <canvas
            ref={canvasRef}
            className="graph-svg"
            style={{
              width: "100%",
              height: canvasSize.height,
              cursor: hoveredNodeId ? "pointer" : dragRef.current.mode === "pan" ? "grabbing" : "grab",
            }}
            onPointerDown={(event) => {
              const rect = event.currentTarget.getBoundingClientRect();
              const sx = event.clientX - rect.left;
              const sy = event.clientY - rect.top;
              const world = screenToWorld(sx, sy, canvasSize.width, canvasSize.height, cameraRef.current);
              const hit = hitTestNode(visibleNodes, world.x, world.y, cameraRef.current.zoom);
              if (hit) {
                dragRef.current = {
                  mode: "node",
                  nodeId: hit.id,
                  startScreenX: sx,
                  startScreenY: sy,
                  origCamX: cameraRef.current.x,
                  origCamY: cameraRef.current.y,
                  moved: false,
                };
                setSelectedNodeId(hit.id);
              } else {
                dragRef.current = {
                  mode: "pan",
                  nodeId: null,
                  startScreenX: sx,
                  startScreenY: sy,
                  origCamX: cameraRef.current.x,
                  origCamY: cameraRef.current.y,
                  moved: false,
                };
              }
            }}
            onPointerMove={(event) => {
              const rect = event.currentTarget.getBoundingClientRect();
              const sx = event.clientX - rect.left;
              const sy = event.clientY - rect.top;
              const drag = dragRef.current;

              if (drag.mode === "node" && drag.nodeId) {
                drag.moved = true;
                const world = screenToWorld(sx, sy, canvasSize.width, canvasSize.height, cameraRef.current);
                const target = nodeById.get(drag.nodeId);
                if (target) {
                  target.x = world.x;
                  target.y = world.y;
                  physicsAlphaRef.current = 0.45;
                  kickPhysicsLoop();
                  drawCanvas();
                }
                return;
              }

              if (drag.mode === "pan") {
                drag.moved = true;
                cameraRef.current.x = drag.origCamX - (sx - drag.startScreenX) / cameraRef.current.zoom;
                cameraRef.current.y = drag.origCamY - (sy - drag.startScreenY) / cameraRef.current.zoom;
                drawCanvas();
                return;
              }

              const world = screenToWorld(sx, sy, canvasSize.width, canvasSize.height, cameraRef.current);
              const hit = hitTestNode(visibleNodes, world.x, world.y, cameraRef.current.zoom);
              const nextHover = hit ? hit.id : null;
              if (nextHover !== hoveredNodeId) {
                setHoveredNodeId(nextHover);
              }
            }}
            onPointerUp={() => {
              dragRef.current.mode = "none";
              dragRef.current.nodeId = null;
            }}
            onPointerLeave={() => {
              dragRef.current.mode = "none";
              dragRef.current.nodeId = null;
              setHoveredNodeId(null);
            }}
            onDoubleClick={(event) => {
              const rect = event.currentTarget.getBoundingClientRect();
              const world = screenToWorld(
                event.clientX - rect.left,
                event.clientY - rect.top,
                canvasSize.width,
                canvasSize.height,
                cameraRef.current,
              );
              const hit = hitTestNode(visibleNodes, world.x, world.y, cameraRef.current.zoom);
              if (hit && hit.kind === "media") onSelectMedia(hit.entityId);
            }}
            onWheel={(event) => {
              event.preventDefault();
              const rect = event.currentTarget.getBoundingClientRect();
              zoom(event.deltaY > 0 ? 0.9 : 1.12, {
                x: event.clientX - rect.left,
                y: event.clientY - rect.top,
              });
            }}
          />

          <div className="graph-legend">
            {(["media", "collection", "tag", "person"] as GraphNodeKind[]).map((kind) => (
              <span key={kind} className="graph-legend-item">
                <span className="graph-legend-dot" style={{ background: NODE_CSS_COLORS[kind] }} />
                {t(kindLabelKey(kind))}
              </span>
            ))}
          </div>
        </div>

        <aside className="card graph-inspector">
          {selectedNode ? (
            <>
              <div>
                <span className="chip">{t(kindLabelKey(selectedNode.kind))}</span>
                <h2 className="view-heading" style={{ marginTop: 8, fontSize: "var(--text-md)" }}>
                  {selectedNode.label}
                </h2>
                <p className="muted tabular-nums" style={{ marginTop: 4 }}>
                  {t("{count} connections", { count: connectedNeighbors.length })}
                </p>
              </div>

              {selectedNode.kind === "media" && (
                <button
                  className="btn btn-primary"
                  onClick={() => onSelectMedia(selectedNode.entityId)}
                >
                  <ExternalLink size={14} /> {t("Open item")}
                </button>
              )}

              <div>
                <h3 className="view-subheading" style={{ marginBottom: 8 }}>
                  {t("Connected items")}
                </h3>
                {connectedNeighbors.length === 0 ? (
                  <p className="muted">{t("No visible connections under current filters.")}</p>
                ) : (
                  <ul className="health-run-list">
                    {connectedNeighbors.slice(0, 14).map((entry, idx) => (
                      <li key={`${entry.node.id}-${idx}`}>
                        <button
                          className="health-run-row"
                          style={{ width: "100%", textAlign: "start" }}
                          onClick={() => focusNode(entry.node)}
                        >
                          <span
                            className="health-run-path"
                            style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                          >
                            {entry.node.label}
                          </span>
                          <span className="muted">{entry.relation}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </>
          ) : (
            <p className="muted">{t("Click any node in the graph to inspect its connections.")}</p>
          )}
        </aside>
      </div>
    </div>
  );
}
