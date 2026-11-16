import Select from "./ReportSelect";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Input } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import type { Me } from "../../shell/model";
import { response, State, useAction } from "../tables/shared";
import { canEdit, reportKey, type Document } from "./model";
import { rulePeriod } from "./period-model";
import { r } from "./copy";
import { u } from "./ui-copy";
export default function AddToDashboard({
  me,
  document,
  close,
  go,
}: {
  me: Me;
  document: Document;
  close: () => void;
  go: (path: string) => void;
}) {
  const [id, setId] = useState("new"),
    [name, setName] = useState(document.name);
  const action = useAction(reportKey);
  const list = useQuery({
    queryKey: [...reportKey, "dashboards"],
    queryFn: () => response(api.GET("/v3/dashboards")),
    staleTime: 30_000,
  });
  const selected = list.data?.items.find((item) => item.id === id);
  return (
    <Dialog
      title={u.addDashboard}
      description={u.addDashboardHint}
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <div className="stack">
        <State query={list} />
        <Select
          label={u.chooseDashboard}
          value={id}
          onChange={setId}
          options={[
            { value: "new", label: u.createDashboard },
            ...(list.data?.items ?? [])
              .filter((item) => canEdit(item, me))
              .map((item) => ({ value: item.id, label: item.name })),
          ]}
        />
        {id === "new" && (
          <Input
            label={r.dashboardName}
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        )}
        <Button
          disabled={
            action.busy ||
            (id === "new"
              ? !name.trim()
              : !selected || (selected.widgets?.length ?? 0) >= 24)
          }
          onClick={() =>
            void action.run(
              () => {
                const widgets = selected?.widgets ?? [];
                const widget = {
                  report_id: document.id,
                  x: 0,
                  y: widgets.reduce(
                    (max, w) => Math.max(max, (w.y ?? 0) + (w.height ?? 4)),
                    0,
                  ),
                  width: 12,
                  height: 4,
                };
                return selected
                  ? response(
                      api.PUT("/v3/dashboards/{identity}", {
                        params: { path: { identity: selected.id } },
                        body: {
                          name: selected.name,
                          acl: selected.acl,
                          version: selected.version,
                          period: selected.period,
                          widgets: [...widgets, widget],
                        },
                      }),
                    )
                  : response(
                      api.POST("/v3/dashboards", {
                        body: {
                          name,
                          widgets: [widget],
                          period: rulePeriod("last_30_days"),
                          acl: { read: [], write: [] },
                        },
                      }),
                    );
              },
              (saved) => {
                close();
                go(
                  `/reports?tab=dashboards&dashboard=${encodeURIComponent(saved.id)}`,
                );
              },
            )
          }
        >
          {u.add}
        </Button>
        {action.error && <p role="alert">{action.error}</p>}
      </div>
    </Dialog>
  );
}
