import { DrillLink, useScreenState, useScreenParams } from "../../experience/Navigation";
import PeriodPicker from "../../ui/PeriodPicker";
import { useEffect, useMemo, useState } from "react";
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
  Button,
  Checkbox,
  EmptyState,
  FilterChip,
  Input,
  Select,
  Toolbar,
  PageHeader,
} from "../../ui/primitives";
import { Dialog, Popover, Tabs } from "../../ui/overlays";
import { ProductTable } from "./ProductTable";
import { date } from "../../lib/format";
import { p } from "./copy";
import {
  columnNames,
  defaultView,
  filtersFor,
  productRef,
  registryPrefs,
  saveView,
  toggleSelection,
  type Column,
  type Filters,
  type Product,
  type View,
} from "./model";
import { Channels, Photo, Trend, Value } from "./shared";
import { Matching } from "./Matching";
import { CatalogDocuments } from "./CatalogDocuments";
import { CatalogImport } from "./CatalogImport";
import { c } from "./catalog-copy";
import { catalogResult, download as downloadCatalog } from "./catalog-model";
import "./products.css";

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
  const prefs = registryPrefs(me.prefs.products);
  const finance = me.permissions.includes("finance.read");
  const [linkedAttention, setLinkedAttention] = useScreenState("attention",
    (params) => params.get("attention") === "true",
  );
  const [linkedFilters, setLinkedFilters] = useScreenState<Partial<Filters>>("drill-filters", (params) => { return { ...(params.has("category") ? { category: params.get("category")! } : {}), ...(["all", "wb", "ozon", "ym"].includes(params.get("provider") ?? "") ? { provider: params.get("provider") as Filters["provider"] } : {}) }; });
  const drillPeriod = useScreenParams().get("period") ?? undefined;
  const filters = {
    ...filtersFor(prefs.current, finance),
    ...linkedFilters,
    ...(linkedAttention ? { attention: true } : {}),
  };
  const [mode, setMode] = useState("registry");
  const [query, setQuery] = useScreenState("search", filters.q);
  const [selected, setSelected] = useState<string[]>([]);
  const [includeCost, setIncludeCost] = useState(false);
  const [save, setSave] = useState(false),
    [viewName, setViewName] = useState("");
  const [tasks, setTasks] = useState(false);
  function change(patch: Partial<Filters>) {
    setLinkedFilters({ ...linkedFilters, ...patch });
    if (patch.attention !== undefined) setLinkedAttention(false);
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
    queryKey: ["platform", "products", "registry", me.id, drillPeriod, filters],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/products", {
          params: { query: { ...filters, period: drillPeriod, cursor: pageParam, limit: 200 } },
          signal,
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: 60_000,
  });
  const pages = listing.data?.pages;
  const rows = useMemo(
    () => pages?.flatMap((page) => page.items) ?? [],
    [pages],
  );
  const chosenColumns = prefs.current.columns ?? defaultView.columns!;
  const activeFilters = [
    filters.status !== "active",
    !!filters.category,
    !!filters.abc,
    filters.stock_level !== "all",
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
        <Checkbox
          label={`${p.select} ${r.name}`}
          checked={selected.includes(r.id)}
          onChange={(v) => setSelected((old) => toggleSelection(old, r.id, v))}
        />
      ),
    },
    {
      id: "name",
      header: () => sortHeader("name", p.title),
      cell: ({ row: { original: r } }) => (
        <div className="p4-product-cell">
          <button
            className="product-cell"
            onClick={() => inspect(productRef(r))}
            title={`${p.inspect}: ${r.name}`}
          >
            <Photo product={r} />
            <span>
              <strong title={r.name}>{r.name}</strong>
              <small>{r.code}</small>
            </span>
          </button>
          <DrillLink href={`/products/${encodeURIComponent(r.id)}${drillPeriod ? `?tab=sales&period=${encodeURIComponent(drillPeriod)}&provider=${filters.provider}` : ""}`} title={p.open} object={productRef(r)}/>
          <Button
            size="compact"
            variant="ghost"
            onClick={() => select(productRef(r))}
            aria-label={`${p.open}: ${r.name}`}
          >
            <ArrowUpRight size={16} />
          </Button>
        </div>
      ),
    },
    ...chosenColumns
      .filter((c) => finance || !["revenue", "change", "channels"].includes(c))
      .map((id): ColumnDef<Product> => ({
        id,
        header: ["revenue", "stock"].includes(id)
          ? () => sortHeader(id as Filters["sort"], columnNames[id])
          : columnNames[id],
        cell: ({ row: { original: r } }) =>
          id === "revenue" ? (
            <Value value={r.revenue} currency />
          ) : id === "change" ? (
            <Value value={r.change_pct} percent />
          ) : id === "trend" ? (
            <Trend product={r} />
          ) : id === "channels" ? (
            <Channels product={r} />
          ) : id === "stock" ? (
            <Value value={r.stock} snapshotAt={r.stock_as_of} />
          ) : (
            <Badge tone={r.status === "active" ? "success" : "warning"}>
              {p.statuses[r.status as keyof typeof p.statuses] ?? r.status}
            </Badge>
          ),
      })),
  ];
  const download = useMutation({
    mutationFn: async () => {
      const file = await result(
        api.POST("/v3/products/export", { body: { ids: selected } }),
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
  function applyView(value: View) {
    setQuery(value.filters?.q ?? "");
    setSelected([]);
    update({ products: { ...prefs, current: value } });
  }
  return (
    <div className="stack products-page p4-products">
      <PageHeader
        title={p.title}
        subtitle={
          pages?.[0]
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
          { value: "matching", label: p.matching },
          ...(me.permissions.includes("compliance.read")
            ? [{ value: "documents", label: c.documents }]
            : []),
          { value: "import", label: c.imports },
        ]}
      />
      {mode === "matching" ? (
        <Matching me={me} open={select} />
      ) : mode === "documents" ? (
        <CatalogDocuments me={me} />
      ) : mode === "import" ? (
        <CatalogImport me={me} />
      ) : (
        <>
          <Toolbar>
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
            <Input
              label={p.search}
              maxLength={120}
              placeholder={p.searchHint}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <Select
              label={p.market}
              value={filters.provider}
              onChange={(provider) =>
                change({ provider: provider as Filters["provider"] })
              }
              options={p.markets}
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
                <Select
                  label={p.status}
                  value={filters.status || "all"}
                  onChange={(status) =>
                    change({
                      status:
                        status === "all" ? "" : (status as Filters["status"]),
                    })
                  }
                  options={[
                    { value: "all", label: p.allStatuses },
                    ...Object.entries(p.statuses).map(([value, label]) => ({
                      value,
                      label,
                    })),
                  ]}
                />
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
            <Popover
              title={p.view}
              trigger={
                <Button size="compact" variant="ghost">
                  {p.saveView}
                </Button>
              }
            >
              <div className="stack">
                <Select
                  label={p.view}
                  value={
                    prefs.views.some((v) => v.name === prefs.current.name)
                      ? prefs.current.name
                      : "__all"
                  }
                  onChange={(name) =>
                    applyView(
                      prefs.views.find((v) => v.name === name) ?? defaultView,
                    )
                  }
                  options={[
                    { value: "__all", label: p.all },
                    ...prefs.views.map((v) => ({
                      value: v.name,
                      label: v.name,
                    })),
                  ]}
                />
                <Button
                  size="compact"
                  variant="ghost"
                  onClick={() => {
                    setViewName(
                      prefs.current.name === p.all ? "" : prefs.current.name,
                    );
                    setSave(true);
                  }}
                >
                  {p.saveView}
                </Button>
                {prefs.views.some((v) => v.name === prefs.current.name) && (
                  <Button
                    onClick={() => {
                      setQuery("");
                      setSelected([]);
                      update({
                        products: {
                          ...prefs,
                          current: defaultView,
                          views: prefs.views.filter(
                            (v) => v.name !== prefs.current.name,
                          ),
                        },
                      });
                    }}
                  >
                    {p.deleteView}
                  </Button>
                )}
              </div>
            </Popover>
            <Popover
              title={p.columns}
              trigger={
                <Button size="compact" variant="ghost">
                  {p.columns}
                </Button>
              }
            >
              <div className="stack">
                {Object.entries(columnNames).map(([id, label]) => (
                  <Checkbox
                    key={id}
                    label={label}
                    checked={chosenColumns.includes(id as Column)}
                    onChange={(v) =>
                      update({
                        products: {
                          ...prefs,
                          current: {
                            ...prefs.current,
                            columns: v
                              ? [...chosenColumns, id as Column]
                              : chosenColumns.filter((c) => c !== id),
                          },
                        },
                      })
                    }
                  />
                ))}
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
            <Toolbar>
              <Button onClick={() => setSelected([])}>
                {p.clearSelection}
              </Button>
              {me.permissions.includes("tasks.write") && (
                <Button onClick={() => setTasks(true)}>{p.task}</Button>
              )}
              <Button
                disabled={download.isPending}
                onClick={() => download.mutate()}
              >
                {p.export}
              </Button>
            </Toolbar>
          )}
          {!finance && <p className="section-note">{p.noFinancialColumns}</p>}
          <QueryState
            pending={listing.isPending}
            error={listing.error}
            retry={() => void listing.refetch()}
          />
          {!listing.isPending &&
            !listing.isError &&
            (rows.length ? (
              prefs.layout === "table" ? (
                <ProductTable
                  data={rows}
                  columns={columns}
                  sorting={{ id: filters.sort, direction: filters.direction }}
                  onOpen={(r) => select(productRef(r))}
                />
              ) : (
                <div className="p4-tiles">
                  {rows.map((r) => (
                    <article className="card p4-tile" key={r.id}>
                      <Checkbox
                        label={`${p.select} ${r.name}`}
                        checked={selected.includes(r.id)}
                        onChange={(v) =>
                          setSelected((old) => toggleSelection(old, r.id, v))
                        }
                      />
                      <button
                        className="p4-tile-photo"
                        onClick={() => inspect(productRef(r))}
                      >
                        <Photo product={r} large />
                      </button>
                      <strong title={r.name}>{r.name}</strong>
                      <small>{r.code}</small>
                      <Value value={r.revenue} currency />
                      <Trend product={r} />
                      <Channels product={r} />
                      <span>
                        {p.stock}:{" "}
                        <Value value={r.stock} snapshotAt={r.stock_as_of} />
                      </span>
                      <Badge>
                        {p.statuses[r.status as keyof typeof p.statuses] ??
                          r.status}
                      </Badge>
                      <Button onClick={() => select(productRef(r))}>
                        {p.open}
                      </Button>
                    </article>
                  ))}
                </div>
              )
            ) : (
              <EmptyState title={p.empty} reason={p.emptyReason} />
            ))}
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
      <Dialog
        open={save}
        onOpenChange={setSave}
        title={p.saveView}
        description={p.saveHint}
      >
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            const name = viewName.trim();
            if (!name) return;
            if (
              prefs.views.length >= 20 &&
              !prefs.views.some((v) => v.name === name)
            ) {
              toast.error(p.viewLimit);
              return;
            }
            const value = { ...prefs.current, name };
            update({
              products: {
                ...prefs,
                current: value,
                views: saveView(prefs.views, value),
              },
            });
            setSave(false);
          }}
        >
          <Input
            label={p.viewName}
            value={viewName}
            maxLength={80}
            required
            onChange={(e) => setViewName(e.target.value)}
          />
          <Button type="submit">{p.save}</Button>
        </form>
      </Dialog>
      <TaskDialog
        open={tasks}
        close={() => setTasks(false)}
        ids={selected}
        setIds={setSelected}
      />
    </div>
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
  const mutation = useMutation({
    mutationFn: async () => {
      const failed: string[] = [];
      // Sequential writes bound load and retain only failed products for retry.
      for (const id of ids) {
        try {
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
        } catch {
          failed.push(id);
        }
      }
      setIds(failed);
      await client.invalidateQueries({ queryKey: ["platform", "tasks"] });
      if (failed.length) toast.error(p.partial);
      else {
        toast.success(p.created);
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
        <p>
          {p.selected}: {ids.length}
        </p>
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
      </form>
    </Dialog>
  );
}
