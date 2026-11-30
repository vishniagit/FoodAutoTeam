import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Card } from "../../ui/primitives";
import { Inspector } from "../../ui/overlays";
import { date } from "../../lib/format";
import { f } from "./copy";
import { list, response, text, type Data } from "./model";
import { financeKey, History, NoData, State, Table } from "./shared";

export function Sources() {
  const sources = useQuery({
    queryKey: [...financeKey, "sources"],
    queryFn: () => response(api.GET("/v3/finance/sources")),
  });
  const files = useQuery({
    queryKey: [...financeKey, "imports"],
    queryFn: () => response(api.GET("/v3/finance/imports")),
  });
  const [selected, setSelected] = useState<Data | null>(null);
  const history = useQuery({
    queryKey: [...financeKey, "source-history", selected?.id],
    enabled: !!selected,
    queryFn: () =>
      response(
        api.GET("/v3/finance/sources/{identity}/history", {
          params: { path: { identity: text(selected?.id) } },
        }),
      ),
  });
  return (
    <>
      <State query={sources} />
      <Card title={f.sheets}>
        {sources.data &&
          (sources.data.items.length ? (
            <Table tableId="finance.expenses.3" caption={f.sheets} headings={[f.name, f.date, f.loads]}
            >
              {sources.data.items.map((s, i) => (
                <tr key={text(s.id, String(i))}>
                  <th scope="row">{text(s.name)}</th>
                  <td>
                    {s.last_success_at
                      ? date(text(s.last_success_at))
                      : f.unknown}
                  </td>
                  <td>
                    <Button onClick={() => setSelected(s)}>{f.loads}</Button>
                  </td>
                </tr>
              ))}
            </Table>
          ) : (
            <NoData reason={f.sourceUnavailable} />
          ))}
      </Card>
      <State query={files} />
      <Card title={`${f.file} · ${f.loads}`}>
        {files.data &&
          (files.data.items.length ? (
            <div className="stack">
              {files.data.items.map((file, i) => (
                <details key={text(file.id, String(i))} className="p6-history">
                  <summary>
                    {text(file.name)} ·{" "}
                    {file.created_at ? date(text(file.created_at)) : f.unknown}{" "}
                    · {file.applied ? f.applied : f.notApplied}
                  </summary>
                  <p>
                    {f.operations}: {text(file.operations)} · {f.needsReview}:{" "}
                    {text(file.invalid_rows)}
                  </p>
                  <Table tableId="finance.expenses.4" caption={f.loads} headings={[f.source, f.result]}
                  >
                    {list(file.issues).map((issue, j) => (
                      <tr key={j}>
                        <td>
                          {text(issue.sheet)} · {text(issue.line)}
                        </td>
                        <td>
                          {Array.isArray(issue.problems)
                            ? issue.problems.map((v) => text(v)).join("; ")
                            : f.unknown}
                        </td>
                      </tr>
                    ))}
                  </Table>
                </details>
              ))}
            </div>
          ) : (
            <NoData />
          ))}
      </Card>
      <Inspector
        open={!!selected}
        onOpenChange={(open) => !open && setSelected(null)}
        title={f.loads}
      >
        <State query={history} />
        {history.data && (
          <History items={[...history.data.items, ...history.data.changes]} />
        )}
      </Inspector>
    </>
  );
}
