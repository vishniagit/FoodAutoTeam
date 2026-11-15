import { lazy, Suspense, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Input,
  Select,
  Skeleton,
  Toolbar,
  EmptyState,
} from "../../ui/primitives";
import { Context } from "../../lab/context";
import { defaults } from "../../lib/preferences";
import type { Me } from "../../shell/model";
import { f } from "./copy";
import { lastMonth, previousMonths, validMonths } from "./model";
import { financeKey } from "./shared";
import Pnl from "./Pnl";
import "./finance.css";
const Closing = lazy(() => import("./Closing"));
const Expenses = lazy(() => import("./Expenses"));
const Structure = lazy(() =>
  import("./Readouts").then((m) => ({ default: m.Structure })),
);
const Unit = lazy(() =>
  import("./Readouts").then((m) => ({ default: m.Unit })),
);
const Payouts = lazy(() =>
  import("./Readouts").then((m) => ({ default: m.Payouts })),
);
const Costs = lazy(() => import("./Costs"));
export type Tab = keyof typeof f.tabs;
export default function Finance({ me }: { me: Me }) {
  const [tab, setTab] = useState<Tab>("pnl");
  const [fresh, setFresh] = useState(false);
  const [months, setMonths] = useState(() => previousMonths(lastMonth(), 2));
  const client = useQueryClient();
  if (!me.permissions.includes("finance.read"))
    return <EmptyState title={f.denied} reason={f.readonly} />;
  const month = months.at(-1)!;
  const period = tab !== "costs" && tab !== "payouts";
  const comparison = tab === "pnl" || tab === "structure";
  const valid = !period || validMonths(comparison ? months : [month]);
  return (
    <Context.Provider
      value={{
        ...defaults,
        ...me.prefs,
        role: me.roles[0],
        chartPatterns: false,
        preference: () => {},
        productId: "",
        navigate: () => {},
        openProduct: () => {},
        inspect: () => {},
        theme: document.documentElement.dataset.theme || "light",
      }}
    >
      <div className="stack dashboard-gap p6-finance" data-testid="finance">
        <div className="pnl-intro">
          <div>
            <span className="eyebrow">{f.eyebrow}</span>
            <h2>{f.headline}</h2>
            <p>{f.intro}</p>
          </div>
          <Badge tone="info">{f.title}</Badge>
        </div>
        <div className="p6-tabs" role="tablist" aria-label={f.title}>
          {Object.entries(f.tabs).map(([id, title]) => (
            <Button
              key={id}
              role="tab"
              id={`finance-tab-${id}`}
              aria-controls="finance-panel"
              aria-selected={tab === id}
              tabIndex={tab === id ? 0 : -1}
              onKeyDown={(e) => {
                if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(e.key))
                  return;
                e.preventDefault();
                const keys = Object.keys(f.tabs) as Tab[];
                const index = keys.indexOf(tab);
                const next =
                  e.key === "Home"
                    ? keys[0]
                    : e.key === "End"
                      ? keys.at(-1)!
                      : keys[
                          (index +
                            (e.key === "ArrowRight" ? 1 : -1) +
                            keys.length) %
                            keys.length
                        ];
                setTab(next);
                document.getElementById(`finance-tab-${next}`)?.focus();
              }}
              variant={tab === id ? "primary" : "ghost"}
              onClick={() => setTab(id as Tab)}
            >
              {title}
            </Button>
          ))}
        </div>
        <Toolbar>
          {period && (
            <>
              <Input
                label={f.month}
                type="month"
                min="2000-01"
                max="2100-12"
                value={month}
                onChange={(e) =>
                  setMonths(
                    previousMonths(e.target.value || month, months.length),
                  )
                }
              />
              {comparison && (
                <>
                  <Select
                    label={f.comparison}
                    value={String(months.length)}
                    options={f.months.map((label, i) => ({
                      label,
                      value: String(i + 1),
                    }))}
                    onChange={(v) =>
                      setMonths(previousMonths(month, Number(v)))
                    }
                  />
                  {months.slice(0, -1).map((value, i) => (
                    <Input
                      key={i}
                      label={f.compareMonth(i + 1)}
                      type="month"
                      min="2000-01"
                      max="2100-12"
                      value={value}
                      onChange={(e) =>
                        setMonths(
                          months.map((v, j) => (i === j ? e.target.value : v)),
                        )
                      }
                    />
                  ))}
                </>
              )}
            </>
          )}
          <span className="grow" />
          <Button
            onClick={() => {
              setFresh(true);
              void client.invalidateQueries({ queryKey: financeKey });
            }}
          >
            {f.refresh}
          </Button>
        </Toolbar>
        {!valid && (
          <p role="alert" className="p6-error">
            {f.distinct}
          </p>
        )}
        <section
          id="finance-panel"
          role="tabpanel"
          aria-labelledby={`finance-tab-${tab}`}
          className="stack dashboard-gap"
          tabIndex={0}
        >
          {valid && (
            <Suspense fallback={<Skeleton rows={6} />}>
              {tab === "pnl" ? (
                <Pnl
                  months={months}
                  fresh={fresh}
                  close={() => setTab("close")}
                />
              ) : tab === "close" ? (
                <Closing month={month} me={me} go={setTab} />
              ) : tab === "expenses" ? (
                <Expenses month={month} me={me} />
              ) : tab === "structure" ? (
                <Structure months={months} />
              ) : tab === "unit" ? (
                <Unit month={month} />
              ) : tab === "payouts" ? (
                <Payouts />
              ) : (
                <Costs me={me} />
              )}
            </Suspense>
          )}
        </section>
      </div>
    </Context.Provider>
  );
}
