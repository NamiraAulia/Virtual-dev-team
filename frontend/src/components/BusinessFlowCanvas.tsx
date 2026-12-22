import React, { useRef, useState } from "react";
import {
  ZoomIn,
  ZoomOut,
  Maximize2,
  Minimize2,
  RotateCcw,
  ArrowRight,
  Search,
} from "lucide-react";
import type { FlowCluster, FlowEdge, FlowNode } from "../types";

interface BusinessFlowCanvasProps {
  clusters: FlowCluster[];
  nodes: FlowNode[];
  edges: FlowEdge[];
  selectNodeHint: string;
}

const CLUSTER_STYLE: Record<FlowCluster["category"], string> = {
  entry: "bg-light-secondary-container/35 border-light-primary/60",
  logic: "bg-warning-container/35 border-warning/70",
  state: "bg-success-container/35 border-success/70",
  workflow: "bg-light-primary-container/35 border-light-primary/60",
  infra: "bg-light-surface-container/70 border-light-outline-variant",
};

const NODE_BADGE_STYLE: Record<FlowNode["category"], string> = {
  entry: "bg-light-secondary-container text-light-on-secondary-container border-light-primary",
  logic: "bg-warning-container text-on-warning-container border-warning",
  state: "bg-success-container text-on-success-container border-success",
  workflow: "bg-light-primary-container text-light-on-primary-container border-light-primary",
  infra: "bg-light-surface-container text-light-on-surface border-light-outline-variant",
};

export const BusinessFlowCanvas: React.FC<BusinessFlowCanvasProps> = ({
  clusters,
  nodes,
  edges,
  selectNodeHint,
}) => {
  const [zoom, setZoom] = useState<number>(100);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(
    nodes[0]?.id || null,
  );
  const [itemFilter, setItemFilter] = useState("");
  const dragStartRef = useRef<{ x: number; y: number }>({ x: 0, y: 0 });

  const nodeMap = new Map(nodes.map((n) => [n.id, n]));
  const activeNode =
    (selectedNodeId ? nodeMap.get(selectedNodeId) : null) || nodes[0] || null;

  const connectedNodeIds = new Set<string>();
  if (activeNode) {
    connectedNodeIds.add(activeNode.id);
    for (const edge of edges) {
      if (edge.source === activeNode.id) connectedNodeIds.add(edge.target);
      if (edge.target === activeNode.id) connectedNodeIds.add(edge.source);
    }
  }

  const effectiveClusters: FlowCluster[] =
    clusters.length > 0
      ? clusters
      : [
          {
            id: "default",
            label: "ALUR SISTEM",
            category: "logic",
            node_ids: nodes.map((n) => n.id),
          },
        ];

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("button, input")) return;
    setIsDragging(true);
    dragStartRef.current = { x: e.clientX - pan.x, y: e.clientY - pan.y };
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!isDragging) return;
    setPan({
      x: e.clientX - dragStartRef.current.x,
      y: e.clientY - dragStartRef.current.y,
    });
  };

  const handleMouseUp = () => setIsDragging(false);

  const resetView = () => {
    setZoom(100);
    setPan({ x: 0, y: 0 });
  };

  const filteredItems =
    activeNode?.items.filter((item) =>
      item.toLowerCase().includes(itemFilter.trim().toLowerCase()),
    ) || [];

  return (
    <div
      className={
        isFullscreen
          ? "fixed inset-4 z-50 bg-light-surface-container-lowest border-2 border-light-outline-variant p-4 pixel-shadow flex flex-col gap-3"
          : "space-y-3"
      }
    >
      {/* Canvas Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 bg-light-surface-container-low border border-light-outline-variant px-3 py-1.5">
        <span className="font-code text-[10px] text-light-on-surface-variant">
          {selectNodeHint}
        </span>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(60, z - 10))}
            className="p-1 bg-light-surface-container-lowest border border-light-outline-variant hover:bg-light-secondary-container cursor-pointer"
            title="Zoom Out"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <span className="font-code text-[11px] px-1.5 min-w-[42px] text-center">
            {zoom}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(140, z + 10))}
            className="p-1 bg-light-surface-container-lowest border border-light-outline-variant hover:bg-light-secondary-container cursor-pointer"
            title="Zoom In"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={resetView}
            className="inline-flex items-center gap-1 px-2 py-0.5 bg-light-surface-container-lowest border border-light-outline-variant font-code text-[10px] hover:bg-light-secondary-container cursor-pointer"
          >
            <RotateCcw className="w-3 h-3" />
            <span>Fit 100%</span>
          </button>
          <button
            type="button"
            onClick={() => setIsFullscreen((f) => !f)}
            className="inline-flex items-center gap-1 px-2 py-0.5 bg-light-surface-container-lowest border border-light-outline-variant font-code text-[10px] hover:bg-light-secondary-container cursor-pointer"
            title="Toggle Fullscreen"
          >
            {isFullscreen ? (
              <Minimize2 className="w-3 h-3" />
            ) : (
              <Maximize2 className="w-3 h-3" />
            )}
            <span>{isFullscreen ? "Exit" : "Max"}</span>
          </button>
        </div>
      </div>

      {/* Interactive Pan/Zoom Canvas */}
      <div
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseUp}
        className={`relative overflow-hidden border-2 border-light-outline-variant bg-light-surface-container-low p-4 select-none ${
          isDragging ? "cursor-grabbing" : "cursor-grab"
        } ${isFullscreen ? "flex-1" : "min-h-[270px]"}`}
        style={{
          backgroundImage:
            "radial-gradient(circle, rgba(120,113,108,0.22) 1px, transparent 1px)",
          backgroundSize: "16px 16px",
        }}
      >
        <div
          style={{
            transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom / 100})`,
            transformOrigin: "top left",
          }}
          className="transition-transform duration-75"
        >
          {/* Multi-Cluster Subgraphs with Labeled Arrows Between Clusters */}
          <div className="flex flex-col xl:flex-row xl:items-stretch gap-3">
            {effectiveClusters.map((cluster, cIdx) => {
              const clusterNodes = cluster.node_ids
                .map((id) => nodeMap.get(id))
                .filter((n): n is FlowNode => Boolean(n));

              const nextCluster = effectiveClusters[cIdx + 1];
              const bridgeEdges = nextCluster
                ? edges.filter(
                    (e) =>
                      cluster.node_ids.includes(e.source) &&
                      nextCluster.node_ids.includes(e.target),
                  )
                : [];

              return (
                <React.Fragment key={cluster.id}>
                  <div
                    className={`flex-1 min-w-[230px] border-2 p-3 pixel-shadow space-y-2.5 ${
                      CLUSTER_STYLE[cluster.category]
                    }`}
                  >
                    <p className="font-label text-[10px] uppercase tracking-wider text-light-on-surface-variant">
                      {cluster.label}
                    </p>

                    <div className="space-y-2.5">
                      {clusterNodes.map((node) => {
                        const isSelected = activeNode?.id === node.id;
                        const isLinked = connectedNodeIds.has(node.id);
                        return (
                          <button
                            key={node.id}
                            type="button"
                            onClick={() => {
                              setSelectedNodeId(node.id);
                              setItemFilter("");
                            }}
                            className={`w-full text-left p-2.5 border-2 transition-all cursor-pointer ${
                              isSelected
                                ? "border-light-primary bg-light-surface-container-lowest pixel-shadow"
                                : isLinked
                                  ? "border-light-outline-variant bg-light-surface-container-lowest"
                                  : "border-light-outline-variant/60 bg-light-surface-container-lowest/70 opacity-75 hover:opacity-100"
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2 mb-1">
                              <span
                                className={`px-1.5 py-0.5 border font-code text-[9px] uppercase font-bold ${
                                  NODE_BADGE_STYLE[node.category]
                                }`}
                              >
                                {node.subtitle || node.category}
                              </span>
                            </div>
                            <p className="font-label text-xs text-light-on-surface mb-1">
                              {node.label}
                            </p>
                            <ul className="space-y-0.5">
                              {node.items.slice(0, 2).map((item, i) => (
                                <li
                                  key={i}
                                  className="font-code text-[10px] text-light-on-surface-variant truncate"
                                >
                                  • {item}
                                </li>
                              ))}
                              {node.items.length > 2 && (
                                <li className="font-code text-[10px] text-light-primary font-bold">
                                  +{node.items.length - 2} lainnya...
                                </li>
                              )}
                            </ul>
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  {cIdx < effectiveClusters.length - 1 && (
                    <div className="flex flex-col items-center justify-center shrink-0 gap-1 py-1 xl:py-0 max-w-[140px]">
                      <ArrowRight className="w-5 h-5 text-light-primary rotate-90 xl:rotate-0" />
                      {bridgeEdges.slice(0, 2).map((edge, eIdx) => (
                        <span
                          key={eIdx}
                          className="px-1.5 py-0.5 bg-light-surface-container-lowest border border-light-outline-variant font-code text-[9px] text-light-on-surface text-center leading-tight"
                        >
                          {edge.label}
                        </span>
                      ))}
                    </div>
                  )}
                </React.Fragment>
              );
            })}
          </div>

          {/* Highlighted Connected Relationships */}
          {edges.length > 0 && (
            <div className="mt-4 pt-3 border-t border-light-outline-variant/60 flex flex-wrap gap-2">
              {edges.map((edge, idx) => {
                const srcLabel = nodeMap.get(edge.source)?.label || edge.source;
                const dstLabel = nodeMap.get(edge.target)?.label || edge.target;
                const isEdgeActive =
                  activeNode &&
                  (edge.source === activeNode.id || edge.target === activeNode.id);
                return (
                  <span
                    key={idx}
                    className={`inline-flex items-center gap-1.5 px-2 py-1 border font-code text-[10px] transition-colors ${
                      isEdgeActive
                        ? "bg-light-secondary-container border-light-primary text-light-on-secondary-container"
                        : "bg-light-surface-container-lowest border-light-outline-variant text-light-on-surface-variant"
                    }`}
                  >
                    <span className="font-bold">{srcLabel}</span>
                    <span className="text-light-primary">→ {edge.label} →</span>
                    <span className="font-bold">{dstLabel}</span>
                  </span>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Selected Node Detail Inspector with Quick Filter */}
      {activeNode && (
        <div className="p-3 bg-light-surface-container-low border border-light-outline-variant space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-label text-[11px] uppercase text-light-primary">
              {activeNode.label} ({filteredItems.length}/{activeNode.items.length})
            </p>
            {activeNode.items.length > 4 && (
              <div className="relative">
                <Search className="w-3 h-3 text-light-on-surface-variant absolute left-2 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={itemFilter}
                  onChange={(e) => setItemFilter(e.target.value)}
                  placeholder="Filter..."
                  className="pl-6 pr-2 py-0.5 bg-light-surface-container-lowest border border-light-outline-variant font-code text-[10px] text-light-on-surface focus:outline-none focus:border-light-primary"
                />
              </div>
            )}
          </div>
          <ul className="space-y-1 max-h-44 overflow-y-auto">
            {filteredItems.map((item, idx) => (
              <li
                key={idx}
                className="font-code text-[11px] text-light-on-surface leading-relaxed"
              >
                • {item}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};
