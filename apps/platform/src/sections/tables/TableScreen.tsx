import { BlockMenu } from "../../ui/BlockMenu";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Button, Toolbar } from "../../ui/primitives";
import { t } from "./copy";
import { tableKey } from "./model";
import { response, State } from "./shared";
import { useWorkspace } from "./useWorkspace";
import { Content } from "./TableContent";

export const TableChart = lazy(() => import("./TableChart"));

export const Grid = lazy(() => import("./LiveGrid"));

export default function TableScreen({
  id,
  me,
  go,
}: {
  id: string;
  me: Me;
  go: (path: string) => void;
}) {
  const workspace = useWorkspace();
  const query = useQuery({
    queryKey: [...tableKey, id, "detail"],
    queryFn: () =>
      response(
        api.GET("/v3/tables/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    staleTime: 30_000,
  });
  return (
    <BlockMenu kind="table">
      <div
        ref={workspace.ref}
        className={`stack p89-tables p26-screen ${workspace.fullscreen ? "p26-fullscreen" : ""}`}
        data-testid="table-screen"
      >
        <Toolbar>
          <Button onClick={() => go("/tables")}>{t.back}</Button>
        </Toolbar>
        <State query={query} />
        {query.data && (
          <Content
            key={id}
            table={query.data}
            me={me}
            workspace={workspace}
            onDeleted={() => go("/tables")}
          />
        )}
      </div>
    </BlockMenu>
  );
}
