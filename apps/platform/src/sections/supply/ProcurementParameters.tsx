import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../api/result";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenBlock, ScreenLayout } from "../../experience/ScreenLayout";
import { p20 } from "../../i18n/p20";
import { quickInput as t } from "../../i18n/in1-copy";
import { terms } from "../../i18n/terms";
import { FieldHelp } from "../../help/FieldHelp";
import { InputAction, InputTemplate } from "../../ui/QuickInputActions";
import { SectionActions } from "../../ui/FilterBar";
import { DateValue, Missing, State, Value } from "../../ui/Operations";
import { Dialog } from "../../ui/overlays";
import {
  Button,
  Card,
  Checkbox,
  EmptyState,
  Select,
} from "../../ui/primitives";
import { TableRows } from "../../ui/TableRows";
import { ParameterBatch, type ParameterRow } from "./ParameterBatch";
import { ParameterForm } from "./ProcurementConditions";
import { supplyKey } from "./queries";

const all = "";
const unassigned = "unassigned";

export default function ProcurementParameters({
  search,
  initiallyMissing,
  launchBulk,
}: {
  search: string;
  initiallyMissing: boolean;
  launchBulk: boolean;
}) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...supplyKey, "parameters-workspace"],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/parameters/workspace", { signal }),
      ),
  });
  const [missing, setMissing] = useState(initiallyMissing);
  const [supplier, setSupplier] = useState(all);
  const [category, setCategory] = useState(all);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [edit, setEdit] = useState<ParameterRow>();
  const [batch, setBatch] = useState<{
    selected: ParameterRow[];
    supplier?: string;
  }>();
  const [auto, setAuto] = useState(launchBulk);
  const [saved, setSaved] = useState<number>();
  const data = query.data;
  const products = data?.items ?? [];
  const suppliers = data?.suppliers ?? [];
  const categories = [
    ...new Set(products.map((row) => row.category).filter(Boolean)),
  ].sort((a, b) => a.localeCompare(b, "ru"));
  const needle = search.trim().toLocaleLowerCase("ru");
  const filtered = products.filter(
    (row) =>
      (!missing || row.missing) &&
      (!supplier || (row.supplier_id ?? unassigned) === supplier) &&
      (!category || row.category === category) &&
      [row.name, row.code, row.ean, row.supplier_name, row.category].some(
        (value) => value?.toLocaleLowerCase("ru").includes(needle),
      ),
  );
  const selected = filtered.filter((row) => picked.has(row.sku_id));
  const close = () => {
    setBatch(undefined);
    setAuto(false);
  };
  const opened =
    batch ??
    (auto && filtered.length > 0
      ? { selected: filtered, supplier: undefined }
      : undefined);
  const options = suppliers.map(({ id, name }) => ({ value: id, label: name }));
  const refresh = () => {
    close();
    setEdit(undefined);
    setPicked(new Set());
    void client.invalidateQueries({ queryKey: supplyKey });
    void client.invalidateQueries({
      queryKey: ["platform", "myday", "inputs"],
    });
  };
  return (
    <ScreenLayout
      page="supply:parameters"
      className="stack dashboard-gap"
      data-p20-tab="parameters"
    >
      <State query={query} />
      {data && (
        <>
          <SectionActions>
            <div className="toolbar in1-controls">
              <Checkbox
                showLabel
                label={t.missingParameters}
                checked={missing}
                onChange={(value) => {
                  setMissing(value);
                  setPicked(new Set());
                }}
              />
              <Select
                label={t.supplier}
                value={supplier}
                onChange={(value) => {
                  setSupplier(value);
                  setPicked(new Set());
                }}
                options={[
                  { value: all, label: t.allSuppliers },
                  { value: unassigned, label: t.unassigned },
                  ...options,
                ]}
              />
              <Select
                label={t.category}
                value={category}
                onChange={(value) => {
                  setCategory(value);
                  setPicked(new Set());
                }}
                options={[
                  { value: all, label: t.allCategories },
                  ...categories.map((value) => ({ value, label: value })),
                ]}
              />
            </div>
            {data.can_bulk_write && (
              <div className="toolbar in1-controls">
                <InputTemplate target="procurement" />
                <InputAction target="procurement" />
              </div>
            )}
          </SectionActions>
          {saved !== undefined && <p role="status">{t.saved(saved)}</p>}
          <ScreenBlock
            id="details"
            title={blockTitle(t.procurement, layoutCopy.details)}
          >
            <Card title={t.procurement}>
              {data.can_bulk_write && (
                <div className="toolbar in1-controls">
                  <Checkbox
                    showLabel
                    label={t.selectAll}
                    disabled={!filtered.length}
                    checked={
                      !!filtered.length && selected.length === filtered.length
                    }
                    onChange={(checked) =>
                      setPicked(
                        new Set(
                          checked ? filtered.map((row) => row.sku_id) : [],
                        ),
                      )
                    }
                  />
                  <span>{t.selected(selected.length)}</span>
                  <Button
                    variant="primary"
                    disabled={!selected.length || query.isFetching}
                    title={!selected.length ? t.selectAll : undefined}
                    onClick={() => setBatch({ selected })}
                  >
                    {t.bulkParameters}
                  </Button>
                  {suppliers.some(
                    (option) => option.id === supplier && option.has_defaults,
                  ) && (
                    <Button
                      disabled={query.isFetching}
                      onClick={() => setBatch({ selected: [], supplier })}
                    >
                      {t.supplierDefaults}
                    </Button>
                  )}
                </div>
              )}
              <div className="p20-table">
                <TableRows
                  tableId="supply.procurement.parameters"
                  caption={t.procurement}
                  emptyState={<EmptyState title={t.none} reason={t.empty} />}
                  headings={
                    <tr>
                      {data.can_bulk_write && <th scope="col">Выбор товара</th>}
                      {[
                        t.product,
                        t.supplier,
                        t.fields.lead_days,
                        t.fields.moq,
                        t.fields.pack_units,
                        p20.copy295,
                        t.actions,
                      ].map((label) => (
                        <th key={label} scope="col">
                          {label}
                        </th>
                      ))}
                    </tr>
                  }
                >
                  {filtered.map((row) => (
                    <tr key={row.sku_id}>
                      {data.can_bulk_write && (
                        <td>
                          <Checkbox
                            label={t.selectProduct(row.name)}
                            checked={picked.has(row.sku_id)}
                            onChange={(checked) =>
                              setPicked((current) => {
                                const next = new Set(current);
                                if (checked) next.add(row.sku_id);
                                else next.delete(row.sku_id);
                                return next;
                              })
                            }
                          />
                        </td>
                      )}
                      <td>
                        <strong title={row.name}>{row.name}</strong>
                        <small>
                          {row.code}
                          {row.category ? ` · ${row.category}` : ""}
                        </small>
                      </td>
                      <td>
                        {row.supplier_name ?? <Missing reason={row.reason} />}
                      </td>
                      <td>
                        <Value value={row.lead_days} reason={row.reason} />
                      </td>
                      <td>
                        <Value value={row.moq} reason={row.reason} />
                      </td>
                      <td>
                        {row.pack_units == null ? (
                          <Missing reason={row.reason} />
                        ) : (
                          <FieldHelp
                            title={terms.orderMultiple.label}
                            text={terms.orderMultiple.help}
                            inline={<Value value={row.pack_units} />}
                          />
                        )}
                      </td>
                      <td>
                        <DateValue value={row.effective_on} />
                      </td>
                      <td>
                        {data.can_write && (
                          <Button onClick={() => setEdit(row)}>
                            {p20.copy137}
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </TableRows>
              </div>
            </Card>
          </ScreenBlock>
          <Dialog
            open={!!edit}
            title={t.procurement}
            description={p20.copy257}
            onOpenChange={(open) => {
              if (!open) setEdit(undefined);
            }}
          >
            {edit && (
              <ParameterForm
                row={{
                  ...edit.saved,
                  sku_id: edit.sku_id,
                  version: edit.version,
                }}
                can={{ suppliers }}
                done={refresh}
              />
            )}
          </Dialog>
          <Dialog
            open={data.can_bulk_write && !!opened}
            onOpenChange={(open) => {
              if (!open) close();
            }}
            title={opened?.supplier ? t.supplierDefaults : t.bulkParameters}
            description={opened?.supplier ? t.defaultsHint : t.selectedHint}
          >
            {opened && (
              <ParameterBatch
                {...opened}
                suppliers={suppliers}
                close={close}
                refresh={refresh}
                saved={(count) => {
                  setSaved(count);
                  refresh();
                }}
              />
            )}
          </Dialog>
        </>
      )}
    </ScreenLayout>
  );
}
