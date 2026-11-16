import { TableRows } from "../../ui/TableRows";
import { decisionDiff, decisionName } from "./decision-preview";
import type { Attribute } from "../../ui/ActionFields";
import { f3 as t } from "./f3-copy";
import "./decision-preview.css";
export default function DecisionPreview({
  preview,
  subject,
  attributes,
}: {
  preview: Record<string, unknown>;
  subject: string;
  attributes?: Attribute[];
}) {
  const rows = decisionDiff(
    preview.display_before ?? preview.before,
    preview.display_after ?? preview.after,
    "",
    attributes,
  );
  const product = preview.product as { photo_url?: string | null } | undefined;
  const photo = product?.photo_url;
  const warnings = preview.validation_warnings;
  return (
    <section className="f3-decision" aria-label={t.confirm}>
      <div className="f3-product-row">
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
      </div>
      {<TableRows emptyState={<p>{t.noChanges}</p>} tableId="autopilot.decision-preview" caption={t.confirm} headings={<>
            <tr>
              <th>{t.field}</th>
              <th>{t.before}</th>
              <th>{t.after}</th>
            </tr>
          </>}>
            {rows.map((row, i) => (
              <tr key={i}>
                <th scope="row">{row.label}</th>
                <td>{row.before}</td>
                <td>{row.after}</td>
              </tr>
            ))}
          </TableRows>}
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
