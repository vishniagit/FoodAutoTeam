import { useRef, type ReactNode } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";

/** Keep large task lists interactive while retaining every row through scrolling. */
export function VirtualTaskList<T extends { id: string }>({
  items,
  renderItem,
  label,
}: {
  items: T[];
  renderItem: (item: T) => ReactNode;
  label: string;
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const virtualizer = useVirtualizer({
    count: items.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => 88,
    getItemKey: (index) => items[index].id,
    overscan: 4,
  });
  return (
    <div
      ref={scroll}
      className="virtual-task-list"
      role="list"
      aria-label={label}
      data-row-count={items.length}
      tabIndex={0}
    >
      <div
        className="virtual-task-space"
        style={{ height: virtualizer.getTotalSize() }}
      >
        {virtualizer.getVirtualItems().map((row) => (
          <div
            key={row.key}
            ref={virtualizer.measureElement}
            data-index={row.index}
            role="listitem"
            aria-posinset={row.index + 1}
            aria-setsize={items.length}
            className="virtual-task-row"
            style={{ transform: `translateY(${row.start}px)` }}
          >
            {renderItem(items[row.index])}
          </div>
        ))}
      </div>
    </div>
  );
}
