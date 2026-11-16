import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import Attachments from "../../ui/Attachments";
import { Button } from "../../ui/primitives";
import { financeKey, State } from "./shared";
import { record, text, type Expense } from "./model";
import { x7 as t } from "./x7-copy";
export default function ExpenseDestinations({ row }: { row: Expense }) {
  const query = useQuery({
    queryKey: [...financeKey, "expense-destinations", row.id, row.version],
    queryFn: () =>
      result(
        api.GET("/v3/expenses/{identity}/destinations", {
          params: { path: { identity: row.id } },
        }),
      ),
  });
  return (
    <div className="stack">
      <State query={query} />
      {query.data && (
        <>
          {query.data.pnl ? (
            <Button asChild>
              <a href={text(record(query.data.pnl).href)}>
                {t.pnl}: {text(record(query.data.pnl).label)}
              </a>
            </Button>
          ) : (
            <p className="small muted">{text(query.data.reason, t.noPnl)}</p>
          )}
          <Button asChild>
            <a href={text(record(query.data.cashflow).href)}>
              {t.cashflow}: {text(record(query.data.cashflow).label)}
            </a>
          </Button>
        </>
      )}
      <Attachments objectType="cash_operation" objectId={row.id} />
    </div>
  );
}
