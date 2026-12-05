import { ArrowRight, Check, ShieldCheck } from "lucide-react";
import { type Me } from "../../shell/model";
import { Badge, Button, Card, Checkbox, MarketplaceTag } from "../../ui/primitives";
import { Tabs } from "../../ui/ContentTabs";
import { Photo } from "../products/shared";
import { f } from "./copy";
import { initial, marketName, providers, type Form, type Product, type Provider } from "./model";
import { useFactoryWizard } from "./useFactoryWizard";
import { FactoryContentStep } from "./FactoryContentStep";
import { renderImagesStep } from "./FactoryImagesStep";
import { renderValidationStep, renderPublicationStep } from "./FactoryPublicationSteps";
import { renderMarketPreviews } from "./FactoryPreviews";

export function Wizard({
  product,
  me,
  canConfirm,
  select,
  initialStep = 0,
}: {
  product: Product;
  me: Me;
  canConfirm: boolean;
  select: (sku: string) => void;
  initialStep?: number;
}) {
  const view = useFactoryWizard({ product, me, canConfirm, select, initialStep });
  const {
    storageKey, setForms, setDirty, selected, setSelected, provider, setProvider,
    step, setStep, setCategorySearch, checked, setChecked, setValidations, setJob, valid,
    check, prepare, batch,
  } = view;
  return (
    <>
      <section className="factory-heading">
        <div>
          <span className="eyebrow">{f.eyebrow}</span>
          <h2>{product.name}</h2>
          <p>{f.subtitle}</p>
        </div>
        <Badge tone="info">
          {step + 1} / {f.steps.length}
        </Badge>
      </section>
      <ol className="factory-steps">
        {f.steps.map((label, i) => (
          <li key={label} aria-current={step === i ? "step" : undefined}>
            <button
              disabled={i > step + 1 || (i === 4 && (!valid || !checked))}
              onClick={() => setStep(i)}
            >
              <span>{i < step ? <Check size={16} /> : i + 1}</span>
              {label}
            </button>
          </li>
        ))}
      </ol>
      <div className="factory-workbench">
        <Card title={f.steps[step]}>
          <div className="stack">
            {step === 0 && (
              <>
                <div className="factory-selected">
                  <Photo product={product} large />
                  <div>
                    <span className="eyebrow">{product.code}</span>
                    <h3>{product.name}</h3>
                    <div className="inline">
                      {product.listings.map((l) => (
                        <MarketplaceTag
                          key={`${l.provider}:${l.external_id}`}
                          market={l.provider}
                        />
                      ))}
                    </div>
                  </div>
                </div>
                <div className="inline">
                  {providers.map((p) => (
                    <Checkbox
                      key={p}
                      label={marketName(p)}
                      checked={selected.includes(p)}
                      onChange={(v) => {
                        const next = providers.filter((m) =>
                          m === p ? v : selected.includes(m),
                        );
                        setSelected(next);
                        if (!next.includes(provider) && next[0])
                          setProvider(next[0]);
                        setValidations({});
                        setChecked(false);
                        prepare.reset();
                        batch.reset();
                      }}
                    />
                  ))}
                </div>
                <div className="field-note">
                  <ShieldCheck size={20} />
                  <p>{f.designer}</p>
                </div>
                <p className="small muted">{f.saved}</p>
              </>
            )}
            {step > 0 && selected.length > 0 && (
              <Tabs
                value={provider}
                onChange={(p) => {
                  setProvider(p as Provider);
                  setCategorySearch("");
                }}
                label={f.market}
                items={selected.map((p) => ({
                  value: p,
                  label: marketName(p),
                }))}
              />
            )}
            <FactoryContentStep {...view} />
            {renderImagesStep(view)}
            {renderValidationStep(view)}
            {renderPublicationStep(view)}
            {[check.error, prepare.error, batch.error]
              .filter(Boolean)
              .map((e, i) => (
                <p key={i} role="alert">
                  {e!.message}
                </p>
              ))}
            <div className="row-between factory-navigation">
              <Button
                disabled={step === 0}
                onClick={() => setStep((s) => s - 1)}
              >
                {f.back}
              </Button>
              {step < 4 && (
                <Button
                  variant="primary"
                  disabled={
                    !selected.length || (step === 3 && (!valid || !checked))
                  }
                  onClick={() => setStep((s) => s + 1)}
                >
                  {f.next}
                  <ArrowRight size={16} />
                </Button>
              )}
            </div>
          </div>
        </Card>
        <Card className="factory-guide" title={f.product}>
          <Photo product={product} large />
          <span className="eyebrow">{product.code}</span>
          <h3>{product.name}</h3>
          <div className="stack">
            <Badge tone={product.photos.length ? "success" : "warning"}>
              {product.photos.length ? f.photos : f.noPhotos}
            </Badge>
            <Badge tone="info">{selected.length} / 3</Badge>
            <p>{f.dry}</p>
            <Button
              onClick={() => {
                sessionStorage.removeItem(storageKey);
                setForms(
                  Object.fromEntries(
                    providers.map((p) => [p, initial(product, p)]),
                  ) as Record<Provider, Form>,
                );
                setDirty({} as typeof view.dirty);
                setValidations({});
                setChecked(false);
                setJob(null);
                setStep(0);
                prepare.reset();
              }}
            >
              {f.reset}
            </Button>
          </div>
        </Card>
      </div>
      {renderMarketPreviews(view)}
    </>
  );
}
