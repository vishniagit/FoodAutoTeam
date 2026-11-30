import { ms1 } from "../../i18n/ms1";
import { SavedViews } from "../../ui/SavedViews";
import { OverflowActions } from "../../ui/OverflowActions";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import { LayoutGrid, List, SlidersHorizontal } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Badge, Button, Checkbox, FilterChip, Input, Select } from "../../ui/primitives";
import { Popover } from "../../ui/overlays";
import { p } from "./copy";
import { defaultFilters, defaultView, type Filters, type View } from "./model";
import { c } from "./catalog-copy";
import { s } from "./status-copy";
import { statusFilter } from "./status-model";
import { p24 } from "../../i18n/p24";
import { useProductRegistry } from "./useProductRegistry";

export function renderRegistryToolbar({
  me,
  update,
  tags,
  prefs,
  finance,
  setLinkedAttention,
  setLinkedFilters,
  attentionReason,
  drillPeriod,
  filters,
  query,
  setQuery,
  setSelected,
  onlyAttention,
  customQuery,
  includeCost,
  setIncludeCost,
  currentFilters,
  keyboard,
  selecting,
  setSelecting,
  change,
  pages,
  lossLabel,
  activeFilters,
  extended,
}: Pick<ReturnType<typeof useProductRegistry>,
  "me" | "update" | "tags" | "prefs" | "finance" | "setLinkedAttention" | "setLinkedFilters" | "attentionReason" | "drillPeriod" | "filters" | "query" | "setQuery" | "setSelected" | "onlyAttention" | "customQuery" | "includeCost" | "setIncludeCost" | "currentFilters" | "keyboard" | "selecting" | "setSelecting" | "change" | "pages" | "lossLabel" | "activeFilters" | "extended"
>) {
  return (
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
  );
}
