import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { Button } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { response, State, Data, useAction } from "../tables/shared";
import { r } from "./copy";
import { reportKey } from "./model";
export default function Deliveries({
  id,
  dirty,
}: {
  id: string;
  dirty: boolean;
}) {
  const [preview, setPreview] = useState<
    components["schemas"]["DeliveryPreview"] | null
  >(null);
  const [requestKey, setRequestKey] = useState("");
  const action = useAction(reportKey);
  const history = useQuery({
    queryKey: [...reportKey, id, "deliveries"],
    queryFn: () =>
      response(
        api.GET("/v3/reports/{identity}/deliveries", {
          params: { path: { identity: id } },
        }),
      ),
  });
  return (
    <div className="stack">
      <Button
        disabled={dirty || action.busy}
        onClick={() =>
          void action.run(
            () =>
              response(
                api.GET("/v3/reports/{identity}/delivery-preview", {
                  params: { path: { identity: id } },
                }),
              ),
            (value) => {
              setRequestKey(crypto.randomUUID());
              setPreview(value);
            },
          )
        }
      >
        {r.testNow}
      </Button>
      {action.error && <p role="alert">{action.error}</p>}
      {preview && (
        <Dialog
          open
          title={r.previewDelivery}
          description={preview.targets.map((t) => t.label).join(", ")}
          onOpenChange={(v) => {
            if (!v && !action.busy) setPreview(null);
          }}
        >
          <pre className="report-delivery-preview">
            {preview.text
              .replace(/<[^>]*>/g, "")
              .replaceAll("&amp;", "&")
              .replaceAll("&lt;", "<")
              .replaceAll("&gt;", ">")
              .replaceAll("&#x27;", "'")}
          </pre>
          <Button
            disabled={action.busy}
            variant="primary"
            onClick={() =>
              void action.run(
                () =>
                  response(
                    api.POST("/v3/reports/{identity}/test-delivery", {
                      params: { path: { identity: id } },
                      body: {
                        request_key: requestKey,
                        version: preview.version,
                      },
                    }),
                  ),
                () => setPreview(null),
              )
            }
          >
            {r.confirmDelivery}
          </Button>
          {action.error && <p role="alert">{action.error}</p>}
        </Dialog>
      )}
      <details>
        <summary>{r.deliveryLog}</summary>
        <State query={history} />
        <Data tableId="reports.deliveries.1" caption={r.deliveryLog} headings={[r.time, r.targets, r.result]}>
          {history.data?.items.map((item) => (
            <tr key={item.id}>
              <td>
                {new Date(item.created_at).toLocaleString("ru-RU", {
                  timeZone: "Europe/Moscow",
                })}
              </td>
              <td>{item.target}</td>
              <td>
                {r.statuses[item.status as keyof typeof r.statuses] ?? r.empty}
              </td>
            </tr>
          ))}
        </Data>
      </details>
    </div>
  );
}
