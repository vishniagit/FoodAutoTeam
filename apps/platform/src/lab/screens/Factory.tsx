import { copy2 } from "../../i18n/iteration2";
import { useState } from "react";
import {
  ArrowRight,
  Check,
  ImagePlus,
  Sparkles,
  ShieldCheck,
} from "lucide-react";
import { data, markets } from "../content";
import { useLab } from "../context";
import { c } from "../../i18n/real";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Input,
  MarketplaceTag,
  ProductThumb,
  Select,
} from "../../ui/primitives";
import { ActionPreview } from "../../ui/overlays";
import { integer } from "../insights";
export default function Factory() {
  const { productId } = useLab();
  const [id, setId] = useState(
    data.products.find((p) => p.id === productId)?.id ?? data.products[0].id,
  );
  const p = data.products.find((p) => p.id === id)!;
  const [step, setStep] = useState(0),
    [title, setTitle] = useState(p.name),
    [mass, setMass] = useState(""),
    [composition, setComposition] = useState(""),
    [text, setText] = useState(copy2.f2(p.name)),
    [checked, setChecked] = useState(false),
    [generated, setGenerated] = useState(false);
  const steps = [copy2.s049, copy2.s050, copy2.s051, copy2.s052, copy2.s053];
  const valid =
    title.trim().length >= 10 &&
    Number(mass) > 0 &&
    composition.trim().length > 3 &&
    Boolean(p.photo);
  const validation = [
    [copy2.s054, title.trim().length >= 10],
    [copy2.s055, Number(mass) > 0],
    [copy2.s056, composition.trim().length > 3],
    [copy2.s057, Boolean(p.photo)],
  ] as const;
  return (
    <div className="stack dashboard-gap">
      <section className="factory-heading">
        <div>
          <span className="eyebrow">{copy2.s058}</span>
          <h2>{c.factoryTitle}</h2>
          <p>{c.factorySub}</p>
        </div>
        <Badge tone="info">{step + 1} / 5</Badge>
      </section>
      <ol className="factory-steps">
        {steps.map((label, i) => (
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
        <Card title={steps[step]}>
          <div className="stack">
            {step === 0 && (
              <>
                <Select
                  label={copy2.s059}
                  value={id}
                  onChange={(id) => {
                    setId(id);
                    const next = data.products.find((p) => p.id === id)!;
                    setTitle(next.name);
                    setText(copy2.f3(next.name));
                    setChecked(false);
                  }}
                  options={data.products.map((p) => ({
                    value: p.id,
                    label: p.name,
                  }))}
                />
                <div className="factory-selected">
                  <ProductThumb name={p.name} photo={p.photo} large />
                  <div>
                    <span className="eyebrow">{p.code}</span>
                    <h3>{p.name}</h3>
                    <p>
                      {copy2.s060}
                      {integer(p.stock)}
                      {copy2.s061}
                    </p>
                    <div className="inline">
                      {p.marketplaces.map((m) => (
                        <MarketplaceTag market={m} key={m} />
                      ))}
                    </div>
                  </div>
                </div>
                <div className="field-note">
                  <ShieldCheck size={20} />
                  <p>{copy2.s062}</p>
                </div>
              </>
            )}
            {step === 1 && (
              <>
                <Input
                  label={copy2.s063}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
                <label className="field">
                  <span>{copy2.s064}</span>
                  <textarea
                    aria-label={copy2.s065}
                    rows={4}
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                  />
                </label>
                <div className="attribute-grid">
                  <Input
                    label={copy2.s066}
                    type="number"
                    value={mass}
                    onChange={(e) => setMass(e.target.value)}
                    aria-invalid={!mass}
                    hint={copy2.s067}
                  />
                  <Input
                    label={copy2.s068}
                    value={composition}
                    onChange={(e) => setComposition(e.target.value)}
                    aria-invalid={!composition}
                    hint={copy2.s069}
                  />
                  <Input label={c.proposedCategory} defaultValue={c.category} />
                  <Input label={copy2.s070} value={p.code} readOnly />
                </div>
                <Button
                  icon={<Sparkles size={16} />}
                  onClick={() => {
                    setGenerated(true);
                    setText(
                      copy2.f4(
                        p.name,
                        mass ? `Масса нетто: ${mass} г. ` : "",
                        composition ? `Состав: ${composition}. ` : "",
                      ),
                    );
                  }}
                >
                  {copy2.s071}
                </Button>
                {generated && <Badge tone="info">{copy2.s072}</Badge>}
              </>
            )}
            {step === 2 && (
              <>
                <div className="factory-photo-board">
                  <ProductThumb name={p.name} photo={p.photo} large />
                  <div>
                    <ImagePlus size={28} />
                    <h3>{copy2.s073}</h3>
                    <p>{copy2.s074}</p>
                    <Badge tone="success">{copy2.s075}</Badge>
                  </div>
                </div>
                <p className="small muted">{copy2.s076}</p>
              </>
            )}
            {step === 3 && (
              <>
                <h3>{c.mandatory}</h3>
                <div className="validation-list">
                  {validation.map(([label, ok]) => (
                    <div className="row-between" key={label}>
                      <span>{label}</span>
                      <Badge tone={ok ? "success" : "danger"}>
                        {ok ? copy2.s077 : copy2.s078}
                      </Badge>
                    </div>
                  ))}
                </div>
                <p className="small muted">{c.reviewCopy}</p>
                <label className="check-label">
                  <Checkbox
                    label={copy2.s079}
                    checked={checked}
                    onChange={setChecked}
                  />
                  <span>{copy2.s080}</span>
                </label>
              </>
            )}
            {step === 4 && (
              <ActionPreview
                title={copy2.f5(p.code)}
                before={
                  <>
                    <span>{p.name}</span>
                    <small>
                      {copy2.s081}{" "}
                      {p.marketplaces
                        .map((m) => markets.find((x) => x.value === m)?.label)
                        .join(", ")}
                    </small>
                  </>
                }
                after={
                  <>
                    <span>{title}</span>
                    <small>
                      {mass}
                      {copy2.s082}
                    </small>
                  </>
                }
              />
            )}
            <div className="row-between factory-navigation">
              <Button
                disabled={step === 0}
                onClick={() => setStep((i) => i - 1)}
              >
                {copy2.s083}
              </Button>
              {step < 4 && (
                <Button
                  variant="primary"
                  disabled={
                    (step === 1 && !valid) ||
                    (step === 3 && (!valid || !checked))
                  }
                  onClick={() => setStep((i) => i + 1)}
                >
                  {copy2.s084}
                  <ArrowRight size={16} />
                </Button>
              )}
            </div>
          </div>
        </Card>
        <Card className="factory-guide" title={copy2.s085}>
          <ProductThumb name={p.name} photo={p.photo} large />
          <span className="eyebrow">{p.code}</span>
          <h3>{p.name}</h3>
          <div className="stack">
            <Badge tone={p.photo ? "success" : "warning"}>
              {p.photo ? copy2.s086 : copy2.s087}
            </Badge>
            <Badge tone="info">
              {p.marketplaces.length}
              {copy2.s088}
            </Badge>
            <p>{c.changesLocal}</p>
          </div>
        </Card>
      </div>
      <section>
        <div className="section-heading">
          <h2>{c.preview}</h2>
          <span className="small muted">{copy2.s089}</span>
        </div>
        <div className="market-previews">
          {markets.slice(1).map((m) => (
            <Card key={m.value} className="market-preview">
              <div className="row-between">
                <MarketplaceTag market={m.value} />
                <span className="small muted">
                  {step === 4 ? copy2.s090 : copy2.s091}
                </span>
              </div>
              <ProductThumb name={p.name} photo={p.photo} large />
              <h3>{title}</h3>
              <p>
                {mass ? copy2.f6(mass) : ""}
                {text}
              </p>
              <Badge tone={valid ? "success" : "warning"}>
                {valid ? copy2.s092 : copy2.s093}
              </Badge>
            </Card>
          ))}
        </div>
      </section>
    </div>
  );
}
