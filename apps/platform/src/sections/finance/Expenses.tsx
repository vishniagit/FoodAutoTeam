import { useAddressTab } from "../../experience/Navigation";
import { Tabs } from "../../ui/ContentTabs";
import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { memo, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { type Me } from "../../shell/model";
import { f } from "./copy";
import { financeDictionary, State } from "./shared";
import CategoryCreate from "./CategoryCreate";
import Imports from "./Imports";
import QuickExpense from "./QuickExpense";
import ExpenseReview from "./ExpenseReview";
import RecurringPayments from "./Recurring";
import ExpenseSummary from "./ExpenseSummary";
import { x7 } from "./x7-copy";
import { ScreenActive, useScreenActive } from "../../experience/address";
import NewArticles from "./NewArticles";
import { Journal } from "./ExpenseJournal";
import { Rules } from "./ExpenseRules";
import { Sources } from "./ExpenseSources";

export type Dictionary = components["schemas"]["FinanceDictionary"];

export type Rule = components["schemas"]["LabelRule"];

const ReviewPanel = memo(ExpenseReview);

const RecurringPanel = memo(RecurringPayments);

export default function Expenses({ month, me }: { month: string; me: Me }) {
  const active = useScreenActive();
  const [tab, setTab] = useAddressTab(Object.keys(x7.tabs) as (keyof typeof x7.tabs)[], "journal", "expenseTab");
  const [visited, setVisited] = useState(() => new Set([tab]));
  useEffect(() => {
    if (!visited.has(tab)) setVisited((old) => new Set([...old, tab]));
  }, [tab, visited]);
  useEffect(() => {
    if (!active || !me.permissions.includes("finance.write")) return;
    const handler = (e: KeyboardEvent) => {
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === "n" &&
        !document.querySelector('[role="dialog"]') &&
        tab !== "journal"
      ) {
        e.preventDefault();
        setTab("journal");
        setTimeout(
          () =>
            [
              ...document.querySelectorAll<HTMLInputElement>(
                "[data-quick-expense-amount]",
              ),
            ]
              .find((input) => input.checkVisibility())
              ?.focus(),
          100,
        );
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [tab, setTab, me.permissions, active]);
  const dictionary = useQuery(financeDictionary);
  return (
    <ScreenLayout page="finance:expenses">
      <ScreenBlock id="content" title={layoutCopy.content}>
        <>
      <Tabs value={tab} onChange={(value) => setTab(value as typeof tab, { new_articles: null })}
        label={f.tabs.expenses} items={Object.entries(x7.tabs).map(([value, label]) => ({ value, label }))} />
      <State query={dictionary} />
      {dictionary.data && (
        <>
          <ScreenActive.Provider value={active && tab === "journal"}>
            <div className="stack x7-panel" hidden={tab !== "journal"}>
              {(tab === "journal" || visited.has("journal")) && (
                <>
                  <NewArticles dictionary={dictionary.data} writable={me.permissions.includes("finance.write")} />
                  <ExpenseSummary
                    month={month}
                    review={() => setTab("review")}
                  />
                  {me.permissions.includes("finance.write") && (
                    <QuickExpense keyboard />
                  )}
                  <Journal
                    key={month}
                    month={month}
                    me={me}
                    dictionary={dictionary.data}
                  />
                </>
              )}
            </div>
          </ScreenActive.Provider>
          <ScreenActive.Provider value={active && tab === "review"}>
            <div className="stack x7-panel" hidden={tab !== "review"}>
              {(tab === "review" || visited.has("review")) && (
                <ReviewPanel
                  key={month}
                  month={month}
                  me={me}
                  dictionary={dictionary.data}
                />
              )}
            </div>
          </ScreenActive.Provider>
          <ScreenActive.Provider value={active && tab === "recurring"}>
            <div className="stack x7-panel" hidden={tab !== "recurring"}>
              {(tab === "recurring" || visited.has("recurring")) && (
                <RecurringPanel me={me} dictionary={dictionary.data} />
              )}
            </div>
          </ScreenActive.Provider>
          <ScreenActive.Provider value={active && tab === "rules"}>
            <div className="stack x7-panel" hidden={tab !== "rules"}>
              {(tab === "rules" || visited.has("rules")) && (
                <>
                  {me.permissions.includes("finance.write") && <CategoryCreate />}
                  <Rules me={me} dictionary={dictionary.data} />
                </>
              )}
            </div>
          </ScreenActive.Provider>
          <ScreenActive.Provider value={active && tab === "imports"}>
            <div className="stack x7-panel" hidden={tab !== "imports"}>
              {(tab === "imports" || visited.has("imports")) && (
                <>
                  <Imports me={me} dictionary={dictionary.data} />
                  <Sources />
                </>
              )}
            </div>
          </ScreenActive.Provider>
        </>
      )}
    </>
      </ScreenBlock>
    </ScreenLayout>
  );
}
