import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus } from "lucide-react";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { compactCopy as t } from "./copy";
import { parseQuick, type Person } from "./quick-parser";
import { tasksKey } from "./queries";
export function QuickCreate({ me, people }: { me: Me; people: Person[] }) {
  const [value, setValue] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const client = useQueryClient();
  const code = value.match(/[#$]([^\s]+)/)?.[1] ?? "";
  const products = useQuery({
    queryKey: [...tasksKey, "quick-products", code],
    enabled: !!code,
    queryFn: () =>
      result(
        api.GET("/v3/products", { params: { query: { q: code, limit: 30 } } }),
      ),
  });
  const parsed = parseQuick(value, people, products.data?.items ?? []);
  return (
    <form
      className="p31-quick"
      onSubmit={(e) => {
        e.preventDefault();
        if (busy || !value.trim()) return;
        if (parsed.errors.length || parsed.title.length < 3) {
          setError(parsed.errors.join(" · ") || t.untitled);
          return;
        }
        setBusy(true);
        setError("");
        const own = people.find((p) => p.is_self);
        const role =
          parsed.assignee?.roles?.find((r) => me.roles.includes(r)) ??
          parsed.assignee?.roles?.[0] ??
          me.roles[0];
        void result(
          api.POST("/v3/tasks", {
            body: {
              title: parsed.title,
              due_on: parsed.due_on,
              role,
              priority: parsed.priority,
              labels: parsed.labels,
              assignee_id: parsed.assignee?.id ?? own?.id ?? null,
              sku_id: parsed.product?.id ?? null,
            },
          }),
        )
          .then(() => {
            setValue("");
            toast.success(t.created);
            void client.invalidateQueries({ queryKey: tasksKey });
            void client.invalidateQueries({ queryKey: ["platform", "myday"] });
          })
          .catch(() => setError(t.failed))
          .finally(() => setBusy(false));
      }}
    >
      <div className="p31-quick-line">
        <Plus size={16} aria-hidden="true" />
        <input
          data-task-quick
          aria-label={t.quick}
          placeholder={t.quick}
          value={value}
          maxLength={500}
          disabled={busy}
          onChange={(e) => {
            setValue(e.target.value);
            setError("");
          }}
          list="p31-people"
          autoComplete="off"
        />
        <kbd>N</kbd>
      </div>
      <datalist id="p31-people">
        {people.map((p) => (
          <option
            key={p.id}
            value={value.replace(/@[^\s]*$/, "@" + p.name.split(" ")[0])}
          >
            {p.name}
          </option>
        ))}
      </datalist>
      {!value && <small className="muted">{t.quickHint}</small>}
      {value && (
        <div className="p31-preview" aria-live="polite">
          {parsed.tokens.map((token) => (
            <span className="p31-chip" key={token.start} title={token.text}>
              {token.label}
            </span>
          ))}
          <small className="muted">{t.quickHint}</small>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
    </form>
  );
}
