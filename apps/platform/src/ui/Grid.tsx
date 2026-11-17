import { copy2 } from "../i18n/iteration2";
import { msg } from "../i18n/ru";
import { useCallback, useEffect, useMemo, useState } from "react";
import DataEditor, {
  GridCellKind,
  TextCellEntry,
  type ProvideEditorCallback,
  type GridCell,
  type Item,
  type EditableGridCell,
  type Theme,
  type CustomCell,
  type CustomRenderer,
} from "@glideapps/glide-data-grid";
import "@glideapps/glide-data-grid/dist/index.css";
import { data } from "../lab/content";
import { canvasColor } from "./canvas-color";
import { Button, Badge } from "./primitives";

type AiCell = CustomCell<{ kind: "ai"; text: string; pending: boolean }>;
const numericFormat = new Intl.NumberFormat("ru-RU", {
  maximumFractionDigits: 2,
});
const aiRenderer: CustomRenderer<AiCell> = {
  kind: GridCellKind.Custom,
  isMatch: (cell): cell is AiCell =>
    "kind" in cell.data && cell.data.kind === "ai",
  draw: (args, cell) => {
    const { ctx, rect, theme } = args;
    ctx.save();
    ctx.beginPath();
    ctx.rect(rect.x, rect.y, rect.width, rect.height);
    ctx.clip();
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (cell.data.pending) {
      const offset = reduced ? 0 : (args.frameTime % 1200) / 1200;
      const gradient = ctx.createLinearGradient(
        rect.x - rect.width + offset * rect.width * 2,
        0,
        rect.x + offset * rect.width * 2,
        0,
      );
      gradient.addColorStop(0, theme.bgCell);
      gradient.addColorStop(0.5, theme.accentLight);
      gradient.addColorStop(1, theme.bgCell);
      ctx.fillStyle = gradient;
      ctx.fillRect(rect.x, rect.y, rect.width, rect.height);
      if (!reduced) args.requestAnimationFrame();
    }
    ctx.fillStyle = theme.textDark;
    ctx.font = `${theme.baseFontStyle} ${theme.fontFamily}`;
    ctx.textBaseline = "middle";
    ctx.fillText(cell.data.text, rect.x + 8, rect.y + rect.height / 2);
    ctx.restore();
    return true;
  },
};

const cellEditor: ProvideEditorCallback<GridCell> = (cell) =>
  cell.kind === GridCellKind.Text
    ? {
        editor: ({ value, onChange, isHighlighted, validatedSelection }) => {
          if (value.kind !== GridCellKind.Text) return null;
          return (
            <TextCellEntry
              aria-label={msg("cell_value")}
              highlight={isHighlighted}
              value={value.data}
              disabled={value.readonly}
              autoFocus={value.readonly !== true}
              validatedSelection={validatedSelection}
              onChange={(event) =>
                onChange({
                  ...value,
                  data: event.target.value,
                  displayData: event.target.value,
                })
              }
            />
          );
        },
      }
    : undefined;

export default function Grid({ stress = false }: { stress?: boolean }) {
  const [, refreshTheme] = useState("");
  useEffect(() => {
    const observer = new MutationObserver(() =>
      refreshTheme(
        `${document.documentElement.dataset.theme}:${document.documentElement.dataset.density}:${document.documentElement.dataset.direction}:${document.documentElement.dataset.accent}`,
      ),
    );
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: [
        "data-theme",
        "data-density",
        "data-direction",
        "data-accent",
      ],
    });
    return () => observer.disconnect();
  }, []);
  const [cells, setCells] = useState<Record<string, string>>({});
  const [generated, setGenerated] = useState(false);
  const [pending, setPending] = useState(false);
  useEffect(() => {
    if (!pending) return;
    const timer = setTimeout(() => {
      setGenerated(true);
      setPending(false);
    }, 900);
    return () => clearTimeout(timer);
  }, [pending]);
  const columns = useMemo(
    () => [
      { title: msg("tovar"), id: "name", width: 240 },
      { title: msg("sebestoimost_2"), id: "cost", width: 180 },
      { title: msg("dostavka"), id: "delivery", width: 150 },
      { title: msg("ii_chto_proverit"), id: "ai", width: 320 },
    ],
    [],
  );
  const getCellContent = useCallback(
    ([col, row]: Item): GridCell => {
      const p = data.products[row % data.products.length];
      const value =
        cells[`${col}:${row}`] ??
        [
          p.name + (stress ? ` · ${row + 1}` : ""),
          p.cost === null ? msg("net_dannyh") : String(p.cost),
          msg("net_dannyh"),
          generated
            ? msg("maket_proverte_dostavku_i_upakovku")
            : pending
              ? msg("v_rabote")
              : msg("ne_zapuskalos"),
        ][col];
      if (col === 3)
        return {
          kind: GridCellKind.Custom,
          data: { kind: "ai", text: value, pending },
          copyData: value,
          allowOverlay: false,
          readonly: true,
        } as AiCell;
      return {
        kind: GridCellKind.Text,
        data: value,
        displayData:
          (col === 1 || col === 2) &&
          value.trim() !== "" &&
          Number.isFinite(Number(value))
            ? numericFormat.format(Number(value))
            : value,
        contentAlign: col === 1 || col === 2 ? "right" : "left",
        allowOverlay: true,
        readonly: col === 0 || col === 3,
      };
    },
    [cells, generated, pending, stress],
  );
  const onCellEdited = useCallback(
    ([col, row]: Item, value: EditableGridCell) => {
      if ((col === 1 || col === 2) && value.kind === GridCellKind.Text)
        setCells((prev) => ({ ...prev, [`${col}:${row}`]: value.data }));
    },
    [],
  );
  const styles = getComputedStyle(document.documentElement);
  const color = (v: string) => canvasColor(styles.getPropertyValue(v).trim());
  const theme: Partial<Theme> = {
    accentColor: color("--accent"),
    accentLight: color("--accent-soft"),
    textDark: color("--text"),
    textMedium: color("--muted"),
    textLight: color("--muted"),
    textHeader: color("--text"),
    bgCell: color("--surface"),
    bgCellMedium: color("--surface"),
    bgHeader: color("--sidebar"),
    bgHeaderHasFocus: color("--accent-soft"),
    bgHeaderHovered: color("--surface-hover"),
    borderColor: color("--border"),
    fontFamily: styles.getPropertyValue("--font").trim(),
    baseFontStyle: styles.getPropertyValue("--density-text").trim(),
    headerFontStyle: `600 ${styles.getPropertyValue("--density-text").trim()}`,
  };
  return (
    <div>
      <div className="row-between grid-toolbar">
        <Badge tone="info">
          {stress
            ? msg("10_000_strok_nagruzochnyi_maket")
            : copy2.f13(data.products.length)}
        </Badge>
        <span role="status" aria-live="polite">
          {pending ? msg("v_rabote") : generated ? msg("gotovo") : ""}
        </span>
        <Button
          disabled={pending}
          onClick={() => {
            setGenerated(false);
            setPending(true);
          }}
        >
          {msg("zapolnit_ii_kolonku_v_makete")}
        </Button>
      </div>
      <div
        className="canvas-grid"
        role="region"
        aria-label={msg("redaktiruemaya_ii_tablica")}
      >
        <DataEditor
          width="100%"
          height={400}
          columns={columns}
          rows={stress ? 10000 : data.products.length}
          customRenderers={[aiRenderer]}
          getCellContent={getCellContent}
          onCellEdited={onCellEdited}
          rowMarkers="number"
          rowHeight={parseFloat(styles.getPropertyValue("--row"))}
          headerHeight={parseFloat(styles.getPropertyValue("--row"))}
          theme={theme}
          smoothScrollY
          getCellsForSelection={true}
          provideEditor={cellEditor}
        />
      </div>
      <p className="small muted">
        {msg("enter_pravit_yacheiku_vvod_hranitsya_do_uhoda_s_ekrana_i")}
      </p>
    </div>
  );
}
