import { useProductTags } from "../settings/ProductTags";
import { displayFilters, useDisplaySettings } from "../settings/display-model";
import { ParameterLink } from "../settings/ParameterLink";
import { LossValue, lossRequest } from "./LostRevenue";
import { ms1 } from "../../i18n/ms1";
import { ExplainValue } from "../../explain/ExplainValue";
import { type ExplainRequest } from "../../explain/model";
import { flushTablePreferences, useRegistryTableState } from "../../ui/table-preferences";
import {
  DrillLink,
  useDrillDown,
  useScreenState,
  useScreenParams,
} from "../../experience/Navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { ArrowUpRight, ArrowUp, ArrowDown } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import { usePrefs } from "../../shell/preferences";
import { Delta, Checkbox } from "../../ui/primitives";
import { p } from "./copy";
import { columnNames, defaultFilters, defaultView, filtersFor, productRef, registryPrefs, type Column, type Filters, type Product } from "./model";
import { Channels, Photo, Trend, Value } from "./shared";
import { catalogResult, download as downloadCatalog } from "./catalog-model";
import { StatusBadge } from "./ProductStatus";
import { useStatusReasons } from "./status-api";
import { s } from "./status-copy";
import {
  canChangeStatus,
  isOff,
  statusFilter,
  type Target,
} from "./status-model";
import { objectActions } from "../../ui/ContextMenu";
import { rangeSelection } from "../../ui/BulkBar";
import { useListKeyboard } from "../../ui/useShortcuts";
import { COLUMN_SIZES } from "./Products";

export function useProductRegistry({
  me,
  select,
  inspect,
}: {
  me: Me;
  select: (item: SearchItem) => void;
  inspect: (item: SearchItem) => void;
}) {
  const { update } = usePrefs(me);
  const client = useQueryClient();
  const display = useDisplaySettings();
  const tags = useProductTags();
  const prefs = registryPrefs(me.prefs.products);
  const reasons = useStatusReasons(me);
  const [offTargets, setOffTargets] = useState<Target[] | null>(null);
  const [restoreTargets, setRestoreTargets] = useState<Target[] | null>(null);
  const statusReason = (product: Product) =>
    product.status_reason_label ?? reasons.data?.find((r) => r.id === product.status_reason)?.label;
  const productTitle = (product: Product) => {
    if (display["display.product_name"] !== "Из каталога + карточка площадки") return product.name;
    const titles = Object.entries(product.marketplace_names ?? {}).flatMap(([provider, names]) =>
      names.map(name => `${provider.toUpperCase()} · ${name}`));
    return [product.name, ...titles].join("\n");
  };
  const finance = me.permissions.includes("finance.read");
  const [linkedAttention, setLinkedAttention] = useScreenState(
    "attention",
    (params) => params.get("attention") ?? "",
  );
  const [linkedFilters, setLinkedFilters] = useScreenState<Partial<Filters>>(
    "drill-filters",
    (params) => {
      return {
        ...(params.has("attention") ? defaultFilters : {}),
        ...(displayFilters(display).provider ? { provider: displayFilters(display).provider } : {}),
        ...(statusFilter(params.get("status")) !== undefined
          ? { status: statusFilter(params.get("status")) as Filters["status"] }
          : {}),
        ...(params.has("category")
          ? { category: params.get("category")! }
          : {}),
        ...(["all", "wb", "ozon", "ym"].includes(params.get("provider") ?? "")
          ? { provider: params.get("provider") as Filters["provider"] }
          : {}),
      };
    },
  );
  const attentionReason =
    linkedAttention === "no_cost"
      ? "cost"
      : linkedAttention === "true"
        ? ""
        : linkedAttention;
  const drillPeriod = useScreenParams().get("period") ?? undefined;
  const filters = {
    ...filtersFor(prefs.current, finance),
    ...linkedFilters,
    ...(linkedAttention === "true" ? { attention: true } : {}),
  };
  const screenParams = useScreenParams();
  const [mode, setMode] = useState(() => {
    const tab = screenParams.get("tab") || "registry";
    return [
      "registry",
      "audit",
      "matching",
      "matrix",
      "import",
      ...(me.permissions.includes("compliance.read") ? ["documents"] : []),
    ].includes(tab)
      ? tab
      : "registry";
  });
  const [query, setQuery] = useScreenState("search", filters.q);
  const [selected, setSelected] = useState<string[]>([]);
  const [onlyAttention, setOnlyAttention] = useState(false);
  const tablePrefs = useRegistryTableState("products.registry");
  const customFilters = prefs.layout === "table" ? tablePrefs.state.customFilters : undefined;
  const customQuery = customFilters?.length ? JSON.stringify(customFilters) : undefined;
  const [includeCost, setIncludeCost] = useState(false);

  const [tasks, setTasks] = useState(false);
  const root = useRef<HTMLDivElement>(null),
    anchor = useRef<string | undefined>(undefined),
    shift = useRef(false);
  const currentFilters = useRef("");
  currentFilters.current = JSON.stringify({
    filters,
    attentionReason,
    drillPeriod,
    onlyAttention,
    customQuery,
  });
  const keyboard = useListKeyboard(root);
  const drill = useDrillDown();
  const openProduct = (product: Product) =>
    drill(
      `/products/${encodeURIComponent(product.id)}${drillPeriod ? `?tab=sales&period=${encodeURIComponent(drillPeriod)}&provider=${filters.provider}` : ""}`,
      productRef(product),
    );
  const [selecting, setSelecting] = useState(false);
  function change(patch: Partial<Filters>) {
    setLinkedFilters({ ...linkedFilters, ...patch });
    if (patch.attention !== undefined) setLinkedAttention("");
    setSelected([]);
    update({
      products: {
        ...prefs,
        current: { ...prefs.current, filters: { ...filters, ...patch } },
      },
    });
  }
  useEffect(() => {
    if (query === filters.q) return;
    const timer = setTimeout(() => {
      setSelected([]);
      setLinkedFilters({ ...linkedFilters, q: query });
      update({
        products: {
          ...prefs,
          current: { ...prefs.current, filters: { ...filters, q: query } },
        },
      });
    }, 350);
    return () => clearTimeout(timer);
  });
  const listing = useInfiniteQuery({
    queryKey: [
      "platform",
      "products",
      "registry",
      me.id,
      drillPeriod,
      attentionReason,
      onlyAttention,
      customQuery,
      filters,
    ],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/products", {
          params: {
            query: {
              ...filters,
              attention_reason: attentionReason,
              only_attention: onlyAttention || undefined,
              custom_filters: customQuery,
              period: drillPeriod,
              cursor: pageParam,
              limit: 200,
            },
          },
          signal,
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: mode === "registry",
    staleTime: 60_000,
  });
  const pages = listing.data?.pages;
  const rows = useMemo(
    () => pages?.flatMap((page) => page.items) ?? [],
    [pages],
  );
  const showRegistryPhotos = rows.some((row) => row.photo_url);
  const explain = (metric: string, row: Product): ExplainRequest | undefined =>
    pages?.[0]?.period && { source: "products", metric, period: pages[0].period,
      filters: { sku: row.id, provider: metric === "stock" || !drillPeriod ? "all" : filters.provider } };
  const defaults = defaultView.columns!;
  const storedColumns = prefs.current.columns ?? defaults;
  const priorDefault = defaults.filter(column => column !== "lost_revenue");
  const chosenColumns = storedColumns.length === priorDefault.length && priorDefault.every(column => storedColumns.includes(column))
    ? defaults
    : storedColumns;
  const lossPeriod = pages?.[0]?.lost_revenue_period;
  const periodDays = (period?: { since: string; until: string } | null) =>
    period ? Math.round((Date.parse(period.until) - Date.parse(period.since)) / 86_400_000) + 1 : undefined;
  const lossDays = periodDays(lossPeriod), revenueDays = periodDays(pages?.[0]?.period);
  const lossLabel = lossDays ? p.lossFor(lossDays, finance) : finance ? ms1.lost : ms1.lostUnits;
  const revenueLabel = revenueDays ? p.revenueFor(revenueDays) : p.revenue;
  const availableColumns = (Object.keys(columnNames) as Column[]).filter(
    (c) => finance || !["revenue", "change", "channels"].includes(c),
  );
  function toggle(id: string, checked: boolean) {
    setSelected((old) =>
      rangeSelection(
        rows.map((r) => r.id),
        old,
        id,
        checked,
        anchor.current,
        shift.current,
      ),
    );
    anchor.current = id;
  }
  const actions = (r: Product) => [
    ...objectActions({
      open: () => openProduct(r),
      tab: () => openProduct(r),
      preview: () => inspect(productRef(r)),
      edit: me.permissions.includes("catalog.write")
        ? () => openProduct(r)
        : undefined,
      task: me.permissions.includes("tasks.write")
        ? () => {
            setSelected([r.id]);
            setTasks(true);
          }
        : undefined,
      code: r.code,
      href: `/products/${encodeURIComponent(r.id)}`,
      export: () => download.mutate([r.id]),
    }),
    ...(canChangeStatus(me.permissions)
      ? [
          {
            id: "sku-status",
            label: isOff(r.status) ? s.restore : s.disable,
            run: () =>
              isOff(r.status) ? setRestoreTargets([r]) : setOffTargets([r]),
          },
        ]
      : []),
  ];
  const activeFilters = [
    filters.status !== "active",
    !!filters.category,
    !!filters.tag,
    !!filters.abc,
    filters.stock_level !== "all",
    filters.lost_filter !== "all",
    filters.has_cost !== null,
  ].filter(Boolean).length;
  function sortHeader(id: Filters["sort"], label: string) {
    return (
      <button
        type="button"
        className="p4-sort"
        title={id === "revenue" ? p.revenueBasis : undefined}
        onClick={() =>
          change({
            sort: id,
            direction:
              filters.sort === id && filters.direction === "asc"
                ? "desc"
                : "asc",
          })
        }
      >
        {label}
        {filters.sort === id &&
          (filters.direction === "asc" ? (
            <ArrowUp size={14} />
          ) : (
            <ArrowDown size={14} />
          ))}
      </button>
    );
  }
  const columns: ColumnDef<Product>[] = [
    {
      id: "select",
      header: () => (
        <Checkbox
          label={p.selectAll}
          checked={
            rows.length > 0 && rows.every((r) => selected.includes(r.id))
          }
          onChange={(v) => setSelected(v ? rows.map((r) => r.id) : [])}
        />
      ),
      cell: ({ row: { original: r } }) => (
        <span
          onClickCapture={(e) => {
            shift.current = e.shiftKey;
          }}
        >
          <Checkbox
            label={`${p.select} ${r.name}`}
            checked={selected.includes(r.id)}
            onChange={(v) => toggle(r.id, v)}
          />
        </span>
      ),
    },
    {
      id: "name",
      accessorFn: (product) => `${product.name} ${product.code}`,
      size: 204,
      meta: { label: p.title },
      header: () => sortHeader("name", p.title),
      cell: ({ row: { original: r } }) => (
        <div className="p4-product-cell">
          <button
            className="product-cell"
            data-focus-key={`product-preview:${r.id}`}
            onClick={() => openProduct(r)}
            title={`${p.open}: ${r.name}`}
          >
            {showRegistryPhotos && <Photo product={r} />}
            <span>
              <strong title={productTitle(r)}>{r.name}</strong>
              <small>{r.code}</small>
            </span>
          </button>
          <DrillLink
            compact
            href={`/products/${encodeURIComponent(r.id)}${drillPeriod ? `?tab=sales&period=${encodeURIComponent(drillPeriod)}&provider=${filters.provider}` : ""}`}
            title={p.open}
            object={productRef(r)}
          >
            <span data-action="open">
              <ArrowUpRight size={16} />
            </span>
          </DrillLink>
        </div>
      ),
    },
    ...availableColumns.map((id): ColumnDef<Product> => ({
      id,
      accessorFn: (product) =>
        id === "revenue"
          ? product.revenue.value
          : id === "lost_revenue"
            ? (finance ? product.lost_revenue?.amount.value : product.lost_revenue?.units.value)
          : id === "change"
            ? product.change_pct.value
            : id === "stock"
              ? product.stock.value
              : id === "status"
                ? product.status
                : id === "channels"
                  ? product.channels
                      .map((channel) => channel.provider)
                      .join(" ")
                  : product.sparkline.map((point) => point.day).join(" "),
      size: COLUMN_SIZES[id] ?? 112,
      meta: {
        numeric: ["revenue", "change", "stock", "lost_revenue"].includes(id),
        label: id === "lost_revenue" ? lossLabel : id === "revenue" ? revenueLabel : columnNames[id],
      },
      header: ["revenue", "stock", "lost_revenue"].includes(id)
        ? () => id === "lost_revenue" ? <span className="parameter-heading">
          {sortHeader(id, lossLabel)}<ParameterLink parameter="products.lost_days" label={lossLabel} />
        </span> : sortHeader(id as Filters["sort"], id === "revenue" ? revenueLabel : columnNames[id])
        : columnNames[id],
      cell: ({ row: { original: r } }) =>
        id === "revenue" ? (
          <ExplainValue request={explain("revenue", r)} label={p.revenue}><Value interactive={false} value={r.revenue} currency /></ExplainValue>
        ) : id === "lost_revenue" ? (
          <LossValue value={r.lost_revenue} finance={finance} request={lossRequest(lossPeriod, { sku: r.id, provider: filters.provider })} />
        ) : id === "change" ? (
          <Delta
            value={
              r.change_pct.value === null ? null : Number(r.change_pct.value)
            }
          />
        ) : id === "trend" ? (
          <Trend product={r} />
        ) : id === "channels" ? (
          <Channels product={r} />
        ) : id === "stock" ? (
          <ExplainValue request={explain("stock", r)} attention={r.attention} label={p.stock}><Value interactive={false} value={r.stock} snapshotAt={r.stock_as_of} /></ExplainValue>
        ) : (
          <StatusBadge product={r} reason={statusReason(r)} />
        ),
    })),
  ];
  const download = useMutation({
    mutationFn: async (ids: string[] = selected) => {
      await flushTablePreferences(client);
      const file = await result(
        api.POST("/v3/products/export", { body: { ids } }),
      );
      const bytes = Uint8Array.from(atob(file.content_base64), (c) =>
        c.charCodeAt(0),
      );
      const url = URL.createObjectURL(
        new Blob([bytes], { type: file.media_type }),
      );
      const a = document.createElement("a");
      a.href = url;
      a.download = file.filename;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
    onError: () => toast.error(p.failed),
  });
  const extended = useMutation({
    mutationFn: async () =>
      downloadCatalog(
        await catalogResult(
          api.POST("/v3/products/catalog/export", {
            body: { ids: selected, include_cost: finance && includeCost },
          }),
        ),
      ),
    onError: (error: Error) => toast.error(error.message),
  });
  return {
    me,
    select,
    inspect,
    update,
    tags,
    prefs,
    offTargets,
    setOffTargets,
    restoreTargets,
    setRestoreTargets,
    statusReason,
    productTitle,
    finance,
    setLinkedAttention,
    setLinkedFilters,
    attentionReason,
    drillPeriod,
    filters,
    mode,
    setMode,
    query,
    setQuery,
    selected,
    setSelected,
    onlyAttention,
    setOnlyAttention,
    customFilters,
    customQuery,
    includeCost,
    setIncludeCost,
    tasks,
    setTasks,
    root,
    shift,
    currentFilters,
    keyboard,
    openProduct,
    selecting,
    setSelecting,
    change,
    listing,
    pages,
    rows,
    explain,
    chosenColumns,
    lossLabel,
    toggle,
    actions,
    activeFilters,
    columns,
    download,
    extended,
  };
}
