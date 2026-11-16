import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Card } from "../../ui/primitives";
import { financeKey, State, Value } from "./shared";
import { list, monthLabel, text } from "./model";
import { x7 as t } from "./x7-copy";
export default function ExpenseSummary({
  month,
  review,
}: {
  month: string;
  review: () => void;
}) {
  const query = useQuery({
    queryKey: [...financeKey, "expense-summary", month],
    queryFn: () =>
      result(
        api.GET("/v3/expenses/summary", {
          params: { query: { period: month } },
        }),
      ),
  });
  return (
    <>
      <State query={query} />
      {query.data && (
        <Card title={t.total}>
          <div className="row-between x7-wrap">
            <div>
              <Value
                value={query.data.has_data ? query.data.amount : null}
                reason={t.empty}
              />
              <p className="small muted">
                {t.previous} · {monthLabel(text(query.data.previous_period))}:{" "}
                <Value
                  value={
                    query.data.has_previous_data
                      ? query.data.previous_amount
                      : null
                  }
                  reason={t.noPrevious}
                />
              </p>
            </div>
            <Button onClick={review}>
              {t.unresolved}: {String(query.data.unresolved)}
            </Button>
          </div>
          <div className="x7-summary">
            {list(query.data.items).map((item) => (
              <div key={text(item.category_code)}>
                <strong className="small">{text(item.label)}</strong>
                <div>
                  <Value value={item.amount} />
                </div>
                <small className="muted">
                  {t.previous}:{" "}
                  <Value
                    value={
                      query.data.has_previous_data ? item.previous_amount : null
                    }
                    reason={t.noPrevious}
                  />
                </small>
              </div>
            ))}
          </div>
        </Card>
      )}
    </>
  );
}
