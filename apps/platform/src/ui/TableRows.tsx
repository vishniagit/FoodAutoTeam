import {
  Children,
  Fragment,
  isValidElement,
  type ReactElement,
  type ReactNode,
  type HTMLAttributes,
} from "react";
import { DataTable } from "./data";
import type { ContextAction } from "./ContextMenu";
import type { ColumnKind } from "./table-meta";

type Markup = {
  children?: ReactNode;
  value?: unknown;
  metric?: { value?: string | number | null; complete?: boolean };
  className?: string;
  colSpan?: number;
  actions?: ContextAction[];
  label?: string;
  rowSpan?: number;
  "data-sort-value"?: string | number;
} & HTMLAttributes<HTMLTableRowElement>;
function elements(
  children: ReactNode,
  containers: string[] = [],
): ReactElement<Markup>[] {
  return Children.toArray(children).flatMap((child) =>
    !isValidElement<Markup>(child)
      ? []
      : child.type === Fragment || containers.includes(String(child.type))
        ? elements(child.props.children, containers)
        : [child],
  );
}
/** Read the cell's source value, including formatted Value/DateValue components. */
export function cellValue(node: ReactNode): string | number {
  if (typeof node === "string" || typeof node === "number") return node;
  if (Array.isArray(node)) return node.map(cellValue).join(" ");
  if (!isValidElement<Markup>(node)) return "";
  if (
    typeof node.props.value === "string" ||
    typeof node.props.value === "number"
  )
    return node.props.value;
  const source =
    node.props.value && typeof node.props.value === "object"
      ? (node.props.value as { value?: string | number | null })
      : node.props.metric;
  if (
    source &&
    (typeof source.value === "string" || typeof source.value === "number")
  )
    return source.value;
  return node.props.children == null
    ? (node.props.label ?? "")
    : cellValue(node.props.children);
}
type RenderedRow = {
  id: string;
  cells: (ReactElement<Markup> | undefined)[];
  source: ReactElement<Markup>;
};

/** Compositional entry point to DataTable: existing cell controls and row actions keep their handlers. */
export function TableRows({
  tableId,
  caption,
  headings,
  children,
  defaultVisible,
  columnIds,
  columnKinds,
  emptyState,
  wide,
  scrollOnPhone,
}: {
  tableId: string;
  caption: string;
  headings: ReactNode;
  children: ReactNode;
  defaultVisible?: number[];
  columnIds?: string[];
  columnKinds?: readonly ColumnKind[];
  emptyState?: ReactNode;
  /** H18: a genuinely wide analytical table (e.g. months as columns). */
  wide?: boolean;
  scrollOnPhone?: boolean;
}) {
  const headers = elements(headings, ["tr", "thead"]).map((child) =>
    child.type === "th" ? child.props.children : child,
  );
  // Shared helpers pass string[]; literal table migrations pass the existing header cells.
  const labels = headers.length ? headers : Children.toArray(headings);
  const spans = new Map<
    number,
    { cell: ReactElement<Markup>; remaining: number }
  >();
  const data: RenderedRow[] = elements(children, ["tbody"]).map(
    (source, index) => {
      const cells: RenderedRow["cells"] = [];
      for (const [column, span] of spans) {
        cells[column] = span.cell;
        if (--span.remaining === 0) spans.delete(column);
      }
      let cursor = 0;
      for (const cell of elements(source.props.children)) {
        while (cells[cursor]) cursor++;
        cells[cursor] = cell;
        if ((cell.props.rowSpan ?? 1) > 1)
          spans.set(cursor, { cell, remaining: cell.props.rowSpan! - 1 });
        cursor += cell.props.colSpan ?? 1;
      }
      return { id: String(source.key ?? index), cells, source };
    },
  );
  const hasActions = data.some((row) => row.source.props.actions);
  const ids = labels.map((label, index) => {
    if (columnIds?.[index]) return columnIds[index];
    if (
      index === labels.length - 1 &&
      /^действи[ея]$/i.test(String(cellValue(label)))
    )
      return "actions";
    const name = /^(выбор|выбран|выбрано|выбрать|отметить)/i.test(
      String(cellValue(label)),
    )
      ? "select"
      : String(cellValue(label) || `column-${index}`);
    return labels.findIndex(
      (other) => cellValue(other) === cellValue(label),
    ) === index
      ? name
      : `${name}-${index}`;
  });
  const numeric = labels.map(
    (label, index) =>
      /сумм|цен[аыу]|колич|шт(?!\p{L})|дн(?!\p{L})|%|₽|выруч|стоим|прибыл|остат/iu.test(
        String(cellValue(label)),
      ) ||
      data.some(
        (row) =>
          /numeric|money/.test(row.cells[index]?.props.className ?? "") ||
          typeof cellValue(row.cells[index]) === "number",
      ),
  );
  const columns = labels
    .filter((_, index) => !(hasActions && index === labels.length - 1))
    .map((label, index) => ({
      id: ids[index],
      size: ids[index] === "select" ? 48 : 120,
      enableHiding: ids[index] !== "select",
      enableSorting: !["select", "actions"].includes(ids[index]),
      // A checkbox column is 48 px wide: its label is for screen readers only.
      header: () => ids[index] === "select" ? <span className="sr-only">{label}</span> : label,
      meta: {
        label: String(cellValue(label) || ids[index]),
        kind: columnKinds?.[index],
        // Unknown stays undefined so the shared kind inference can still see dates, codes and text.
        numeric: numeric[index] || undefined,
        actions: ids[index] === "actions",
      },
      accessorFn: (row: RenderedRow) => {
        const raw =
          row.cells[index]?.props["data-sort-value"] ??
          cellValue(row.cells[index]);
        const number = Number(
          String(raw)
            .replace(/[\s₽%]/g, "")
            .replace(",", ".")
            .replace("−", "-"),
        );
        return numeric[index] && String(raw).trim() && Number.isFinite(number)
          ? number
          : raw;
      },
      cell: ({ row }: { row: { original: RenderedRow } }) => {
        const cell = row.original.cells[index];
        return cell ? cell.props.children : null;
      },
    }));
  return (
    <DataTable
      tableId={tableId}
      caption={caption}
      data={data}
      columns={columns}
      emptyState={emptyState}
      wide={wide}
      scrollOnPhone={scrollOnPhone}
      defaultVisible={(
        defaultVisible ??
        labels
          .map((_, i) => i)
          .filter((i) => labels.length <= 8 || i < 6 || i === labels.length - 1)
      ).map((i) => ids[i])}
      rowProps={(row) =>
        Object.fromEntries(
          Object.entries(row.source.props).filter(
            ([key]) => !["children", "actions", "label"].includes(key),
          ),
        )
      }
      cellProps={(row, id) =>
        Object.fromEntries(
          Object.entries(row.cells[ids.indexOf(id)]?.props ?? {}).filter(
            ([key]) => !["children", "colSpan", "rowSpan"].includes(key),
          ),
        )
      }
      renderRow={(row, props, cells) =>
        row.cells.length === 1 && (row.cells[0]?.props.colSpan ?? 1) > 1 ? (
          <tr {...props}>
            <td colSpan={Children.count(cells)}>
              {row.cells[0]?.props.children}
            </td>
          </tr>
        ) : (
          <tr {...props} data-interaction-row>
            {cells}
          </tr>
        )
      }
      actions={hasActions ? (row) => row.source.props.actions ?? [] : undefined}
    />
  );
}
