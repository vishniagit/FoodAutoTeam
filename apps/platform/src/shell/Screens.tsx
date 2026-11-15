import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { shell as s } from "../i18n/shell";
import { Button, EmptyState, Skeleton } from "../ui/primitives";
import { date, money } from "../lib/format";
import { ApiError, result, type SearchItem } from "./model";
import ProductScreen from "../sections/products/ProductScreen";

export function QueryState({
  pending,
  error,
  retry,
}: {
  pending: boolean;
  error: unknown;
  retry: () => void;
}) {
  if (pending)
    return (
      <div role="status" aria-label={s.loading}>
        <Skeleton rows={5} />
      </div>
    );
  if (error)
    return (
      <EmptyState
        title={s.failed}
        reason={
          !navigator.onLine
            ? s.offlineHint
            : error instanceof ApiError && error.status === 403
              ? s.accessDenied
              : error instanceof ApiError && error.status === 404
                ? s.notFound
                : s.networkError
        }
        action={<Button onClick={retry}>{s.retry}</Button>}
      />
    );
  return null;
}
function status(value: string) {
  return s.statuses[value as keyof typeof s.statuses] || value;
}
export function Home({ select }: { select: (item: SearchItem) => void }) {
  const health = useQuery({
    queryKey: ["platform", "health"],
    queryFn: () => result(api.GET("/v3/health")),
  });
  const day = useQuery({
    queryKey: ["platform", "myday"],
    queryFn: () => result(api.GET("/v3/myday")),
  });
  return (
    <div className="live-home">
      <section className="panel">
        <h2>{s.apiStatus}</h2>
        <QueryState
          pending={health.isPending}
          error={health.error}
          retry={() => void health.refetch()}
        />
        {health.data && (
          <>
            <p>
              {s.welcome} · {health.data.version}
            </p>
            <dl className="live-facts">
              {health.data.marketplaces.map((row) => (
                <div key={row.provider}>
                  <dt>
                    {s.providers[row.provider as keyof typeof s.providers] ||
                      s.noData}
                  </dt>
                  <dd>
                    {row.last_success_at
                      ? `${s.sync}: ${date(row.last_success_at)}`
                      : `${s.noData}: ${row.reason}`}
                  </dd>
                </div>
              ))}
            </dl>
          </>
        )}
      </section>
      <section className="panel">
        <h2>{s.tasks}</h2>
        <QueryState
          pending={day.isPending}
          error={day.error}
          retry={() => void day.refetch()}
        />
        {day.data &&
          (day.data.tasks.items.length ? (
            <ul className="live-list">
              {day.data.tasks.items.map((task) => (
                <li key={task.id}>
                  <button
                    onClick={() =>
                      select({ kind: "task", id: task.id, title: task.title })
                    }
                  >
                    {task.title}
                  </button>
                  <small>
                    {date(task.due_at)} · {status(task.status)}
                  </small>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">{s.noTasks}</p>
          ))}
      </section>
    </div>
  );
}

export function Registry({
  section,
  select,
  inspect,
}: {
  section: "products" | "tasks" | "tables" | "reports";
  select: (item: SearchItem) => void;
  inspect: (item: SearchItem) => void;
}) {
  const data = useQuery({
    queryKey: ["platform", section],
    queryFn: async (): Promise<SearchItem[]> => {
      if (section === "products")
        return (
          await result(
            api.GET("/v3/products", { params: { query: { limit: 50 } } }),
          )
        ).items.map((p) => ({
          kind: "product",
          id: p.id,
          title: p.name,
          subtitle: p.code,
        }));
      if (section === "tasks")
        return (await result(api.GET("/v3/tasks"))).items.map((t) => ({
          kind: "task",
          id: t.id,
          title: t.title,
          subtitle: `${date(t.due_at)} · ${status(t.status)}`,
        }));
      if (section === "tables")
        return (await result(api.GET("/v3/tables"))).items.map((t) => ({
          kind: "table",
          id: t.id,
          title: t.name,
        }));
      return (await result(api.GET("/v3/reports"))).items.map((t) => ({
        kind: "report",
        id: t.id,
        title: t.name,
      }));
    },
  });
  return (
    <section className="panel">
      <p className="muted">{s.placeholder}</p>
      <QueryState
        pending={data.isPending}
        error={data.error}
        retry={() => void data.refetch()}
      />
      {data.data &&
        (data.data.length ? (
          <ul className="live-list">
            {data.data.map((item) => (
              <li key={item.id}>
                <button onClick={() => select(item)} title={item.title}>
                  {item.title}
                  {item.subtitle && <small>{item.subtitle}</small>}
                </button>
                <Button
                  onClick={() => inspect(item)}
                  aria-label={`${s.inspect}: ${item.title}`}
                >
                  {s.inspect}
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            title={
              section === "products"
                ? s.noProducts
                : section === "tasks"
                  ? s.noTasks
                  : s.noObjects
            }
            reason={s.noData}
          />
        ))}
    </section>
  );
}

export function Details({ item }: { item: Pick<SearchItem, "kind" | "id"> }) {
  return item.kind === "product" ? <ProductScreen id={item.id} /> : <OtherDetails item={item} />;
}
function OtherDetails({ item }: { item: Pick<SearchItem, "kind" | "id"> }) {
  const query = useQuery({
    queryKey: [
      "platform",
      `${item.kind === "product" ? "products" : item.kind === "task" ? "tasks" : item.kind === "table" ? "tables" : "reports"}`,
      item.id,
    ],
    queryFn: async () => {
      if (item.kind === "product") {
        const { product: p } = await result(
          api.GET("/v3/products/{sku}", { params: { path: { sku: item.id } } }),
        );
        return {
          title: p.name,
          facts: [
            [s.code, p.code],
            [s.status, status(p.status)],
            [s.stock, p.stock.value ?? p.stock.reason ?? s.unknown],
            [
              s.price,
              p.price.value == null
                ? (p.price.reason ?? s.unknown)
                : money(Number(p.price.value)),
            ],
          ],
        };
      }
      if (item.kind === "task") {
        const t = await result(
          api.GET("/v3/tasks/{identity}", {
            params: { path: { identity: item.id } },
          }),
        );
        return {
          title: t.title,
          facts: [
            [s.status, status(t.status)],
            [s.due, date(t.due_at)],
            [s.name, t.assignee_name ?? s.noData],
          ],
        };
      }
      if (item.kind === "table") {
        const t = await result(
          api.GET("/v3/tables/{identity}", {
            params: { path: { identity: item.id } },
          }),
        );
        return {
          title: t.name,
          facts: [
            [s.code, t.id],
            [s.status, t.description || s.noData],
          ],
        };
      }
      const t = await result(
        api.GET("/v3/reports/{identity}", {
          params: { path: { identity: item.id } },
        }),
      );
      return { title: t.name, facts: [[s.code, t.id]] };
    },
  });
  return (
    <>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {query.data && (
        <div className="live-detail">
          <h2>{query.data.title}</h2>
          <dl className="live-facts">
            {query.data.facts.map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </>
  );
}

export function SectionStub({ section }: { section: string }) {
  const data = useQuery({
    queryKey: ["platform", section],
    queryFn: async () => {
      if (section === "sales") {
        const value = await result(api.GET("/v3/sales/overview"));
        return {
          source: value.source,
          period: `${date(value.period.since)} — ${date(value.period.until)}`,
        };
      }
      if (section === "supply") {
        await result(api.GET("/v3/supply/stock"));
        return { source: s.sections.supply };
      }
      if (section === "finance") {
        const now = new Date();
        now.setDate(0);
        await result(
          api.GET("/v3/pnl", {
            params: {
              query: {
                months: `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`,
              },
            },
          }),
        );
        return { source: s.sections.finance };
      }
      await result(api.GET("/v3/me"));
      return { source: s.sections[section as keyof typeof s.sections] };
    },
  });
  return (
    <section className="panel">
      <QueryState
        pending={data.isPending}
        error={data.error}
        retry={() => void data.refetch()}
      />
      {data.data && (
        <>
          <h2>{data.data.source}</h2>
          <p className="muted">{s.placeholder}</p>
          {data.data.period && <p>{data.data.period}</p>}
        </>
      )}
    </section>
  );
}
