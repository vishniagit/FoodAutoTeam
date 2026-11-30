import * as ChartMenu from "@radix-ui/react-popover";
import { SlidersHorizontal, Maximize2, Settings2 } from "lucide-react";
import { charts as t } from "../i18n/charts";
import { Button } from "./primitives";
import { type ChartSettings } from "./chart-model";
import { downloadCSV, downloadPNG, downloadXLSX } from "./chart-download";
import { Field } from "./ChartSettingsSheet";
import { useChartView } from "./useChartView";

export function renderChartMenu({
  props,
  label,
  preferences,
  breakdownChoices,
  dataset,
  views,
  view,
  effective,
  data,
  figure,
  menu,
  menuDismissedByScroll,
  open,
  setOpen,
  menuOpen,
  setMenuOpen,
  busy,
  screenActive,
  title,
  basis,
  empty,
  action,
  viewName,
}: Pick<ReturnType<typeof useChartView>,
  "props" | "label" | "preferences" | "breakdownChoices" | "dataset" | "views" | "view" | "effective" | "data" | "figure" | "menu" | "menuDismissedByScroll" | "open" | "setOpen" | "menuOpen" | "setMenuOpen" | "busy" | "screenActive" | "title" | "basis" | "empty" | "action" | "viewName"
>) {
  return (
    <ChartMenu.Root open={menuOpen && screenActive} onOpenChange={setMenuOpen}>
      <ChartMenu.Trigger asChild>
        <Button ref={menu} className="chart-menu-trigger" variant="ghost" size="icon" aria-label={t.actions}>
          <SlidersHorizontal size={18} aria-hidden="true" />
        </Button>
      </ChartMenu.Trigger>
      <ChartMenu.Portal container={document.fullscreenElement ?? undefined}>
        <ChartMenu.Content className="chart-menu" aria-label={t.actions} align="end" sideOffset={4}
          collisionPadding={12} hideWhenDetached
          onCloseAutoFocus={(event) => {
            if (open || menuDismissedByScroll.current) event.preventDefault();
            menuDismissedByScroll.current = false;
          }}>
        <Field
          label={t.view}
          value={view}
          options={views.map((value) => ({
            value,
            label: viewName(value),
          }))}
          onChange={(value) =>
            preferences.update({
              view: value as ChartSettings["view"],
              mode: value === "percent" ? "share" : "absolute",
            })
          }
        />
        <Button
          variant="ghost"
          onClick={() => {
            setMenuOpen(false);
            setOpen(true);
          }}
          icon={<Settings2 size={16} />}
        >
          {t.settings}
        </Button>
        <Button
          variant="ghost"
          aria-label={t.fullscreen}
          onClick={() =>
            void action(async () => {
              if (document.fullscreenElement)
                await document.exitFullscreen();
              else await figure.current?.requestFullscreen();
            })
          }
        >
          <Maximize2 size={16} /> {t.fullscreen}
        </Button>
        <Button
          variant="ghost"
          disabled={busy || view === "table" || empty}
          onClick={() =>
            void action(() => downloadPNG(figure.current!, title, data))
          }
        >
          {t.png}
        </Button>
        <Button
          variant="ghost"
          disabled={busy}
          onClick={() => downloadCSV(data, title)}
        >
          {t.csv}
        </Button>
        <Button
          variant="ghost"
          disabled={busy}
          onClick={() =>
            void action(() =>
              downloadXLSX(data, effective, title, basis, {
                breakdown: breakdownChoices?.find(
                  (b) => b.id === effective.breakdown,
                )?.label,
                series: Object.fromEntries(
                  dataset.series.map((s) => [s.id, s.label]),
                ),
              }),
            )
          }
        >
          {t.xlsx}
        </Button>
        {!props.snapshot &&
          !props.reportContext &&
          !/^\/reports(?:\/|$)/.test(window.location.pathname) &&
          preferences.canReport && (
            <Button
              variant="ghost"
              onClick={() => {
                const token = crypto.randomUUID();
                sessionStorage.setItem(
                  "slimteam.chart-transfer." + token,
                  JSON.stringify({
                    label,
                    data: dataset,
                    settings: effective,
                    basis,
                    source: props.reportSource,
                    owner: preferences.owner,
                    query: props.reportQuery
                      ? {
                          ...props.reportQuery,
                          metrics: effective.metric
                            ? [effective.metric]
                            : props.reportQuery.metrics,
                          period: data.range
                            ? {
                                since: data.range[0],
                                until: data.range[1],
                              }
                            : props.reportQuery.period,
                          dimensions:
                            effective.breakdown === "categories"
                              ? ["category", "provider"]
                              : effective.breakdown === "products"
                                ? ["sku"]
                                : props.reportQuery.dimensions?.map(
                                    (d) =>
                                      ["day", "week", "month"].includes(d)
                                        ? effective.grain
                                        : d,
                                  ),
                          compare:
                            props.comparison &&
                            props.comparison !== "none"
                              ? props.comparison
                              : effective.compare === "previous" ||
                                  effective.mode === "change"
                                ? "previous_period"
                                : null,
                          filters: {
                            ...props.reportQuery.filters,
                            ...(dataset.series.some((s) =>
                              ["wb", "ozon", "ym"].includes(s.id),
                            )
                              ? {
                                  provider: dataset.series
                                    .filter(
                                      (s) =>
                                        !effective.hidden.includes(s.id),
                                    )
                                    .map((s) => s.id),
                                }
                              : {}),
                          },
                        }
                      : undefined,
                    at: Date.now(),
                  }),
                );
                window.location.assign("/reports?chart=" + token);
              }}
            >
              {t.report}
            </Button>
          )}
        </ChartMenu.Content>
      </ChartMenu.Portal>
    </ChartMenu.Root>
  );
}
