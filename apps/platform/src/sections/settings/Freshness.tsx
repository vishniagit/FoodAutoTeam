import { DrillLink } from "../../experience/Navigation";
import { connections } from "./connections-copy";
import type { components } from "../../api/schema";
import { date } from "../../lib/format";
import { DateValue, Table, text } from "../../ui/Operations";
import { Badge, Card } from "../../ui/primitives";
import { t } from "./p18-copy";

const states = {
  ok: "Работает",
  rate_limit: "Ждёт лимита площадки",
  error: "Ошибка",
  off: "Выключен — нужна подписка или доступ",
  unchecked: "Не проверялся",
  unsupported: "Площадка не отдаёт эти данные через API",
  no_data: "Нет данных",
  stale: "Данные устарели",
};

export function StreamState({ state, stale }: { state: unknown; stale?: unknown }) {
  const status = text(state) as keyof typeof states;
  return <span className="p18-stream-state">
    <Badge tone={status === "stale" ? "warning" : status === "error" ? "danger" : status === "ok" && !stale ? "success" : "neutral"}>
      {states[status] ?? states.no_data}
    </Badge>
    {!!stale && status !== "stale" && <> <Badge tone="warning">Данные устарели</Badge></>}
  </span>;
}

type Integrations = components["schemas"]["Integrations"];
const kinds = ["sales", "orders", "stocks", "finance", "ads", "reviews", "prices", "funnel"] as const;
const providers = ["wb", "ozon", "ym"] as const;

export function Freshness({ data }: { data: Integrations }) {
  const streams = new Map(data.streams.map((row) => [`${row.provider}:${row.kind}`, row]));
  return <Card title="Свежесть данных">
    <Table label="Свежесть данных по площадкам" headings={["Данные", ...providers.map((provider) => t.providers[provider])]}>
      {kinds.map((kind) => <tr key={kind}>
        <th scope="row">{t.kinds[kind]}</th>
        {providers.map((provider) => {
          const row = streams.get(`${provider}:${provider === "ozon" && kind === "ads" ? "ozon_ads_daily" : kind}`) ?? streams.get(`${provider}:${kind}`);
          return <td key={provider}>
            <StreamState state={row?.state} stale={row?.stale} />
            {row ? <>
              <div>Обновлено <DateValue value={row.last_success_at} time zone="Europe/Moscow" /></div>
              {row.next_attempt_at && row.state !== "off" && <div>Следующее <DateValue value={row.next_attempt_at} time zone="Europe/Moscow" /></div>}
              {row.connection_need && row.id && (
                <DrillLink href={`/settings?tab=integrations&stream=${encodeURIComponent(row.id)}`} title={connections.stream} />
              )}
              {kind === "finance" && <div>Данные за дни до <DateValue value={row.data_through} /></div>}
              {(row.state === "rate_limit" || row.state === "ok") && !!row.reason && <div className="muted">{row.reason}</div>}
            </> : <div>Поток ещё не настроен</div>}
          </td>;
        })}
      </tr>)}
    </Table>
    {!!data.sources?.length && <Table label="Свежесть данных склада и таблиц"
      headings={["Источник", "Состояние", "Обновлено", "Следующее обновление", "Снимок"]}>
      {data.sources.map((row, i) => <tr key={i}>
        <th scope="row">{text(row.name)}</th>
        <td><StreamState state={row.state} stale={row.stale} />{!!row.reason && <div>{text(row.reason)}</div>}</td>
        <td><DateValue value={row.last_success_at} time zone="Europe/Moscow" /></td>
        <td>{row.provider === "onec" ? "По расписанию обмена в 1С" : <DateValue value={row.next_attempt_at} time zone="Europe/Moscow" />}</td>
        <td>{typeof row.as_of === "string" ? date(row.as_of) : "—"}</td>
      </tr>)}
    </Table>}
  </Card>;
}
