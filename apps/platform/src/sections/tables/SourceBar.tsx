import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { Button, Switch } from "../../ui/primitives";
import { t24 } from "../../i18n/t24";
import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { tableKey, type Detail } from "./model";
import { response } from "./shared";

type Binding = {
  target?: string;
  source_title?: string;
  schedule?: "manual" | "daily";
  auto_run?: boolean;
  last_synced_at?: string | null;
  last_error?: string | null;
  last_result?: { total?: number; gone?: number } | null;
};

export function syncedLabel(value?: string | null, today = new Date()) {
  if (!value) return t24.source.never;
  const at = new Date(value);
  const time = at.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  const sameDay = at.toDateString() === today.toDateString();
  return t24.source.synced(sameDay ? `сегодня ${time}` : `${at.toLocaleDateString("ru-RU")} ${time}`);
}

/** T24: «Источник: Отзывы · обновлено сегодня 07:10 · Обновить сейчас · Ежедневно · Автозапуск ИИ». */
export default function SourceBar({ table, writable }: { table: Detail; writable: boolean }) {
  const binding = (table.binding ?? {}) as Binding;
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const availability = useAIAvailability("table_ai_cell", t24.source.autoRun, writable && binding.target === "source_sync");
  if (binding.target !== "source_sync") return null;
  const refreshAll = () => client.invalidateQueries({ queryKey: [...tableKey, table.id] });
  async function refresh() {
    setBusy(true);
    try {
      const result = await response(
        api.POST("/v3/tables/{identity}/sync", { params: { path: { identity: table.id } } }),
      );
      toast.success(
        t24.source.refreshed(result.added, result.updated) +
          (result.auto_jobs ? t24.source.autoJobs(result.auto_jobs) : ""),
      );
      await refreshAll();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }
  async function change(patch: { schedule?: "manual" | "daily"; auto_run?: boolean }) {
    setBusy(true);
    try {
      await response(
        api.PATCH("/v3/tables/{identity}/source", {
          params: { path: { identity: table.id } },
          body: { version: table.version, ...patch },
        }),
      );
      await refreshAll();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="t24-source" aria-label={t24.source.label} data-testid="source-bar">
      <p>
        <strong>
          {t24.source.label}: {binding.source_title}
        </strong>{" "}
        <span className="muted">
          · {syncedLabel(binding.last_synced_at)}
          {binding.last_result?.total != null ? ` · ${t24.source.rows(binding.last_result.total)}` : ""}
          {binding.last_result?.gone ? ` · ${t24.source.gone(binding.last_result.gone)}` : ""}
        </span>
      </p>
      {writable && (
        <div className="t24-source-controls">
          <Button size="compact" icon={<RefreshCw size={16} />} busy={busy} onClick={() => void refresh()}>
            {t24.source.refresh}
          </Button>
          <Switch
            label={t24.source.daily}
            checked={binding.schedule === "daily"}
            disabled={busy}
            onChange={(daily) => void change({ schedule: daily ? "daily" : "manual" })}
          />
          <span title={t24.source.autoRunHint}>
            <Switch
              label={t24.source.autoRun}
              checked={!!binding.auto_run}
              disabled={busy || (!binding.auto_run && !availability.available)}
              onChange={(auto_run) => void change({ auto_run })}
            />
          </span>
        </div>
      )}
      <AIAvailabilityNotice availability={availability} />
      {binding.last_error && (
        <p className="small" role="note">
          {t24.source.error}: {binding.last_error}
        </p>
      )}
    </section>
  );
}
