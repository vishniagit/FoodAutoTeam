import { OverviewStrip } from "../../ui/primitives";
import { x14 } from "../../i18n/x14";
import { TagAssignment } from "../settings/ProductTags";
import { AttentionMark } from "../../ui/Attention";
import { explainCopy } from "../../explain/copy";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { layoutCopy } from "../../experience/layout-copy";
import { useBlockProjection } from "../../experience/block-context";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { BlockMenu } from "../../ui/BlockMenu";
import { DrillLink } from "../../experience/Navigation";
import { type Me, type SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Button, PageHeader } from "../../ui/primitives";
import { PurposeTabs, SectionPurpose, tabPurpose } from "../../experience/SectionPurpose";
import { productGroups, productTabs, type ProductTab } from "./groups";
import { date } from "../../lib/format";
import { p } from "./copy";
import { Matching } from "./Matching";
import { CatalogDocuments } from "./CatalogDocuments";
import Wizard from "../imports/Wizard";
import { CatalogImport } from "./CatalogImport";
import { CatalogMatrix } from "./CatalogMatrix";
import { matrix } from "./matrix-copy";
import { c } from "./catalog-copy";
import "./products.css";
import { SwitchOffDialog, RestoreDialog } from "./ProductStatus";
import { SwitchOffCandidates } from "./SwitchOffCandidates";
import { AuditRegistry } from "./CardAudit";
import { s } from "./status-copy";
import { canChangeStatus } from "./status-model";
import { BulkBar } from "../../ui/BulkBar";
import { useProductRegistry } from "./useProductRegistry";
import { renderRegistryToolbar } from "./RegistryToolbar";
import { renderRegistryResults } from "./RegistryResults";
import { TaskDialog } from "./ProductTaskDialog";

/** Widths that fit the longest real value (e.g. "1 026 449,47 ₽") without clipping. */
export const COLUMN_SIZES: Record<string, number> = {
  revenue: 148,
  change: 88,
  stock: 128,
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
  const projection = useBlockProjection();
  const view = useProductRegistry({ me, select, inspect });
  const {
    offTargets, setOffTargets, restoreTargets, setRestoreTargets, finance, filters, mode,
    setMode, tabs, selected, setSelected, onlyAttention, setOnlyAttention, tasks, setTasks, root,
    listing, pages, rows, download,
  } = view;
  const paired = mode === "audit" ? "registry" : mode === "registry" ? "audit" : null;
  const content = (
    <ScreenLayout
      page={`products:${mode}`}
      ref={root}
      tabIndex={-1}
      className={mode === "matrix" ? "stack" :
        `stack products-page p4-products ${["", "off"].includes(filters.status) ? "sku-registry-off" : ""}`}
    >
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
          // The same wizard as «Настройки → Загрузка из Excel/CSV», opened here with the products target.
          <Wizard me={me} initialTarget="products" fileNote={
            <p className="muted">
              {c.importHint} <DrillLink href="/products?tab=matrix" title={matrix.upload} />.
              {me.sections.includes("settings") && (
                <> {x14.sameWizard} <DrillLink href="/settings?tab=import&target=products" title={x14.title} />.</>
              )}
            </p>
          } />
        )
      ) : (
        <>
            <ScreenBlock id="signals" title={layoutCopy.signals}>
              <SwitchOffCandidates me={me} />
            </ScreenBlock>
            {renderRegistryToolbar(view)}
          {pages?.[0] && (
            <OverviewStrip label="Сводка по загруженным товарам" metrics={[
              { label: p.loaded, value: rows.length, note: p.found + " · " + pages[0].total },
              { label: "Категорий", value: new Set(rows.map(row => row.category).filter(Boolean)).size },
              { label: "Без фото", value: rows.filter(row => !row.photo_url).length },
              { label: "Требуют внимания", value: rows.filter(row => row.attention).length,
                attention: rows.some(row => row.attention) },
            ]} />
          )}
          {selected.length > 0 && <span role="status">{p.selected} · {selected.length}</span>}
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
          <div className="explain-attention-controls">
            <label>
              <input type="checkbox" checked={onlyAttention || filters.attention}
                onChange={(event) => {
                  setSelected([]);
                  if (filters.attention) view.change({ attention: false });
                  setOnlyAttention(event.target.checked);
                }} />
              {p.attentionOnly(pages?.[0]?.attention_total)}
            </label>
            <span className="explain-attention-legend">
              <AttentionMark level="serious">{explainCopy.serious}</AttentionMark>
              <AttentionMark level="critical">{explainCopy.critical}</AttentionMark>
            </span>
          </div>
          <QueryState
            pending={listing.isPending}
            error={listing.error}
            retry={() => void listing.refetch()}
          />
            {renderRegistryResults(view)}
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
  );
  return (
    <BlockMenu kind="table" evidence={{ filters }} download={() => download.mutateAsync(selected)}>
      {projection ? content : (
        <div className="stack dashboard-gap">
          <PageHeader
            title={p.title}
            action={<SectionPurpose purpose={tabPurpose<ProductTab>(productGroups, mode)} />}
            subtitle={
              mode !== "registry" ? "" : pages?.[0]
                ? `${p.countProducts(pages[0].total)} · ${date(pages[0].period.since).slice(0, 5)}–${date(pages[0].period.until).slice(0, 5)}`
                : listing.isPending ? p.loading : ""
            }
          />
          <PurposeTabs
            groups={productGroups}
            labels={productTabs}
            allowed={tabs}
            tab={mode}
            onChange={setMode}
            label={p.view}
            afterList={paired && <DrillLink className="purpose-related" href={`/products?tab=${paired}`} title={productTabs[paired]} />}
          >
            {content}
          </PurposeTabs>
        </div>
      )}
    </BlockMenu>
  );
}
