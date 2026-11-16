import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { InlineEdit } from "../../ui/InlineEdit";
import { Button } from "../../ui/primitives";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { p3 } from "../../i18n/p3";
import { compactCopy as t } from "./copy";
import { useTaskInteractions } from "./interactions";
import { tasksKey, readFilters } from "./queries";
import { dueLabel } from "./compact-model";
import { moscowDate, type TaskDetail } from "./model";
export function TaskFields({ task }: { task: TaskDetail }) {
  const actions = useTaskInteractions(),
    filters = useQuery({
      queryKey: [...tasksKey, "filters"],
      queryFn: readFilters,
    });
  const editable =
    task.can_update && !["done", "cancelled"].includes(task.status);
  const [productQuery, setProductQuery] = useState(""),
    [productOpen, setProductOpen] = useState(false);
  const [description, setDescription] = useState<string>(),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const products = useQuery({
    queryKey: [...tasksKey, "field-products", productQuery],
    enabled: productOpen,
    queryFn: () =>
      result(
        api.GET("/v3/products", {
          params: { query: { q: productQuery, limit: 30 } },
        }),
      ),
  });
  const people = (filters.data?.people ?? []).filter((p) =>
    p.roles.includes(task.role),
  );
  const assign =
    actions.me?.permissions.includes("team.write") ||
    (!task.assignee_id && people.some((p) => p.is_self));
  return (
    <div
      className="p31-editable-fields"
      onClick={(e) => {
        const button = (e.target as HTMLElement).closest<HTMLButtonElement>(
          ".p24-inline-value",
        );
        if (e.detail > 0 && button && !button.disabled)
          button.dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
      }}
    >
      <div data-field="title" className="p31-detail-title">
        <InlineEdit
          action="title"
          label={t.title}
          value={task.title}
          disabled={!editable}
          required
          maxLength={200}
          save={(title) => actions.save(task, { title })}
          refresh={actions.refresh}
        >
          <h2>{task.title}</h2>
        </InlineEdit>
      </div>
      <dl className="p31-fields">
        <div data-field="assign">
          <dt>{p3.assignee}</dt>
          <dd>
            <InlineEdit
              label={p3.assignee}
              value={task.assignee_id || "none"}
              disabled={!assign || !editable}
              options={[
                { value: "none", label: t.unassigned },
                ...people
                  .filter(
                    (p) =>
                      actions.me?.permissions.includes("team.write") ||
                      p.is_self,
                  )
                  .map((p) => ({ value: p.id, label: p.name })),
              ]}
              save={(value) =>
                actions.save(task, {
                  assignee_id: value === "none" ? null : value,
                })
              }
              refresh={actions.refresh}
            >
              {task.assignee_name || t.unassigned}
            </InlineEdit>
          </dd>
        </div>
        <div data-field="due">
          <dt>{p3.due}</dt>
          <dd>
            <InlineEdit
              label={p3.due}
              type="date"
              required={task.source !== "manual"}
              value={moscowDate(task.due_at)}
              disabled={!editable}
              save={(due_on) => actions.save(task, { due_on: due_on || null })}
              refresh={actions.refresh}
            >
              {dueLabel(task.due_at)}
            </InlineEdit>
          </dd>
        </div>
        <div data-field="priority">
          <dt>{t.priority}</dt>
          <dd>
            <InlineEdit
              label={t.priority}
              value={task.priority}
              disabled={!editable}
              options={[
                { value: "normal", label: t.normal },
                { value: "high", label: t.high },
              ]}
              save={(priority) =>
                actions.save(task, { priority: priority as "normal" | "high" })
              }
              refresh={actions.refresh}
            >
              {task.priority === "high" ? t.high : t.normal}
            </InlineEdit>
          </dd>
        </div>
        <div data-field="labels">
          <dt>{t.labels}</dt>
          <dd>
            <InlineEdit
              label={t.labels}
              value={(task.labels ?? []).join(", ")}
              disabled={!editable}
              maxLength={1000}
              save={(value) =>
                actions.save(task, {
                  labels: value
                    .split(/[,#]/)
                    .map((v) => v.trim())
                    .filter(Boolean),
                })
              }
              refresh={actions.refresh}
            >
              {(task.labels ?? []).join(", ") || "—"}
            </InlineEdit>
          </dd>
        </div>
        <div>
          <dt>{t.product}</dt>
          <dd>
            <Button
              variant="ghost"
              disabled={!editable || task.source !== "manual"}
              onClick={() => setProductOpen(!productOpen)}
            >
              {task.product?.code || t.noProduct}
            </Button>
          </dd>
        </div>
      </dl>
      {productOpen && (
        <div className="stack">
          <input
            className="input"
            aria-label={t.product}
            value={productQuery}
            onChange={(e) => setProductQuery(e.target.value)}
          />
          <div className="p31-product-options">
            {products.data?.items.map((p) => (
              <Button
                key={p.id}
                variant="ghost"
                disabled={busy}
                onClick={() => {
                  setBusy(true);
                  void actions
                    .save(task, { sku_id: p.id })
                    .then(() => setProductOpen(false))
                    .catch(() => {})
                    .finally(() => setBusy(false));
                }}
              >
                {p.code} · {p.name}
              </Button>
            ))}
            <Button
              disabled={busy}
              onClick={() => {
                setBusy(true);
                void actions
                  .save(task, { sku_id: null })
                  .then(() => setProductOpen(false))
                  .catch(() => {})
                  .finally(() => setBusy(false));
              }}
            >
              {t.noProduct}
            </Button>
          </div>
        </div>
      )}
      <section>
        <h3>{t.description}</h3>
        {description === undefined ? (
          <button
            className="p31-description"
            disabled={!editable}
            onClick={() => setDescription(task.description || "")}
          >
            {task.description || task.description_reason}
          </button>
        ) : (
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              setBusy(true);
              setError("");
              void actions
                .save(task, { description })
                .then(() => setDescription(undefined))
                .catch(() => setError(t.failed))
                .finally(() => setBusy(false));
            }}
          >
            <textarea
              aria-label={t.description}
              className="input"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={10000}
            />
            <Button type="submit" disabled={busy}>
              {t.save}
            </Button>
          </form>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
    </div>
  );
}
