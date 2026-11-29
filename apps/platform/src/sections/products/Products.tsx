import { TagAssignment, useProductTags } from "../settings/ProductTags";
import { displayFilters, useDisplaySettings } from "../settings/display-model";
import { ParameterLink } from "../settings/ParameterLink";
import { LossValue, lossRequest } from "./LostRevenue";
import { ms1 } from "../../i18n/ms1";
import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionFilter } from "../../explain/AttentionFilter";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { type ExplainRequest } from "../../explain/model";
import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { BlockMenu } from "../../ui/BlockMenu";
import { SavedViews } from "../../ui/SavedViews";
import { FormSection } from "../../ui/primitives";
import { OverflowActions } from "../../ui/OverflowActions";
import { flushTablePreferences, useRegistryTableState } from "../../ui/table-preferences";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import {
  DrillLink,
  useDrillDown,
  useScreenState,
  useScreenParams,
} from "../../experience/Navigation";
import PeriodPicker from "../../ui/PeriodPicker";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
  LayoutGrid,
  List,
  ArrowUpRight,
  SlidersHorizontal,
  ArrowUp,
  ArrowDown,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import { usePrefs } from "../../shell/preferences";
import { QueryState } from "../../shell/Screens";
import {
  Badge,
  Delta,
  Button,
  Checkbox,
  EmptyState,
  FilterChip,
  Input,
  Select,
  PageHeader,
} from "../../ui/primitives";
import { Dialog, Popover } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import { ProductTable } from "./ProductTable";
import { date } from "../../lib/format";
import { p } from "./copy";
import {
  columnNames,
  defaultFilters,
  defaultView,
  filtersFor,
  productRef,
  registryPrefs,
  type Column,
  type Filters,
  type Product,
  type View,
} from "./model";
import { Channels, Photo, Trend, Value } from "./shared";
import { Matching } from "./Matching";
import { CatalogDocuments } from "./CatalogDocuments";
import Wizard from "../imports/Wizard";
import { CatalogImport } from "./CatalogImport";
import { CatalogMatrix } from "./CatalogMatrix";
import { matrix } from "./matrix-copy";
import { c } from "./catalog-copy";
import { catalogResult, download as downloadCatalog } from "./catalog-model";
import "./products.css";
import { StatusBadge, SwitchOffDialog, RestoreDialog } from "./ProductStatus";
import { SwitchOffCandidates } from "./SwitchOffCandidates";
import { AuditRegistry } from "./CardAudit";
import { auditCopy } from "./audit-model";
import { useStatusReasons } from "./status-api";
import { s } from "./status-copy";
import {
  canChangeStatus,
  isOff,
  statusFilter,
  type Target,
} from "./status-model";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import {
  BulkBar,
  rangeSelection,
  runBulk,
  type BulkResult,
} from "../../ui/BulkBar";
import { useListKeyboard } from "../../ui/useShortcuts";
import { p24 } from "../../i18n/p24";
import { productDrag, useObjectFileDrop } from "../../ui/DragDrop";

/** Widths that fit the longest real value (e.g. "1 026 449,47 ₽") without clipping. */
const COLUMN_SIZES: Record<string, number> = {
  revenue: 148,
  change: 88,
  stock: 88,
  lost_revenue: 148,
  trend: 104,
  channels: 112,
  status: 144,
};

export default function Products({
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
  const lossLabel = finance ? ms1.lost : ms1.lostUnits;
  const lossPeriod = pages?.[0]?.lost_revenue_period;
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
        label: id === "lost_revenue" ? lossLabel : columnNames[id],
      },
      header: ["revenue", "stock", "lost_revenue"].includes(id)
        ? () => id === "lost_revenue" ? <span className="parameter-heading">
          {sortHeader(id, lossLabel)}<ParameterLink parameter="products.lost_days" label={lossLabel} />
        </span> : sortHeader(id as Filters["sort"], columnNames[id])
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
  return (
    <BlockMenu kind="table" evidence={{ filters }} download={() => download.mutateAsync(selected)}
    >
      <ScreenLayout
        page={`products:${mode}`}
        ref={root}
      tabIndex={-1}
      className={mode === "matrix" ? "stack" :
        `stack products-page p4-products ${["", "off"].includes(filters.status) ? "sku-registry-off" : ""}`}
    >
      <PageHeader
        title={p.title}
        subtitle={
          ["audit", "matrix"].includes(mode) ? "" : pages?.[0]
            ? `${p.countProducts(pages[0].total)} · ${date(pages[0].period.since).slice(0, 5)}–${date(pages[0].period.until).slice(0, 5)}`
            : p.loading
        }
      />
      <Tabs
        value={mode}
        onChange={setMode}
        label={p.view}
        items={[
          { value: "registry", label: p.registry },
          { value: "audit", label: auditCopy.registry },
          { value: "matching", label: p.matching },
          { value: "matrix", label: matrix.title },
          ...(me.permissions.includes("compliance.read")
            ? [{ value: "documents", label: c.documents }]
            : []),
          { value: "import", label: c.imports },
        ]}
      />
      {mode === "audit" ? (
        <AuditRegistry me={me} />
      ) : mode === "matching" ? (
        <Matching me={me} open={select} />
      ) : mode === "matrix" ? (
        <CatalogMatrix me={me} />
      ) : mode === "documents" ? (
        <CatalogDocuments me={me} />
      ) : mode === "import" ? (
        new URLSearchParams(location.search).get("advanced") === "1" ? <CatalogImport me={me} /> : (
          <Wizard me={me} initialTarget="products" fileNote={
            <p className="muted">
              {c.importHint} <DrillLink href="/products?tab=matrix" title={matrix.upload} />.
            </p>
          } />
        )
      ) : (
        <>
            <ScreenBlock id="signals" title={layoutCopy.signals}>
              <SwitchOffCandidates me={me} />
            </ScreenBlock>
            <Toolbar
            count={activeFilters}
            search={
              <Input
                label={p.search}
                maxLength={120}
                placeholder={p.searchHint}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            }
              actions={
                <>
                  <SavedViews
              me={me}
              registry="products"
              tableIds={["products.registry"]}
              state={{
                filters,
                layout: prefs.layout,
                columns: prefs.current.columns,
              }}
              defaults={{
                filters: defaultFilters,
                layout: "table",
                columns: defaultView.columns,
              }}
              onChange={(state) => {
                setQuery(
                  String((state.filters as Filters | undefined)?.q ?? ""),
                );
                setLinkedFilters({});
                setLinkedAttention("");
                setSelected([]);
                update({
                  products: {
                    ...prefs,
                    layout: (state.layout ?? "table") as "table" | "tiles",
                    current: {
                      name: p.all,
                      filters: state.filters as View["filters"],
                      columns: state.columns as View["columns"],
                    },
                  },
                });
              }}
            />
              <OverflowActions>
                {" "}
                {keyboard}
                <Button
                  disabled={selecting || !pages?.[0].total}
                  onClick={() => {
                    setSelecting(true);
                    void (async () => {
                      const scope = currentFilters.current,
                        ids: string[] = [];
                      let cursor: string | undefined;
                      do {
                        const page = await result(
                          api.GET("/v3/products", {
                            params: {
                              query: {
                                ...filters,
                                attention_reason: attentionReason,
                                only_attention: onlyAttention || undefined,
                                custom_filters: customQuery,
                                period: drillPeriod,
                                cursor,
                                limit: 200,
                              },
                            },
                          }),
                        );
                        ids.push(...page.items.map((r) => r.id));
                        cursor = page.next_cursor ?? undefined;
                        if (ids.length > 10_000) throw new Error(p24.tooMany);
                      } while (cursor);
                      if (scope === currentFilters.current)
                        setSelected([...new Set(ids)]);
                    })()
                      .catch(() => toast.error(p.failed))
                      .finally(() => setSelecting(false));
                  }}
                >
                  {p24.all}
                </Button>
                <Button
                  disabled={extended.isPending}
                  onClick={() => extended.mutate()}
                >
                  {c.extended}
                </Button>
                {finance && (
                  <label className="inline">
                    <Checkbox
                      label={c.finance}
                      checked={includeCost}
                      onChange={setIncludeCost}
                    />
                    <span>{c.finance}</span>
                  </label>
                )}
              </OverflowActions>
                </>
              }
            >
            <Select
              label={p.market}
              value={filters.provider}
              onChange={(provider) =>
                change({ provider: provider as Filters["provider"] })
              }
              options={p.markets}
            />
            <Select
              label={p.status}
              value={filters.status || "all"}
              onChange={(value) =>
                change({ status: statusFilter(value) as Filters["status"] })
              }
              options={s.filters}
            />
            <FilterChip
              active={filters.attention}
              onClick={() => change({ attention: !filters.attention })}
            >
              {p.attention}
            </FilterChip>
            <span className="grow" />
            <Button
              size="compact"
              icon={<List size={16} />}
              variant={prefs.layout === "table" ? "secondary" : "ghost"}
              onClick={() =>
                update({ products: { ...prefs, layout: "table" } })
              }
            >
              {p.table}
            </Button>
            <Button
              size="compact"
              icon={<LayoutGrid size={16} />}
              variant={prefs.layout === "tiles" ? "secondary" : "ghost"}
              onClick={() =>
                update({ products: { ...prefs, layout: "tiles" } })
              }
            >
              {p.tiles}
            </Button>
            <Popover
              title={p.filters}
              trigger={
                <Button
                  size="compact"
                  variant="ghost"
                  icon={<SlidersHorizontal size={16} />}
                >
                  {p.filters}
                  {activeFilters > 0 && <Badge>{activeFilters}</Badge>}
                </Button>
              }
            >
              <div className="stack p4-filter-popover">
                <Select label="Метка товара" value={filters.tag || "__all__"}
                  onChange={tag => change({ tag: tag === "__all__" ? "" : tag })}
                  options={[{ value: "__all__", label: "Все метки" }, ...(tags.data ?? []).filter(tag => !tag.hidden)
                    .map(tag => ({ value: tag.slug, label: tag.name }))]} />
                <Select
                  label={p.category}
                  value={filters.category || "all"}
                  onChange={(category) =>
                    change({ category: category === "all" ? "" : category })
                  }
                  options={[
                    { value: "all", label: p.allCategories },
                    ...[
                      ...new Set([
                        filters.category,
                        ...(pages?.[0].categories ?? []),
                      ]),
                    ]
                      .filter(Boolean)
                      .map((value) => ({ value, label: value })),
                  ]}
                />
                {finance && (
                  <Select
                    label={p.abc}
                    value={filters.abc || "all"}
                    onChange={(abc) =>
                      change({
                        abc: abc === "all" ? "" : (abc as Filters["abc"]),
                      })
                    }
                    options={[
                      { value: "all", label: p.anyAbc },
                      ...["A", "B", "C"].map((value) => ({
                        value,
                        label: value,
                      })),
                    ]}
                  />
                )}
                <Select
                  label={p.stock}
                  value={filters.stock_level}
                  onChange={(stock_level) =>
                    change({
                      stock_level: stock_level as Filters["stock_level"],
                    })
                  }
                  options={p.stockOptions}
                />
                <Select label={lossLabel} value={filters.lost_filter}
                  onChange={(value) => change({ lost_filter: value as Filters["lost_filter"] })}
                  options={[
                    { value: "all", label: ms1.all },
                    { value: "positive", label: ms1.positive },
                    { value: "missing", label: ms1.missing },
                    ...(finance ? [{ value: "attention", label: ms1.attention }] : []),
                  ]} />
                {finance && (
                  <Select
                    label={p.cost}
                    value={
                      filters.has_cost === null
                        ? "all"
                        : filters.has_cost
                          ? "yes"
                          : "no"
                    }
                    onChange={(value) =>
                      change({
                        has_cost: value === "all" ? null : value === "yes",
                      })
                    }
                    options={p.costOptions}
                  />
                )}
              </div>
            </Popover>

          </Toolbar>
          <div className="row-between">
            <small className="muted">
              {p.loaded}: {rows.length} · {p.found}:{" "}
              {pages?.[0].total ?? p.noData}
            </small>
            <span role="status">
              {selected.length > 0 && `${p.selected}: ${selected.length}`}
            </span>
          </div>
          {selected.length > 0 && (
            <BulkBar count={selected.length} clear={() => setSelected([])}>
              {me.permissions.includes("catalog.write") && <TagAssignment ids={selected} />}
              {canChangeStatus(me.permissions) && (
                <>
                  <Button
                    onClick={() =>
                      setOffTargets(
                        selected.map((id) => ({
                          id,
                          name: rows.find((r) => r.id === id)?.name ?? id,
                        })),
                      )
                    }
                  >
                    {s.disable}
                  </Button>
                  <Button
                    onClick={() =>
                      setRestoreTargets(
                        selected.map((id) => ({
                          id,
                          name: rows.find((r) => r.id === id)?.name ?? id,
                        })),
                      )
                    }
                  >
                    {s.restore}
                  </Button>
                </>
              )}
              {me.permissions.includes("tasks.write") && (
                <Button onClick={() => setTasks(true)}>{p.task}</Button>
              )}
              <Button
                disabled={download.isPending}
                onClick={() => download.mutate(selected)}
              >
                {p.export}
              </Button>
            </BulkBar>
          )}
          {!finance && <p className="section-note">{p.noFinancialColumns}</p>}
          <SourceFreshness kinds={["stock"]} />
          <AttentionFilter count={pages?.[0]?.attention_total} only={onlyAttention}
            onChange={(only) => { setSelected([]); setOnlyAttention(only); }} />
          <QueryState
            pending={listing.isPending}
            error={listing.error}
            retry={() => void listing.refetch()}
          />
            <ScreenBlock id="registry" title={p.registry}>
              {!listing.isPending &&
            !listing.isError &&
            (rows.length || customFilters?.length ? (
              prefs.layout === "table" ? (
                <ProductTable
                  data={rows}
                  selected={selected}
                  sorting={{ id: filters.sort, direction: filters.direction,
                      }}
                  onOpen={(r) => openProduct(r)}
                  actions={actions}
                  initialColumns={[
                    "select",
                    "name",
                    ...chosenColumns,
                    "actions",
                  ]}
                  columns={[
                    ...columns,
                    {
                      id: "actions",
                      size: 48,
                      // Icon-only 48 px column: the name stays for screen readers.
                      header: () => (
                        <span className="sr-only">{p24.actions}</span>
                      ),
                      cell: () => <ContextMenuButton />,
                    },
                  ]}
                />
              ) : (
                <div className="p4-tiles">
                  {rows.map((r) => (
                    <ContextMenu key={r.id} label={r.name}
                          actions={actions(r)}
                        >
                          <ProductTile
                        product={r}
                        data-selected={selected.includes(r.id)}
                        data-sku-off={isOff(r.status)}
                        onClickCapture={(e) => {
                          shift.current = e.shiftKey;
                        }}
                      >
                        <ContextMenuButton
                          label={`${p24.actions}: ${r.name}`}
                        />
                        <Checkbox
                          label={`${p.select} ${r.name}`}
                          checked={selected.includes(r.id)}
                          onChange={(v) => toggle(r.id, v)}
                        />
                        <button
                          className="p4-tile-photo"
                          onClick={() => inspect(productRef(r))}
                        >
                          <Photo product={r} large />
                        </button>
                        <strong title={productTitle(r)}>{r.name}</strong>
                        <small>{r.code}</small>
                        <ExplainValue request={explain("revenue", r)} label={p.revenue}><Value interactive={false} value={r.revenue} currency /></ExplainValue>
                        <Trend product={r} />
                        <Channels product={r} />
                        <span>
                          {p.stock}:{" "}
                          <ExplainValue request={explain("stock", r)} attention={r.attention} label={p.stock}><Value interactive={false} value={r.stock} snapshotAt={r.stock_as_of} /></ExplainValue>
                        </span>
                        <StatusBadge product={r} reason={statusReason(r)} />
                        <Button
                          data-action="open"
                          onClick={() => openProduct(r)}
                        >
                          {p.open}
                        </Button>
                      </ProductTile>
                    </ContextMenu>
                  ))}
                </div>
              )
            ) : (
              <EmptyState title={p.empty} reason={p.emptyReason} />
            ))}
            </ScreenBlock>
            {listing.hasNextPage && (
            <Button
              disabled={listing.isFetchingNextPage}
              onClick={() => void listing.fetchNextPage()}
            >
              {p.more}
            </Button>
          )}
        </>
      )}
      {offTargets && (
        <SwitchOffDialog
          targets={offTargets}
          me={me}
          close={() => {
            setOffTargets(null);
            setSelected([]);
          }}
        />
      )}
      {restoreTargets && (
        <RestoreDialog
          targets={restoreTargets}
          me={me}
          close={() => {
            setRestoreTargets(null);
            setSelected([]);
          }}
        />
      )}

      <TaskDialog
        open={tasks}
        close={() => setTasks(false)}
        ids={selected}
        setIds={setSelected}
      />
      </ScreenLayout>
    </BlockMenu>
  );
}
function ProductTile({
  product,
  children,
  ...props
}: {
  product: Product;
  children: import("react").ReactNode;
} & import("react").HTMLAttributes<HTMLElement>) {
  const files = useObjectFileDrop("product", product.id);
  return (
    <article
      {...props}
      {...files.handlers}
      data-interaction-row
      className="card p4-tile"
      draggable
      onDragStart={(e) => productDrag(e, product)}
    >
      {children}
      {files.state}
    </article>
  );
}

function TaskDialog({
  open,
  close,
  ids,
  setIds,
}: {
  open: boolean;
  close: () => void;
  ids: string[];
  setIds: (ids: string[]) => void;
}) {
  const client = useQueryClient();
  const [title, setTitle] = useState(""),
    [due, setDue] = useState(""),
    [role, setRole] = useState("marketplace_manager");
  const [progress, setProgress] = useState(0),
    [outcome, setOutcome] = useState<BulkResult>();
  useEffect(() => {
    if (open) {
      setOutcome(undefined);
      setProgress(0);
    }
  }, [open]);
  const mutation = useMutation({
    mutationFn: async () => {
      const report = await runBulk(
        ids.map((id) => ({ id })),
        async ({ id }) => {
          await result(
            api.POST("/v3/tasks", {
              body: {
                title,
                due_on: due,
                role,
                sku_id: id,
                priority: "normal",
              },
            }),
          );
        },
        setProgress,
      );
      setOutcome(report);
      setIds(report.failed.map((row) => row.id));
      await client.invalidateQueries({ queryKey: ["platform", "tasks"] });
      if (report.failed.length) toast.error(p.partial);
      else {
        toast.success(p24.result(report.ok.length, 0));
        close();
      }
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v && !mutation.isPending) close();
      }}
      title={p.task}
      description={p.taskHint}
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <FormSection>
          <p>
            {p.selected}: {ids.length}
          </p>
          {mutation.isPending && (
            <p role="status">{p24.progress(progress, ids.length)}</p>
          )}
          {outcome && (
            <div role="status">
              {p24.result(outcome.ok.length, outcome.failed.length)}
              <ul>
                {outcome.failed.map((row) => (
                  <li key={row.id}>
                    {row.id}: {row.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <Input
            label={p.taskTitle}
            required
            minLength={3}
            maxLength={200}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <PeriodPicker
            mode="date"
            label={p.due}
            required
            value={due}
            onChange={setDue}
          />
          <Select
            label={p.role}
            value={role}
            onChange={setRole}
            options={p.roles}
          />
          <Button type="submit" disabled={mutation.isPending || !ids.length}>
            {mutation.isPending ? p.loading : p.task}
          </Button>
        </FormSection>
      </form>
    </Dialog>
  );
}
