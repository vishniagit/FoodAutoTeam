import { ExplainValue } from "../../explain/ExplainValue";
import { snapshotPeriod } from "../../explain/screen";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { TableRows } from "../../ui/TableRows";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Button, Card } from "../../ui/primitives";
import { p } from "./copy";
import { productRef, providerName } from "./model";
import { OfferManager } from "./OfferManager";
export function Matching({
  me,
  open,
}: {
  me: Me;
  open: (item: SearchItem) => void;
}) {
  const query = useQuery({
    queryKey: ["platform", "products", "matching", me.id],
    queryFn: () => result(api.GET("/v3/products/matching")),
    staleTime: 60_000,
  });
  return (
    <ScreenLayout
      page="products:matching"
      className="stack p4-matching p15-catalog"
    >
      <ScreenBlock id="registry" title={layoutCopy.registry}>
        <OfferManager me={me} />
      </ScreenBlock>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {query.data && (
        <>
          {query.data.reason && <p>{query.data.reason}</p>}
          <ScreenBlock
            id="details"
            title={blockTitle(
              `${p.missing} · ${query.data.missing.length}`,
              layoutCopy.details,
            )}
          >
            <Card title={p.missing} aside={<ExplainValue label={p.missing} request={{ source: "products", metric: "missing", period: snapshotPeriod() }}>
              {query.data.missing.length}
            </ExplainValue>}>
            <div className="table-scroll" tabIndex={0}>
              <TableRows tableId="products.matching.missing" caption={`${p.missing} · ${query.data.missing.length}`}
                  headings={
                    <>
                      <tr>
                    <th>{p.code}</th>
                    <th>{p.title}</th>
                    <th>{p.missingProviders}</th>
                  </tr>
                    </>
                  }
                >
                  {query.data.missing.map((r) => (
                    <tr key={r.id}>
                      <td>{r.code}</td>
                      <td>
                        <Button
                          variant="ghost"
                          className="p4-match-name"
                          title={r.name}
                          onClick={() => open(productRef(r))}
                        >
                          <span>{r.name}</span>
                        </Button>
                      </td>
                      <td>{r.providers.map(providerName).join(", ")}</td>
                    </tr>
                  ))}
                </TableRows>
              {!query.data.missing.length && <p>{p.noIssues}</p>}
            </div>
          </Card>
          </ScreenBlock>
          <ScreenBlock
            id="details-1"
            title={blockTitle(
              `${p.unlinked} · ${query.data.unlinked.length}`,
              layoutCopy.details,
            )}
          >
            <Card title={p.unlinked} aside={<ExplainValue label={p.unlinked} request={{ source: "products", metric: "unlinked", period: snapshotPeriod() }}>
              {query.data.unlinked.length}
            </ExplainValue>}>
            <div className="table-scroll" tabIndex={0}>
              <TableRows tableId="products.matching.unlinked" caption={`${p.unlinked} · ${query.data.unlinked.length}`}
                  headings={
                    <>
                      <tr>
                    <th>{p.market}</th>
                    <th>{p.external}</th>
                    <th>{p.article}</th>
                    <th>{p.title}</th>
                  </tr>
                    </>
                  }
                >
                  {query.data.unlinked.map((r) => (
                    <tr key={r.id}>
                      <td>{providerName(r.provider)}</td>
                      <td>{r.external_id}</td>
                      <td>{r.article || p.noData}</td>
                      <td>
                        <span
                          className="p4-match-title" title={r.name || p.noData}
                        >
                          {r.name || p.noData}
                        </span>
                      </td>
                    </tr>
                  ))}
                </TableRows>
              {!query.data.unlinked.length && <p>{p.noIssues}</p>}
            </div>
          </Card>
          </ScreenBlock>
          <ScreenBlock
            id="details-2"
            title={blockTitle(
              `${p.aliases} · ${query.data.aliases.length}`,
              layoutCopy.details,
            )}
          >
            <Card title={p.aliases} aside={<ExplainValue label={p.aliases} request={{ source: "products", metric: "aliases", period: snapshotPeriod() }}>
              {query.data.aliases.length}
            </ExplainValue>}>
            <p className="muted">{p.aliasHint}</p>
            <div className="table-scroll" tabIndex={0}>
              <TableRows tableId="products.matching.aliases" caption={`${p.aliases} · ${query.data.aliases.length}`}
                  headings={
                    <>
                      <tr>
                    <th>{p.code}</th>
                    <th>{p.article}</th>
                    <th>{p.market}</th>
                    <th>{p.title}</th>
                  </tr>
                    </>
                  }
                >
                  {query.data.aliases.map((r) => (
                    <tr key={`${r.provider}:${r.external_id}`}>
                      <td>{r.code}</td>
                      <td>{r.article}</td>
                      <td>{providerName(r.provider)}</td>
                      <td>
                        <Button
                          variant="ghost"
                          className="p4-match-name"
                          title={r.name}
                          onClick={() => open(productRef(r))}
                        >
                          <span>{r.name}</span>
                        </Button>
                      </td>
                    </tr>
                  ))}
                </TableRows>
              {!query.data.aliases.length && <p>{p.noIssues}</p>}
            </div>
          </Card>
          </ScreenBlock>
        </>
      )}
    </ScreenLayout>
  );
}
