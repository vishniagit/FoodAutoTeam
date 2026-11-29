import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Card, EmptyState } from "../../ui/primitives";
import { DateValue, State, Table, text } from "../../ui/Operations";
import { catalogResult as response } from "../products/catalog-model";
import { x14 as t } from "../../i18n/x14";

export default function CatalogHistory() {
  const [offset, setOffset] = useState(0);
  const query = useQuery({
    queryKey: ["platform", "products", "import-history", offset],
    queryFn: () =>
      response(
        api.GET("/v3/products/catalog/import/history", {
          params: { query: { offset } },
        }),
      ),
  });
  return (
    <div id="catalog-import-history">
      <Card title={t.history}>
        <State query={query} />
        {query.data?.items.length === 0 && (
          <EmptyState title={t.empty} reason={t.noHistory} />
        )}
        {!!query.data?.items.length && (
          <Table
            label={t.history}
            headings={[
              t.importedAt,
              t.importedRows,
              t.states.new,
              t.states.changed,
            ]}
          >
            {query.data.items.map((row) => (
              <tr key={row.id}>
                <td>
                  <DateValue value={row.at} time />
                </td>
                <td className="numeric">{row.rows}</td>
                <td className="numeric">{text(row.result.created, t.empty)}</td>
                <td className="numeric">{text(row.result.updated, t.empty)}</td>
              </tr>
            ))}
          </Table>
        )}
        <div className="x14-actions">
          {offset > 0 && (
            <Button onClick={() => setOffset(Math.max(0, offset - 50))}>
              {t.back}
            </Button>
          )}
          {query.data?.has_more && (
            <Button onClick={() => setOffset(offset + 50)}>{t.next}</Button>
          )}
          <Button asChild className="x14-review-link">
            <a href="/products?tab=import&advanced=1">{t.catalogReview}</a>
          </Button>
        </div>
      </Card>
    </div>
  );
}
