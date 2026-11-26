import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import { ImportLaunch } from "../imports/Wizard";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import { Button, Card, Input, Select, Toolbar } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { Dialog } from "../../ui/overlays";
import { date } from "../../lib/format";
import { f } from "./copy";
import { inputCopy as t } from "./inputCopy";
import { readFile } from "./InputShared";
import { exactAmount, list, response, text, type Data } from "./model";
import {
  Failure,
  financeKey,
  NoData,
  State,
  Table,
  useWrite,
  Value,
} from "./shared";
type Cost = components["schemas"]["Costs"]["items"][number];
export function CostEditor({ row, me }: { row: Cost; me: Me }) {
  const [open, setOpen] = useState(false);
  const canWrite = me.permissions.includes("finance.write");
  return (
    <>
      <div className="row wrap">
        {canWrite && <Button onClick={() => setOpen(true)}>{t.newCost}</Button>}
        <Button onClick={() => setOpen(true)}>{f.history}</Button>
      </div>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={`${t.costHistory} · ${row.code}`}
        description={t.costDescription}
      >
        {open && <CostForm row={row} me={me} done={() => setOpen(false)} />}
      </Dialog>
    </>
  );
}
function CostForm({ row, me, done }: { row: Cost; me: Me; done: () => void }) {
  const [amount, setAmount] = useState(row.cost || "");
  const [effective, setEffective] = useState(
    new Date().toISOString().slice(0, 10),
  );
  const [state, setState] = useState<"confirmed" | "planned">("confirmed");
  const [unit, setUnit] = useState<string>(t.defaultUnit);
  const [note, setNote] = useState("");
  const [key] = useState(() => crypto.randomUUID());
  const history = useQuery({
    queryKey: [...financeKey, "cost-history", row.id],
    queryFn: () =>
      response(
        api.GET("/v3/costs/{identity}/history", {
          params: { path: { identity: row.id } },
        }),
      ),
  });
  const save = useWrite(
    () =>
      response(
        api.POST("/v3/costs/{identity}/versions", {
          params: { path: { identity: row.id } },
          body: {
            expected_version: Number(history.data?.items[0]?.version || 0),
            effective_on: effective,
            state,
            unit,
            source_ref: note,
            request_key: key,
            lines: [
              {
                kind: "product",
                label: t.costLine,
                quantity: "1",
                unit_price: exactAmount(amount)!,
                unit,
                source_ref: note,
              },
            ],
          },
        }),
      ),
    done,
  );
  return (
    <>
      <State query={history} />
      {history.data?.items.length ? (
        <Table tableId="finance.cost-input.1"
          caption={t.costHistory}
          headings={[f.version, f.effective, f.unitCost, f.status, f.source]}
        >
          {history.data.items.map((r) => (
            <tr key={text(r.id)}>
              <td>{text(r.version)}</td>
              <td>{date(text(r.effective_on))}</td>
              <td>
                <Value value={r.unit_cost} />
              </td>
              <td>{r.state === "confirmed" ? t.confirmed : t.future}</td>
              <td>{text(r.source_ref)}</td>
            </tr>
          ))}
        </Table>
      ) : (
        <NoData reason={f.noHistory} />
      )}
      {me.permissions.includes("finance.write") && (
        <div className="p6-editor">
          <div className="field-label-with-help"><strong>{t.newCost}</strong><FieldHelp title={t.newCost} text={fieldHelp.costVersion} /></div>
          <Input
            label={f.unitCost} labelAside={<FieldHelp title={f.unitCost} text={fieldHelp.cost} />}
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
          <PeriodPicker
            mode="date"
            label={f.effective}
            value={effective}
            onChange={setEffective}
          />
          <Select
            label={f.status}
            value={state}
            onChange={(v) => setState(v as typeof state)}
            options={[
              { value: "confirmed", label: t.confirmed },
              { value: "planned", label: t.future },
            ]}
          />
          <Input
            label={t.unit}
            value={unit}
            onChange={(e) => setUnit(e.target.value)}
            maxLength={100}
          />
          <Input
            label={f.comment}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={1000}
          />
          <Failure error={save.error} />
          <Button
            variant="primary"
            disabled={
              save.isPending ||
              !history.data ||
              exactAmount(amount) === null ||
              Number(exactAmount(amount)) <= 0 ||
              !unit.trim() ||
              note.trim().length < 3 ||
              !effective
            }
            onClick={() => save.mutate(undefined)}
          >
            {f.save}
          </Button>
        </div>
      )}
    </>
  );
}
export function CostImport({ me }: { me: Me }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<{
    data: Data;
    file: { filename: string; content: string };
  } | null>(null);
  const [effective, setEffective] = useState(
    new Date().toISOString().slice(0, 10),
  );
  const [note, setNote] = useState("");
  const [key, setKey] = useState(() => crypto.randomUUID());
  const check = useWrite(
    async () => {
      const input = await readFile(file!);
      return {
        file: input,
        data: await response(
          api.POST("/v3/finance/cost-import/preview", { body: input }),
        ),
      };
    },
    (data) => {
      setPreview(data);
      setKey(crypto.randomUUID());
    },
  );
  const apply = useWrite(
    () =>
      response(
        api.POST("/v3/finance/cost-import/apply", {
          body: {
            ...preview!.file,
            preview_hash: text(preview!.data.preview_hash),
            effective_on: effective,
            note,
            request_key: key,
          },
        }),
      ),
    () => setPreview(null),
  );
  if (!me.permissions.includes("finance.write")) return null;
  const rows = list(preview?.data.items);
  return (
    <Card title={t.costFile}>
      <p className="muted">{t.costHint}</p>
      <ImportLaunch target="costs" />
      <Toolbar>
        <Input
          label={t.costFile}
          type="file"
          accept=".xlsx"
          onChange={(e) => {
            setFile(e.target.files?.[0] || null);
            setPreview(null);
          }}
        />
        <Button
          disabled={check.isPending || !file}
          onClick={() => check.mutate(undefined)}
        >
          {t.preview}
        </Button>
      </Toolbar>
      <Failure error={check.error} />
      <Dialog
        open={!!preview}
        onOpenChange={(v) => {
          if (!v) setPreview(null);
        }}
        title={f.previewCosts}
        description={t.costHint}
      >
        <Table tableId="finance.cost-input.2"
          caption={f.proposals}
          headings={[f.code, f.currentCost, f.resultingCost, f.status]}
        >
          {rows.map((r, i) => (
            <tr key={i}>
              <td>{text(r.code)}</td>
              <td>
                <Value value={r.before} />
              </td>
              <td>
                <Value value={r.amount} />
              </td>
              <td>{text(r.error, f.confirmed)}</td>
            </tr>
          ))}
        </Table>
        <div className="p6-editor">
          <PeriodPicker
            mode="date"
            label={f.effective}
            value={effective}
            onChange={setEffective}
          />
          <Input
            label={f.comment}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={1000}
          />
          <Failure error={apply.error} />
          <Button
            variant="primary"
            disabled={
              apply.isPending ||
              !rows.length ||
              rows.some((r) => !!r.error) ||
              !effective ||
              note.trim().length < 3
            }
            onClick={() => apply.mutate(undefined)}
          >
            {f.confirmApply}
          </Button>
        </div>
      </Dialog>
    </Card>
  );
}
