import { FormSection } from "../../ui/primitives";
import { ImportLaunch } from "../imports/Wizard";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { Button, Card, Checkbox, Input } from "../../ui/primitives";
import {
  DateValue,
  Failure,
  Table,
  Value,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import PeriodPicker from "../../ui/PeriodPicker";
import { t } from "../settings/p18-copy";
import { fileBase64 } from "../settings/p18-model";
import "../settings/p18.css";
import { moscowToday } from "./f1-copy";
import { p27 } from "../../i18n/p27";

export default function WarehouseImport({ me, data }: { me: Me; data: Row }) {
  const client = useQueryClient();
  const [file, setFile] = useState<File>(),
    [asOf, setAsOf] = useState(""),
    [confirmed, setConfirmed] = useState(false),
    [preview, setPreview] = useState<Row>();
  const [error, setError] = useState("");
  const mutation = useMutation({
    mutationFn: async (apply: boolean) => {
      if (!file || file.size > 5 * 1024 * 1024) throw new Error(t.fileTooLarge);
      const value = await result(
        api.POST("/v3/supply/warehouse/file", {
          body: {
            filename: file.name,
            content_base64: await fileBase64(file),
            as_of: asOf || null,
            dry_run: !apply,
            preview_hash: apply ? text(preview?.preview_hash) : null,
          },
        }),
      );
      return { value, apply };
    },
    onSuccess: async ({ value, apply }) => {
      setPreview(value);
      setConfirmed(false);
      if (apply) {
        await client.invalidateQueries({ queryKey: ["platform", "supply"] });
        await client.invalidateQueries({ queryKey: ["platform", "products"] });
        await client.invalidateQueries({ queryKey: ["platform", "onec"] });
      }
    },
    onError: () => setConfirmed(false),
  });
  const invalidate = () => {
    setPreview(undefined);
    setConfirmed(false);
    setError("");
    mutation.reset();
  };
  const unmatched = rows(data.products).filter((v) => !record(v.sku).id);
  return (
    <Card className="p18-card" title={t.warehouse}>
      {me.permissions.includes("procurement.write") && <ImportLaunch target="warehouse" />}
      {me.permissions.includes("procurement.write") && (
        <form
          className="p18-form"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate(false);
          }}
        >
          <FormSection>
            <Input
              label={t.file}
              type="file"
              accept=".xls,.xlsx,.csv,.txt,.tsv"
              disabled={mutation.isPending}
              onChange={(e) => {
                invalidate();
                const value = e.target.files?.[0];
                setFile(value);
                if (value && value.size > 5 * 1024 * 1024)
                  setError(t.fileTooLarge);
              }}
            />
            <PeriodPicker
              mode="date"
              label={t.asOf}
              max={moscowToday()}
              value={asOf}
              onChange={(v) => {
                invalidate();
                setAsOf(v);
              }}
              disabled={mutation.isPending}
            />
            <p className="muted">{t.stockHint}</p>
            {error && <p role="alert">{error}</p>}
            <Failure error={mutation.error} />
            <Button
              type="submit"
              disabled={!file || !!error || mutation.isPending}
            >
              {t.preview}
            </Button>
            {preview && (
              <section className="stack">
                <h3>{t.mapping}</h3>
                <p>
                  {t.matched}: <Value value={preview.matched} /> · {t.unmatched}
                  : {rows(preview.unmatched).length}
                </p>
                <Table
                  label={t.mapping}
                  headings={[t.code, t.name, t.before, t.after]}
                >
                  {rows(preview.changes).map((v) => (
                    <tr key={text(v.code)}>
                      <th scope="row">{text(v.code)}</th>
                      <td>{text(v.name)}</td>
                      <td>
                        <Value value={v.before} />
                      </td>
                      <td>
                        <Value value={v.after} />
                      </td>
                    </tr>
                  ))}
                </Table>
                {!!rows(preview.unmatched).length && (
                  <Table
                    label={t.unmatched}
                    headings={[t.code, t.name, t.count]}
                  >
                    {rows(preview.unmatched).map((v) => (
                      <tr key={text(v.code)}>
                        <th scope="row">{text(v.code)}</th>
                        <td>{text(v.name)}</td>
                        <td>
                          <Value value={v.quantity} />
                        </td>
                      </tr>
                    ))}
                  </Table>
                )}
                {Array.isArray(preview.warnings) &&
                  preview.warnings.length > 0 && (
                    <div>
                      <h4>{t.warnings}</h4>
                      {preview.warnings.map((v, i) => (
                        <p key={i}>{text(v)}</p>
                      ))}
                    </div>
                  )}
                {preview.dry_run ? (
                  <>
                    <Checkbox
                      label={t.confirmStock}
                      checked={confirmed}
                      onChange={setConfirmed}
                    />
                    <Button
                      type="button"
                      variant="primary"
                      disabled={!confirmed || mutation.isPending}
                      onClick={() => mutation.mutate(true)}
                    >
                      {t.apply}
                    </Button>
                  </>
                ) : (
                  <p role="status">{t.uploadDone}</p>
                )}
              </section>
            )}
          </FormSection>
        </form>
      )}
      <h3>{t.snapshots}</h3>
      <Table
        label={t.snapshots}
        headings={[t.asOf, t.file, t.count, t.lastSuccess]}
      >
        {rows(data.history).map((v) => (
          <tr key={text(v.id)}>
            <th scope="row">
              <DateValue value={v.as_of} />
            </th>
            <td>{text(v.filename)}</td>
            <td>
              <Value value={v.rows} />
            </td>
            <td>
              <DateValue value={v.loaded_at} time />
            </td>
          </tr>
        ))}
      </Table>
      {!!unmatched.length && (
        <>
          <h3>{t.unmatched}</h3>
          <p className="muted">{p27.matchHint}</p>
          <Table
            label={t.unmatched}
            headings={[t.code, t.name, t.count, t.actions]}
          >
            {unmatched.map((v) => (
              <tr key={text(v.code)}>
                <th scope="row">{text(v.code)}</th>
                <td>{text(v.name_1c)}</td>
                <td>
                  <Value value={v.total} />
                </td>
                <td>
                  {me.permissions.includes("tasks.write") && (
                    <MatchingTask code={text(v.code)} />
                  )}
                </td>
              </tr>
            ))}
          </Table>
        </>
      )}
    </Card>
  );
}

function MatchingTask({ code }: { code: string }) {
  const client = useQueryClient();
  const task = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/supply/warehouse/matching-task", { body: { code } }),
      ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["platform", "tasks"] });
    },
  });
  return (
    <>
      <Button disabled={task.isPending} onClick={() => task.mutate()}>
        {p27.match}
      </Button>
      <Failure error={task.error} />
      {task.data && (
        <p role="status">
          {p27.matchCreated} ·{" "}
          <a
            className="p27-link"
            href={`/tasks?selected=${encodeURIComponent(task.data.id)}`}
          >
            {p27.taskLink}
          </a>
        </p>
      )}
    </>
  );
}
