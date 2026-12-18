import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildGraphNodes,
  hitTestNode,
  runForceLayout,
  screenToWorld,
  worldToScreen,
  type GraphLink,
} from "../src/lib/graphSimulation";
import { computeVirtualWindow } from "../src/lib/virtualization";

describe("graphSimulation", () => {
  it("builds nodes, computes degrees, and separates nodes with spatial layout", () => {
    const links: GraphLink[] = [
      { id: "e1", source: "media:1", target: "tag:1", label: "tagged", kind: "tag" },
      { id: "e2", source: "media:1", target: "col:1", label: "collection", kind: "collection" },
    ];
    const nodes = buildGraphNodes(
      [
        { id: "media:1", kind: "media", entityId: 1, label: "Arrival" },
        { id: "tag:1", kind: "tag", entityId: 1, label: "#sci-fi" },
        { id: "col:1", kind: "collection", entityId: 1, label: "Favorites" },
      ],
      links,
    );

    assert.equal(nodes[0].degree, 2);
    assert.equal(nodes[1].degree, 1);

    runForceLayout(nodes, links, 40);
    for (const n of nodes) {
      assert.ok(Number.isFinite(n.x));
      assert.ok(Number.isFinite(n.y));
    }
  });

  it("maps screen/world coordinates and hits nodes accurately", () => {
    const cam = { x: 25, y: -10, zoom: 2 };
    const screen = worldToScreen(50, 10, 800, 600, cam);
    const back = screenToWorld(screen.x, screen.y, 800, 600, cam);
    assert.ok(Math.abs(back.x - 50) < 1e-6);
    assert.ok(Math.abs(back.y - 10) < 1e-6);

    const nodes = buildGraphNodes([{ id: "media:9", kind: "media", entityId: 9, label: "Heat" }], []);
    nodes[0].x = 48;
    nodes[0].y = 12;
    assert.equal(hitTestNode(nodes, 48, 12, 1)?.id, "media:9");
    assert.equal(hitTestNode(nodes, 400, 400, 1), null);
  });
});

describe("virtualization", () => {
  it("handles empty collections cleanly", () => {
    const res = computeVirtualWindow({
      scrollTop: 0,
      viewportHeight: 600,
      itemCount: 0,
      columnCount: 5,
      rowHeight: 300,
    });
    assert.equal(res.startIndex, 0);
    assert.equal(res.endIndex, 0);
    assert.equal(res.totalHeight, 0);
  });

  it("slices a 10,000 item grid to only visible rows + overscan", () => {
    const res = computeVirtualWindow({
      scrollTop: 3000,
      viewportHeight: 600,
      itemCount: 10_000,
      columnCount: 5,
      rowHeight: 300,
      overscanRows: 1,
    });
    // Row 10 at top (3000 / 300) - 1 overscan => startRow 9 => index 45
    assert.equal(res.startIndex, 45);
    // Visible rows 10..12 + 1 overscan => endRow 13 => index 65
    assert.equal(res.endIndex, 65);
    assert.equal(res.topSpacerHeight, 9 * 300);
    assert.equal(res.totalHeight, 2000 * 300);
  });
});

import {
  invalidateReadCache,
  isCacheableReadCommand,
  isMutatingCommand,
  makeCacheKey,
  peekReadCache,
  writeReadCache,
} from "../src/lib/queryCache";

describe("queryCache", () => {
  it("classifies read vs mutating commands accurately", () => {
    assert.equal(isCacheableReadCommand("get_home_snapshot"), true);
    assert.equal(isCacheableReadCommand("list_media"), true);
    assert.equal(isCacheableReadCommand("list_jobs"), false);
    assert.equal(isMutatingCommand("toggle_favorite"), true);
    assert.equal(isMutatingCommand("scan_folder"), true);
    assert.equal(isMutatingCommand("search"), false);
  });

  it("caches reads by normalized key and invalidates cleanly on mutation", () => {
    invalidateReadCache();
    const k1 = makeCacheKey("list_media", { limit: 12, mediaType: "movie" });
    const k2 = makeCacheKey("list_media", { mediaType: "movie", limit: 12 });
    assert.equal(k1, k2);

    writeReadCache("get_home_snapshot", undefined, { stats: { total_media: 3 } }, 5000, 1000);
    assert.deepEqual(peekReadCache("get_home_snapshot", undefined, 2000), { stats: { total_media: 3 } });
    assert.equal(peekReadCache("get_home_snapshot", undefined, 7000), undefined);

    writeReadCache("get_home_snapshot", undefined, { stats: { total_media: 4 } }, 5000, 1000);
    invalidateReadCache();
    assert.equal(peekReadCache("get_home_snapshot", undefined, 2000), undefined);
  });
});

