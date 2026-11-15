import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { QueryState } from "../../shell/Screens";
import { response } from "../tables/shared";
import { Card } from "../../ui/primitives";
import { money, number } from "./p17-model";
import { p17 as t } from "./p17-copy";
export default function Focus() {
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: ["platform", "sales", "focus"],
    queryFn: () => response(api.GET("/v3/sales/focus")),
    enabled: open,
    staleTime: 60_000,
  });
  return (
    <details
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>{t.focus}</summary>
      {open && (
        <div className="stack">
          <p className="muted small">{t.focusPeriod}</p>
          <QueryState
            pending={query.isPending}
            error={query.error}
            retry={() => void query.refetch()}
          />
          <div className="p17-focus-cards">
            {query.data?.items.map((card) => (
              <Card key={card.key} title={card.title}>
                <p className="muted small">{card.period}</p>
                <dl>
                  {card.metrics.map((m) => (
                    <div key={m.label}>
                      <dt>{m.label}</dt>
                      <dd title={m.reason ?? undefined}>
                        {m.value === null
                          ? "—"
                          : m.unit === "₽"
                            ? money(m.value)
                            : `${number(m.value)} ${m.unit}`}
                      </dd>
                    </div>
                  ))}
                </dl>
                <ul>
                  {card.products.map((p, i) => (
                    <li key={p.id ?? i}>
                      {p.id ? (
                        <a href={`/products/${p.id}`}>{p.name}</a>
                      ) : (
                        p.name
                      )}
                    </li>
                  ))}
                </ul>
                <a href={card.href}>{t.detail}</a>
              </Card>
            ))}
          </div>
        </div>
      )}
    </details>
  );
}
