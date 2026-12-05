import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { mobileCopy as t } from "../../i18n/mobile";
import { p12 } from "../../i18n/p12";
import { externalAccess, webPush } from "../../i18n/terms";
import { Badge, Card, Select } from "../../ui/primitives";
import {
  DateValue,
  State,
  Table,
  Value,
  record,
  rows,
  text,
} from "../../ui/Operations";

const kindLabels: Record<string, string> = {
  ...p12.kinds,
  "system.health": webPush.healthCategory,
  "webhook.disabled": externalAccess.webhookStopped,
};

export default function NotificationDigest() {
  const [days, setDays] = useState(30);
  const query = useQuery({
    queryKey: ["platform", "notifications", "digest", days],
    queryFn: ({ signal }) =>
      result(
        api.GET("/notification-settings/digest", {
          params: { query: { days } },
          signal,
        }),
      ).then(record),
  });
  const data = query.data,
    summary = record(data?.summary);
  return (
    <Card
      title={t.digest}
      aside={
        <Select
          label={t.digestPeriod}
          value={String(days)}
          onChange={(value) => setDays(Number(value))}
          options={[7, 30, 90].map((days) => ({
            value: String(days),
            label: t.digestDays(days),
          }))}
        />
      }
    >
      <State query={query} />
      {data && (
        <div className="notification-digest stack dashboard-gap">
          <p className="muted small">{t.digestReason}</p>
          <Badge>{data.quiet_now ? t.quietNow : t.normalNow}</Badge>
          <dl className="live-facts">
            {[
              [t.unresolved, summary.unresolved],
              [t.roleUnread, summary.unread],
              [t.highlighted, summary.highlighted_unread],
            ].map(([label, value]) => (
              <div key={text(label)}>
                <dt>{text(label)}</dt>
                <dd>
                  <Value value={value} />
                </dd>
              </div>
            ))}
          </dl>
          <Table
            label={t.digest}
            headings={[t.digestKind, t.roleUnread, t.unresolved]}
          >
            {rows(data.by_kind).map((group) => (
              <tr key={text(group.kind)}>
                <th scope="row">
                  {kindLabels[text(group.kind)] ?? text(group.kind)}
                </th>
                <td>
                  <Value value={group.unread} />
                </td>
                <td>
                  <Value value={group.unresolved} />
                </td>
              </tr>
            ))}
          </Table>
          <ul className="notice-list">
            {rows(data.rows).map((row) => (
              <li className="notice-item" key={text(row.id)}>
                <span aria-hidden="true">{row.highlighted ? "●" : "○"}</span>
                <div>
                  <strong>{text(row.title)}</strong>
                  <p className="muted small">
                    <DateValue value={row.created_at} time /> · {t.events}:{" "}
                    <Value value={row.event_count} />
                  </p>
                </div>
              </li>
            ))}
          </ul>
          {data.truncated === true && (
            <p className="muted small">{t.digestTruncated}</p>
          )}
        </div>
      )}
    </Card>
  );
}
