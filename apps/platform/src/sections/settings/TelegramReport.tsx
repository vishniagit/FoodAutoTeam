import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import {
  Button,
  Card,
  Checkbox,
  Input,
  Select,
  Switch,
} from "../../ui/primitives";
import {
  DateValue,
  Failure,
  State,
  Status,
  Table,
  record,
  rows,
  text,
} from "../../ui/Operations";
import PeriodPicker from "../../ui/PeriodPicker";
import { t } from "./p18-copy";
import { adminKey, toggleValue } from "./p18-model";
import "./p18.css";
type Options = components["schemas"]["ReportOptions"];

export default function TelegramReport() {
  const query = useQuery({
    queryKey: [...adminKey, "telegram"],
    queryFn: () => result(api.GET("/v3/settings/telegram")),
  });
  const bot = useQuery({
    queryKey: [...adminKey, "telegram-bot"],
    queryFn: () => result(api.GET("/v3/settings/telegram/bot")),
  });
  const history = useQuery({
    queryKey: [...adminKey, "telegram-history"],
    queryFn: () => result(api.GET("/v3/settings/telegram/history")),
  });
  const client = useQueryClient();
  const [command, setCommand] = useState<{
    command: string;
    expires_at: string;
  }>();
  const link = useMutation({
    gcTime: 0,
    mutationFn: async (revoke: boolean) => {
      if (revoke) {
        await result(api.POST("/v3/settings/telegram/bot/revoke"));
        setCommand(undefined);
      } else {
        const value = await result(api.POST("/v3/settings/telegram/bot/link"));
        setCommand({
          command: text(value.command),
          expires_at: text(value.expires_at),
        });
      }
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: adminKey });
    },
  });
  return (
    <>
      <Card
        className="p18-card"
        title={t.telegram}
        aside={
          <Button
            type="button"
            onClick={() => {
              void query.refetch();
              void bot.refetch();
              void history.refetch();
            }}
          >
            {t.refresh}
          </Button>
        }
      >
        <State query={query} />
        <State query={bot} />
        {bot.data && (
          <>
            <p>
              {bot.data.linked
                ? `${t.linked} · ${text(bot.data.linked_label)}`
                : t.notLinked}
            </p>
            {!bot.data.link_ready && <p className="muted">{t.unavailable}</p>}
            <div className="p18-actions">
              <Button
                type="button"
                disabled={!bot.data.link_ready || link.isPending}
                onClick={() => link.mutate(false)}
              >
                {t.link}
              </Button>
              <Button
                type="button"
                disabled={!bot.data.linked || link.isPending}
                onClick={() => link.mutate(true)}
              >
                {t.unlink}
              </Button>
            </div>
          </>
        )}
        <Failure error={link.error} />
        {command && (
          <div role="status">
            <p>{t.linkHint}</p>
            <code className="p18-code">{command.command}</code>
            <p>
              {t.expires}: <DateValue value={command.expires_at} time />
            </p>
            <Button type="button" onClick={() => setCommand(undefined)}>
              {t.close}
            </Button>
          </div>
        )}
        {query.data && (
          <ReportForm
            key={text(query.data.version)}
            initial={query.data.settings as Options}
            version={Number(query.data.version)}
            destinations={rows(record(query.data.connection).destinations)}
            done={() => void query.refetch()}
          />
        )}
      </Card>
      <Card className="p18-card" title={t.deliveries}>
        <State query={history} />
        {history.data &&
          (rows(history.data.items).length ? (
            <Table
              label={t.deliveries}
              headings={[t.until, t.recipients, t.status, t.error]}
            >
              {rows(history.data.items).map((v) => (
                <tr key={text(v.id)}>
                  <th scope="row">
                    <DateValue value={v.until} />
                  </th>
                  <td>{text(v.target_label)}</td>
                  <td>
                    <Status value={v.status} />
                  </td>
                  <td>{text(v.error_code, "—")}</td>
                </tr>
              ))}
            </Table>
          ) : (
            <p className="muted">{t.noDeliveries}</p>
          ))}
      </Card>
    </>
  );
}
function ReportForm({
  initial,
  version,
  destinations,
  done,
}: {
  initial: Options;
  version: number;
  destinations: Record<string, unknown>[];
  done: () => void;
}) {
  const [options, setOptions] = useState(initial);
  const [preset, setPreset] = useState("");
  const [until, setUntil] = useState(() => {
    const date = new Date();
    date.setUTCDate(date.getUTCDate() - 1);
    return date.toISOString().slice(0, 10);
  });
  const [requestKey] = useState(() => crypto.randomUUID());
  const catalog = useQuery({
    queryKey: [...adminKey, "telegram-presets"],
    queryFn: () => result(api.GET("/v3/settings/telegram/presets")),
  });
  const save = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/settings/telegram", {
          body: { ...options, version, request_key: requestKey },
        }),
      ),
    onSuccess: done,
  });
  const preview = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/settings/telegram/preview", {
          body: { settings: options, version, until },
        }),
      ),
  });
  const change = <K extends keyof Options>(key: K, value: Options[K]) => {
    setOptions((old) => ({ ...old, [key]: value }));
    preview.reset();
  };
  const selectOptions = (values: Record<string, string>) =>
    Object.entries(values).map(([value, label]) => ({ value, label }));
  return (
    <form
      className="p18-form"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <State query={catalog} />
      <Select
        label={t.preset}
        value={preset}
        options={(catalog.data?.items ?? []).map((v) => ({
          value: v.id,
          label: v.title,
        }))}
        onChange={(id) => {
          const item = catalog.data?.items.find((v) => v.id === id);
          if (item) {
            setOptions((v) => ({ ...v, ...item.settings }));
            preview.reset();
            setPreset(id);
          }
        }}
      />
      <Input
        label={t.name}
        value={options.title ?? ""}
        onChange={(e) => change("title", e.target.value)}
        required
        maxLength={80}
      />
      <Switch
        label={t.sendEnabled}
        checked={options.enabled ?? false}
        onChange={(v) => change("enabled", v)}
      />
      <fieldset>
        <legend>{t.recipients}</legend>
        {destinations.map((v) => (
          <Checkbox
            key={text(v.key)}
            label={text(v.label)}
            checked={options.targets?.includes(text(v.key)) ?? false}
            onChange={(checked) =>
              change(
                "targets",
                toggleValue(options.targets ?? [], text(v.key), checked),
              )
            }
          />
        ))}
      </fieldset>
      <fieldset>
        <legend>{t.provider}</legend>
        {Object.entries(t.providers).map(([key, label]) => (
          <Checkbox
            key={key}
            label={label}
            checked={options.providers?.includes(key as "wb") ?? false}
            onChange={(checked) =>
              change(
                "providers",
                toggleValue(options.providers ?? [], key as "wb", checked),
              )
            }
          />
        ))}
      </fieldset>
      <fieldset>
        <legend>{t.sections}</legend>
        {Object.entries(t.reportSections).map(([key, label]) => (
          <Checkbox
            key={key}
            label={label}
            checked={options.sections?.includes(key as "total") ?? false}
            onChange={(checked) =>
              change(
                "sections",
                toggleValue(options.sections ?? [], key as "total", checked),
              )
            }
          />
        ))}
      </fieldset>
      <Select
        label={t.period}
        value={options.period ?? "month_to_date"}
        options={selectOptions(t.periods)}
        onChange={(v) => change("period", v as Options["period"])}
      />
      <Select
        label={t.comparisonMode}
        value={options.comparison_mode ?? "auto"}
        options={selectOptions(t.comparisons)}
        onChange={(v) =>
          change("comparison_mode", v as Options["comparison_mode"])
        }
      />
      <Select
        label={t.frequency}
        value={options.frequency ?? "weekly"}
        options={selectOptions(t.frequencies)}
        onChange={(v) => change("frequency", v as Options["frequency"])}
      />
      {options.frequency === "weekly" && (
        <Input
          label={t.weekday}
          type="number"
          min={0}
          max={6}
          value={options.weekday ?? 0}
          onChange={(e) => change("weekday", Number(e.target.value))}
          required
        />
      )}
      {options.frequency === "monthly" && (
        <Input
          label={t.monthday}
          type="number"
          min={1}
          max={31}
          value={options.monthday ?? 1}
          onChange={(e) => change("monthday", Number(e.target.value))}
          required
        />
      )}
      <Input
        label={t.runTime}
        type="time"
        value={options.run_time ?? "07:00"}
        onChange={(e) => change("run_time", e.target.value)}
        required
      />
      <Select
        label={t.timezone}
        value={options.timezone ?? "Europe/Moscow"}
        options={[
          { value: "Europe/Moscow", label: "Europe/Moscow" },
          { value: "UTC", label: "UTC" },
        ]}
        onChange={(v) => change("timezone", v)}
      />
      <Input
        label={t.topCount}
        type="number"
        min={1}
        max={10}
        value={options.top_count ?? 5}
        onChange={(e) => change("top_count", Number(e.target.value))}
        required
      />
      {(["comparison", "show_codes", "send_incomplete"] as const).map((key) => (
        <Switch
          key={key}
          label={
            key === "comparison"
              ? t.comparison
              : key === "show_codes"
                ? t.showCodes
                : t.incomplete
          }
          checked={!!options[key]}
          onChange={(v) => change(key, v)}
        />
      ))}
      <Failure error={save.error} />
      <Button type="submit" variant="primary" disabled={save.isPending}>
        {t.save}
      </Button>
      <PeriodPicker
        mode="date"
        label={t.until}
        value={until}
        onChange={setUntil}
        required
      />
      <p className="muted">{t.previewHint}</p>
      <Button
        type="button"
        disabled={preview.isPending}
        onClick={() => preview.mutate()}
      >
        {t.preview}
      </Button>
      <Failure error={preview.error} />
      {preview.data && (
        <output className="p18-text">{text(preview.data.text)}</output>
      )}
    </form>
  );
}
