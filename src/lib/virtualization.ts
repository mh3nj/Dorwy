export interface VirtualWindowInput {
  scrollTop: number;
  viewportHeight: number;
  itemCount: number;
  columnCount: number;
  rowHeight: number;
  overscanRows?: number;
}

export interface VirtualWindowResult {
  startIndex: number;
  endIndex: number;
  totalRows: number;
  totalHeight: number;
  topSpacerHeight: number;
  bottomSpacerHeight: number;
}

/**
 * Computes exact rendered item slice and top/bottom spacer heights for
 * virtualized grid and table views without touching the DOM.
 */
export function computeVirtualWindow({
  scrollTop,
  viewportHeight,
  itemCount,
  columnCount,
  rowHeight,
  overscanRows = 2,
}: VirtualWindowInput): VirtualWindowResult {
  if (itemCount <= 0 || rowHeight <= 0) {
    return {
      startIndex: 0,
      endIndex: 0,
      totalRows: 0,
      totalHeight: 0,
      topSpacerHeight: 0,
      bottomSpacerHeight: 0,
    };
  }

  const cols = Math.max(1, Math.floor(columnCount));
  const totalRows = Math.ceil(itemCount / cols);
  const totalHeight = totalRows * rowHeight;

  const clampedScroll = Math.max(0, Math.min(scrollTop, totalHeight));
  const visibleStartRow = Math.floor(clampedScroll / rowHeight);
  const visibleRowCount = Math.max(1, Math.ceil(viewportHeight / rowHeight));

  const startRow = Math.max(0, visibleStartRow - overscanRows);
  const endRow = Math.min(totalRows, visibleStartRow + visibleRowCount + overscanRows);

  const startIndex = startRow * cols;
  const endIndex = Math.min(itemCount, endRow * cols);

  return {
    startIndex,
    endIndex,
    totalRows,
    totalHeight,
    topSpacerHeight: startRow * rowHeight,
    bottomSpacerHeight: Math.max(0, (totalRows - endRow) * rowHeight),
  };
}
