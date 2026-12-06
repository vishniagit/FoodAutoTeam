import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../../api/client";
import { ApiError, result } from "../../api/result";
import type { components } from "../../api/schema";
import { quickInput as t } from "../../i18n/in1-copy";
import { Button, Input, Select, Toolbar } from "../../ui/primitives";
import { ParameterConflict } from "../../ui/QuickInputActions";

export type ParameterWork = components["schemas"]["ParameterWorkspace"];
export type ParameterRow = components["schemas"]["ParameterRow"];
type Intent = components["schemas"]["ApplyParameters"]["intent"];
type Preview = components["schemas"]["ParameterPreview"];
const numericFields = ["lead_days", "moq", "pack_units"] as const;
const format = new Intl.NumberFormat("ru-RU");
const display = (value: string | number | null | undefined) =>
  typeof value === "number" ? format.format(value) : (value ?? t.none);

export function ParameterBatch({
  selected,
  supplier,
  suppliers,
  close,
  refresh,
  saved,
}: {
  selected: ParameterRow[];
  supplier?: string;
  suppliers: ParameterWork["suppliers"];
  close: () => void;
  refresh: () => void;
  saved: (count: number) => void;
}) {
  const [values, setValues] = useState({
    supplier_id: "",
    lead_days: "",
    moq: "",
    pack_units: "",
  });
  const [review, setReview] = useState<{ intent: Intent; data: Preview }>();
  const preview = useMutation({
    mutationFn: async (intent: Intent) => ({
      intent,
      data: await result(
        api.POST("/v3/supply/procurement/parameters/bulk/preview", {
          body: intent,
        }),
      ),
    }),
    onSuccess: setReview,
  });
  const apply = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/supply/procurement/parameters/bulk/apply", {
          body: { intent: review!.intent, expected: review!.data.expected },
        }),
      ),
    onSuccess: (data) => saved(data.changed),
  });
  const error = apply.error ?? preview.error;
  const busy = preview.isPending || apply.isPending;
  return (
    <form
      className="stack"
      onSubmit={(event) => {
        event.preventDefault();
        if (busy) return;
        if (review?.data.changed) {
          apply.mutate();
        } else if (!review) {
          preview.mutate(
            supplier
              ? { mode: "supplier", supplier_id: supplier }
              : {
                  mode: "selected",
                  items: selected.map(({ sku_id, version }) => ({
                    sku_id,
                    version,
                  })),
                  patch: {
                    supplier_id: values.supplier_id || undefined,
                    ...Object.fromEntries(
                      numericFields.flatMap((key) =>
                        values[key] === "" ? [] : [[key, Number(values[key])]],
                      ),
                    ),
                  },
                },
          );
        }
      }}
    >
      {review ? (
        <>
          <h3>{t.preview}</h3>
          {review.data.changed === 0 ? (
            <p>{t.noChanges}</p>
          ) : (
            <>
              <p>
                {t.changed(review.data.changed)} ·{" "}
                {t.overwritten(review.data.overwritten)}
              </p>
              <div
                className="in1-preview-scroll"
                role="region"
                tabIndex={0}
                aria-label={t.preview}
              >
                <table className="in1-preview">
                  <caption className="sr-only">{t.preview}</caption>
                  <thead>
                    <tr>
                      {[t.field, t.before, t.after].map((heading) => (
                        <th key={heading} scope="col">
                          {heading}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  {review.data.rows.map((row) => (
                    <tbody key={row.sku_id}>
                      <tr>
                        <th scope="rowgroup" colSpan={3}>
                          {row.name} <small className="muted">{row.code}</small>
                          {row.warning && (
                            <small className="in1-preview-warning">
                              {row.warning}
                            </small>
                          )}
                        </th>
                      </tr>
                      {row.changes.map((change) => (
                        <tr key={change.field}>
                          <th scope="row">{t.fields[change.field]}</th>
                          <td>{display(change.before)}</td>
                          <td>{display(change.after)}</td>
                        </tr>
                      ))}
                    </tbody>
                  ))}
                </table>
              </div>
            </>
          )}
        </>
      ) : supplier ? (
        <p>{suppliers.find(({ id }) => id === supplier)?.name}</p>
      ) : (
        <>
          <p>{t.selected(selected.length)}</p>
          <Select
            label={t.supplier}
            value={values.supplier_id}
            options={[
              { value: "", label: t.keep },
              ...suppliers.map(({ id, name }) => ({ value: id, label: name })),
            ]}
            onChange={(supplier_id) => setValues({ ...values, supplier_id })}
          />
          {numericFields.map((key) => (
            <Input
              key={key}
              label={t.fields[key]}
              type="number"
              step={1}
              min={key === "lead_days" ? 0 : 1}
              max={key === "lead_days" ? 730 : 10_000_000}
              value={values[key]}
              onChange={(event) =>
                setValues({ ...values, [key]: event.target.value })
              }
            />
          ))}
        </>
      )}
      <ParameterConflict error={error} />
      <Toolbar>
        {error instanceof ApiError && error.status === 409 ? (
          <Button type="button" onClick={refresh}>
            {t.reload}
          </Button>
        ) : (
          <Button
            type="submit"
            variant="primary"
            busy={busy}
            disabled={
              review
                ? !review.data.changed
                : !supplier &&
                  (!selected.length || !Object.values(values).some(Boolean))
            }
          >
            {review ? t.apply : t.previewAction}
          </Button>
        )}
        {review && !supplier && (
          <Button
            type="button"
            disabled={busy}
            onClick={() => {
              setReview(undefined);
              apply.reset();
              preview.reset();
            }}
          >
            {t.back}
          </Button>
        )}
        <Button type="button" disabled={busy} onClick={close}>
          {t.cancel}
        </Button>
      </Toolbar>
    </form>
  );
}
