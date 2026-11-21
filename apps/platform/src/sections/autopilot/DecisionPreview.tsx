import type { components } from "../../api/schema";
import { rateSource, ratesCopy } from "../sales/economics-model";
import { TableRows } from "../../ui/TableRows";
import { decisionDiff, decisionName } from "./decision-preview";
import type { Attribute } from "../../ui/ActionFields";
import { f3 as t } from "./f3-copy";
import { TrialDiff } from "./TrialCandidates";
import { bidCopy } from "../ads-search/copy";
import { record } from "../../ui/Operations";
import { date, keepNumbers } from "../../lib/format";
import "./decision-preview.css";

const isoDate = /(\b\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?\b)/g;

function diffValue(value: string) {
  return keepNumbers(value).split(isoDate).map((part, index) => {
    if (index % 2 === 0 || !Number.isFinite(Date.parse(part))) return part;
    const day = part.slice(0, 10);
    const clock = part.slice(11).match(/^([\d:.]+)(.*)$/);
    return (
      <time key={index} dateTime={part}>
        <span>{date(day)}</span>
        {clock && <>
          {" "}<span>{clock[1].replace(".", ",")}</span>
          {clock[2] && <> {" "}<span>{clock[2] === "Z" ? "UTC" : clock[2]}</span></>}
        </>}
      </time>
    );
  });
}
export default function DecisionPreview({
  preview,
  subject,
  attributes,
  kind,
}: {
  preview: Record<string, unknown>;
  subject: string;
  attributes?: Attribute[];
  kind?: string;
}) {
  const advertising = kind && ["ads_cluster_bid", "ads_campaign_pause", "ads_minus"].includes(kind);
  const rows = advertising ? [] : decisionDiff(
    preview.display_before ?? preview.before,
    preview.display_after ?? preview.after,
    "",
    attributes,
  );
  const product = preview.product as { photo_url?: string | null } | undefined;
  const photo = product?.photo_url;
  const warnings = preview.validation_warnings;
  const economics = preview.economics_source as components["schemas"]["RateOrigin"] | undefined;
  return (
    <section className="f3-decision" aria-label={t.confirm}>
      {!advertising && <div className="f3-product-row">
        {photo && /^(https:\/\/|\/)/.test(photo) ? (
          <img
            className="f3-product-photo"
            src={photo}
            alt={decisionName(preview, subject)}
          />
        ) : (
          <span className="muted">{t.photoMissing}</span>
        )}
        <strong>{decisionName(preview, subject)}</strong>
      </div>}
      {advertising ? <TrialDiff item={{ kind, before: record(preview.before), after: record(preview.after) }} /> :
        <TableRows emptyState={<p>{t.noChanges}</p>} tableId="autopilot.decision-preview" caption={t.confirm}
          columnKinds={["longtext", "longtext", "longtext"]} headings={<>
            <tr>
              <th>{t.field}</th>
              <th>{t.before}</th>
              <th>{t.after}</th>
            </tr>
          </>}>
            {rows.map((row, i) => (
              <tr key={i}>
                <th scope="row">{row.label}</th>
                <td data-sort-value={row.before}>{diffValue(row.before)}</td>
                <td data-sort-value={row.after}>{diffValue(row.after)}</td>
              </tr>
            ))}
          </TableRows>}
      {typeof preview.explanation === "string" && <div className="stack">
        <h4>{bidCopy.why}</h4><p>{preview.explanation}</p>
      </div>}
      {economics && <p>{ratesCopy.source} · {rateSource(economics)}</p>}
      {preview.price_source === "max_action_price" && <p>{ratesCopy.maximum}</p>}
      {Array.isArray(warnings) &&
        warnings.map((warning, i) => (
          <p role="status" key={i}>
            {String(warning)}
          </p>
        ))}
      {typeof preview.approval_id === "string" && (
        <a
          href={`/tasks/approvals?id=${encodeURIComponent(preview.approval_id)}`}
        >
          {t.approval}
        </a>
      )}
    </section>
  );
}
