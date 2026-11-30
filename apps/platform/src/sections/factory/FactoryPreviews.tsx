import { Badge, Card, MarketplaceTag } from "../../ui/primitives";
import { Photo } from "../products/shared";
import { money } from "../../lib/format";
import { f } from "./copy";
import { attributeText, providers } from "./model";
import { useFactoryWizard } from "./useFactoryWizard";

export function renderMarketPreviews({
  product,
  forms,
  selected,
  validations,
  categoryQueries,
}: Pick<ReturnType<typeof useFactoryWizard>,
  "product" | "forms" | "selected" | "validations" | "categoryQueries"
>) {
  return (
    <section>
      <div className="section-heading">
        <h2>{f.preview}</h2>
        <span className="small muted">{f.source}</span>
      </div>
      <div className="market-previews">
        {selected.map((p) => (
          <Card className="market-preview" key={p}>
            <div className="row-between">
              <MarketplaceTag market={p} />
              <Badge tone={validations[p]?.valid ? "success" : "warning"}>
                {validations[p]?.valid ? f.valid : f.invalid}
              </Badge>
            </div>
            <Photo
              product={{
                name: forms[p].title || product.name,
                photo_url: forms[p].photos?.[0]?.url ?? null,
              }}
              large
            />
            <h3 title={forms[p].title}>{forms[p].title}</h3>
            <strong>
              {forms[p].price ? (
                money(Number(forms[p].price))
              ) : (
                <span title={f.priceMissing}>—</span>
              )}
            </strong>
            <p title={forms[p].description}>{forms[p].description || "—"}</p>
            <dl>
              {Object.entries(forms[p].attributes ?? {})
                .filter(([key]) =>
                  categoryQueries[providers.indexOf(p)].data?.attributes.some(
                    (a) => a.id === key,
                  ),
                )
                .slice(0, 4)
                .map(([key, value]) => (
                  <div key={key}>
                    <dt>
                      {
                        categoryQueries[
                          providers.indexOf(p)
                        ].data?.attributes.find((a) => a.id === key)?.name
                      }
                    </dt>
                    <dd>
                      {attributeText(
                        categoryQueries[providers.indexOf(p)].data,
                        key,
                        value,
                      ) || "—"}
                    </dd>
                  </div>
                ))}
            </dl>
          </Card>
        ))}
      </div>
    </section>
  );
}
