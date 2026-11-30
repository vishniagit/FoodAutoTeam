import { Badge, Button, Checkbox, MarketplaceTag } from "../../ui/primitives";
import Actions from "./Actions";
import { f } from "./copy";
import { differences, marketName } from "./model";
import { useFactoryWizard } from "./useFactoryWizard";

export function renderValidationStep({
  selected,
  setProvider,
  step,
  setStep,
  checked,
  setChecked,
  validations,
  canWrite,
  check,
}: Pick<ReturnType<typeof useFactoryWizard>,
  "selected" | "setProvider" | "step" | "setStep" | "checked" | "setChecked" | "validations" | "canWrite" | "check"
>) {
  return (
    step === 3 && (
      <>
        <Button
          disabled={!canWrite || check.isPending}
          onClick={() => check.mutate()}
        >
          {check.isPending ? f.wait : f.validate}
        </Button>
        <div className="validation-list">
          {selected.map((p) => (
            <div key={p}>
              <div className="row-between">
                <MarketplaceTag market={p} />
                <Badge
                  tone={validations[p]?.valid ? "success" : "warning"}
                >
                  {validations[p]?.valid ? f.valid : f.invalid}
                </Badge>
              </div>
              {validations[p]?.errors.map((e, i) => (
                <p className="p10-error" key={`${e.field}:${i}`}>
                  <a
                    href="#"
                    onClick={(event) => {
                      event.preventDefault();
                      setProvider(p);
                      setStep(e.field === "photos" ? 2 : 1);
                    }}
                  >
                    {e.message}
                  </a>
                </p>
              ))}
              {validations[p]?.warnings.map((w) => (
                <p className="small muted" key={w}>
                  {w}
                </p>
              ))}
            </div>
          ))}
        </div>
        <Checkbox
          label={f.reviewed}
          checked={checked}
          onChange={setChecked}
        />
        <p className="small muted">{f.dry}</p>
      </>
    )
  );
}

export function renderPublicationStep({
  product,
  canConfirm,
  select,
  provider,
  step,
  checked,
  form,
  canWrite,
  valid,
  category,
  prepare,
  batch,
}: Pick<ReturnType<typeof useFactoryWizard>,
  "product" | "canConfirm" | "select" | "provider" | "step" | "checked" | "form" | "canWrite" | "valid" | "category" | "prepare" | "batch"
>) {
  return (
    step === 4 && (
      <>
        <h3>
          {f.diff} · {marketName(provider)}
        </h3>
        <div className="p10-diff-head">
          <strong>{f.before}</strong>
          <strong>{f.after}</strong>
        </div>
        {differences(
          product.listings.find(
            (l) =>
              l.provider === provider &&
              l.external_id === form.external_id,
          )?.form,
          form,
          category.data,
        ).map((row) => (
          <div className="p10-diff-row" key={row.label}>
            <span className="small muted">{row.label}</span>
            <div className="p10-diff">
              <p>{row.before}</p>
              <p>{row.after}</p>
            </div>
          </div>
        ))}
        <Button
          variant="primary"
          disabled={
            !canWrite ||
            !valid ||
            !checked ||
            prepare.isPending ||
            !!prepare.data
          }
          onClick={() => prepare.mutate()}
        >
          {f.prepare}
        </Button>
        <p className="small muted">{f.designer}</p>
        {prepare.data && (
          <>
            <p role="status">{f.prepared}</p>
            {prepare.data.batch_id && (
              <Button
                disabled={
                  !canConfirm ||
                  batch.isPending ||
                  batch.isSuccess ||
                  prepare.data.items.some(
                    (item) => item.preview.publication_blocked === true,
                  )
                }
                onClick={() => batch.mutate()}
              >
                {f.confirmBatch}
              </Button>
            )}
            <Actions
              canConfirm={canConfirm}
              select={select}
              created={prepare.data.items}
            />
          </>
        )}
        <p className="small muted">{f.moderation}</p>
      </>
    )
  );
}
