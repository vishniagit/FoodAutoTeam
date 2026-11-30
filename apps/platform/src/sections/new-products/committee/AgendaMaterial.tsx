import { ak12 as t } from "../../../i18n/ak12";
import { date, formatPct, money } from "../../../lib/format";
import { safeLink } from "../model";
import { labelForChannel, type Schema } from "./model";
import { type Item } from "./AgendaItem";

export function Market({ item }: { item: Item }) {
  const material = item.material,
    shelf = material.shelf_price;
  return (
    <div className="ak12-stack">
      <p>{material.concept}</p>
      {(material.category || material.audience) && (
        <p className="muted">
          {[material.category, material.audience].filter(Boolean).join(" · ")}
        </p>
      )}
      <p>{material.market}</p>
      <p>
        <strong>{t.shelf}</strong>
        {" · "}
        {shelf
          ? [
              shelf.typical_rub != null ? money(shelf.typical_rub) : null,
              shelf.low_rub != null && shelf.high_rub != null
                ? `${money(shelf.low_rub)} – ${money(shelf.high_rub)}`
                : null,
            ]
              .filter(Boolean)
              .join(" · ") || t.noteMissing
          : t.noteMissing}
      </p>
      {shelf?.note && <p className="muted">{shelf.note}</p>}
      <p className="muted">
        {t.researchDate} {date(material.research_at)}
      </p>
      {material.observations.length ? (
        <ul className="ak12-list">
          {material.observations.map((row, index) => {
            const source = safeLink(row.source_url);
            return (
              <li key={index}>
                <div>
                  <strong>{row.name}</strong>
                  <small className="muted">
                    {[
                      labelForChannel(row.marketplace),
                      row.weight,
                      money(row.price_rub),
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                </div>
                {source && (
                  <a href={source} target="_blank" rel="noreferrer">
                    {t.source}
                  </a>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="muted">{t.noteMissing}</p>
      )}
      <p>
        <strong>{t.marketReview}</strong> · {material.market_review.conclusion}
      </p>
      <Sources urls={material.sources} />
    </div>
  );
}

export function Sources({ urls }: { urls: string[] }) {
  if (!urls.length) return null;
  return (
    <details>
      <summary>
        {t.sources} · {urls.length}
      </summary>
      <ul>
        {urls.map((url, index) => {
          const href = safeLink(url);
          return href ? (
            <li className="ak12-meta" key={index}>
              <a href={href} target="_blank" rel="noreferrer">
                {href}
              </a>
            </li>
          ) : null;
        })}
      </ul>
    </details>
  );
}

export function Economics({ material }: { material: Item["material"] }) {
  const idea = material.idea_economics;
  return (
    <div className="ak12-stack">
      <p>
        <strong>{t.financeReview}</strong> ·{" "}
        {material.finance_review?.conclusion ??
          (material.finance_review?.confirmed ? t.confirmed : t.noReview)}
      </p>
      {material.finance_hidden && <p className="muted">{t.economicsHidden}</p>}
      {idea && (
        <p>
          {t.ideaEstimate} · {t.margin} {money(Number(idea.profit))} (
          {formatPct(Number(idea.margin_pct))})
        </p>
      )}
      {material.ir23_economics && (
        <IRCosts economics={material.ir23_economics} />
      )}
      {material.scenarios.map((scenario) => (
        <details key={`${scenario.channel}:${scenario.scenario}`}>
          <summary>
            {labelForChannel(scenario.channel)} ·{" "}
            {t.scenarioKinds[scenario.scenario]} ·{" "}
            {formatPct(Number(scenario.margin_pct))}
          </summary>
          <ul className="ak12-list">
            <li>
              <span>{t.sellerRevenue}</span>
              <strong>{money(Number(scenario.seller_revenue))}</strong>
            </li>
            {(Object.keys(t.expenses) as (keyof typeof t.expenses)[]).map(
              (key) => (
                <li key={key}>
                  <span>{t.expenses[key]}</span>
                  <strong>
                    {scenario[key] == null
                      ? t.noteMissing
                      : money(Number(scenario[key]))}
                  </strong>
                </li>
              ),
            )}
            <li>
              <span>{t.margin}</span>
              <strong>{money(Number(scenario.margin_rub))}</strong>
            </li>
            <li>
              <span>{t.breakEven}</span>
              <strong>
                {scenario.break_even_units ?? scenario.break_even_reason}
              </strong>
            </li>
            <li>
              <span>{t.evidence}</span>
              <strong>{scenario.basis}</strong>
            </li>
          </ul>
        </details>
      ))}
    </div>
  );
}

export function IRCosts({
  economics,
}: {
  economics: Schema["CommitteeIREconomics"];
}) {
  const totals = economics.totals;
  return (
    <details>
      <summary>
        {t.reportEstimate} · {t.margin}{" "}
        {totals.margin_rub == null ? t.noteMissing : money(totals.margin_rub)}
      </summary>
      <ul className="ak12-list">
        {economics.lines.map((line, index) => {
          const href = safeLink(line.source_url);
          return (
            <li key={index}>
              <div>
                <strong>{line.label}</strong>
                <small className="muted">
                  {line.basis === "our_data" ? t.ourData : t.marketData}
                  {line.source ? ` · ${line.source}` : ""}
                </small>
                {line.note && <small className="muted">{line.note}</small>}
                {href && (
                  <a href={href} target="_blank" rel="noreferrer">
                    {t.source}
                  </a>
                )}
              </div>
              <span>{money(totals.line_rub[index])}</span>
            </li>
          );
        })}
        <li>
          <span>{t.fullCost}</span>
          <strong>{money(totals.full_cost)}</strong>
        </li>
        <li>
          <span>{t.breakEvenPrice}</span>
          <strong>{money(totals.break_even_price)}</strong>
        </li>
      </ul>
    </details>
  );
}

export function Forecast({ material }: { material: Item["material"] }) {
  const forecast = material.forecast;
  return (
    <div className="ak12-stack">
      <p className="muted">
        {date(forecast.start)} – {date(forecast.end)}
      </p>
      {forecast.reason && <p>{forecast.reason}</p>}
      {forecast.manual && <p>{forecast.manual}</p>}
      {forecast.basis && <p className="muted">{forecast.basis}</p>}
      {!!forecast.analogs.length && (
        <ul className="ak12-list">
          {forecast.analogs.map((row) => (
            <li key={`${row.sku_id}:${row.channel}`}>
              <div>
                <strong>{row.name}</strong>
                <small className="muted">
                  {labelForChannel(row.channel)} · {row.selection_basis}
                </small>
              </div>
              <small>
                {row.covered_days} {t.daysCovered}
                {row.median_daily !== null &&
                  ` · ${row.median_daily} ${t.unitsDaily}`}
                {row.days_of_stock !== null &&
                  ` · ${row.days_of_stock} ${t.stockDays}`}
              </small>
            </li>
          ))}
        </ul>
      )}
      {!!Object.keys(forecast.projections).length && (
        <ul className="ak12-list">
          {Object.entries(forecast.projections).map(([key, values]) => {
            const [channel, days] = key.split(":");
            return (
              <li key={key}>
                <span>
                  {labelForChannel(channel)} · {t.forecastSpan(days)}
                </span>
                <strong>
                  {values.join(" / ")} {t.units}
                </strong>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
