import { flexRender } from "@tanstack/react-table";
import { Button } from "./primitives";
import { ContextMenu } from "./ContextMenu";
import { tableCopy as t } from "./table-copy";
import { CARD_PAGE, useDataTable } from "./useDataTable";
import { kindClasses } from "./table-cells";

export function renderRegistryCards<T>({
  caption,
  onOpen,
  openOnDoubleClick,
  cardCount,
  setCardCount,
  descriptors,
  rows,
  kindOf,
  context,
  hasActions,
}: Pick<ReturnType<typeof useDataTable<T>>,
  "caption" | "onOpen" | "openOnDoubleClick" | "cardCount" | "setCardCount" | "descriptors" | "rows" | "kindOf" | "context" | "hasActions"
>) {
  return (
    <>
    <div className="data-cards" role="list" aria-label={caption}>
      {rows.slice(0, cardCount).map((row) => {
        const card = (
          <div
            className="data-card"
            role="listitem"
            data-interaction-row
            tabIndex={onOpen ? 0 : undefined}
            onKeyDown={(e) => {
              if (e.key === "Enter" && e.target === e.currentTarget)
                onOpen?.(row.original);
            }}
            onClick={(e) => {
              if (
                onOpen &&
                !openOnDoubleClick &&
                !(e.target as Element).closest(
                  "button,a,input,select,textarea,[role=checkbox],[role=combobox]",
                )
              )
                onOpen(row.original);
            }}
            onDoubleClick={() => {
              if (openOnDoubleClick) onOpen?.(row.original);
            }}
          >
            <dl>
              {row.getVisibleCells().map((cell) => (
                <div
                  key={cell.id}
                  className={kindClasses(kindOf(cell.column.id))}
                >
                  <dt>
                    {descriptors.find((c) => c.id === cell.column.id)?.label}
                  </dt>
                  <dd>
                    {flexRender(
                      cell.column.columnDef.cell,
                      cell.getContext(),
                    )}
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        );
        return hasActions ? (
          <ContextMenu
            key={row.id}
            label={caption}
            actions={context(row.original)}
          >
            {card}
          </ContextMenu>
        ) : (
          <div key={row.id}>{card}</div>
        );
      })}
    </div>
    {rows.length > cardCount && (
      <Button
        type="button"
        className="data-cards-more"
        onClick={() => setCardCount((count) => count + CARD_PAGE * 2)}
      >
        {t.more(rows.length - cardCount)}
      </Button>
    )}
    </>
  );
}
