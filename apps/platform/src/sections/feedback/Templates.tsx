import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { ApiError, result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  Toolbar,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { f } from "./copy";
import type { Template } from "./model";
const blank = { code: "", title: "", text: "", active: true };
export default function Templates({ canWrite }: { canWrite: boolean }) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["platform", "feedback", "templates"],
    queryFn: () => result(api.GET("/v3/feedback/templates")),
  });
  const [editing, setEditing] = useState<Template | "new" | null>(null);
  const [value, setValue] = useState(blank);
  const [deleting, setDeleting] = useState<Template | null>(null);
  const mutation = useMutation({
    mutationFn: async (remove: boolean) => {
      if (remove && deleting)
        await result(
          api.DELETE("/v3/feedback/templates/{code}", {
            params: { path: { code: deleting.code } },
            body: { version: deleting.version },
          }),
        );
      else if (editing === "new")
        await result(api.POST("/v3/feedback/templates", { body: value }));
      else if (editing)
        await result(
          api.PUT("/v3/feedback/templates/{code}", {
            params: { path: { code: editing.code } },
            body: { ...value, version: editing.version },
          }),
        );
      toast.success(remove ? f.deleted : f.saved);
      setEditing(null);
      setDeleting(null);
      await client.invalidateQueries({
        queryKey: ["platform", "feedback", "templates"],
      });
    },
    onError: (e) =>
      toast.error(
        e instanceof ApiError && e.status === 409 ? f.conflict : f.failed,
      ),
  });
  return (
    <ScreenLayout page="feedback:templates" className="stack p11-templates">
      {canWrite && (
        <Toolbar>
          <Button
            onClick={() => {
              setValue(blank);
              setEditing("new");
            }}
          >
            {f.create}
          </Button>
        </Toolbar>
      )}
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {query.data &&
        (query.data.items.length ? (
          query.data.items.map((t) => (
            <ScreenBlock
              id={`details-${String(t.code).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
              key={t.code}
              title={blockTitle(t.title, layoutCopy.details)}
            >
              <Card
              key={t.code}
              title={t.title}
              aside={
                canWrite && (
                  <Toolbar>
                    <Button
                      variant="ghost"
                      onClick={() => {
                        setValue(t);
                        setEditing(t);
                      }}
                    >
                      {f.edit}
                    </Button>
                    <Button variant="ghost" onClick={() => setDeleting(t)}>
                      {f.remove}
                    </Button>
                  </Toolbar>
                )
              }
            >
              <p className="p11-full-text">{t.text}</p>
              <small className="muted">
                {t.code} · {t.active ? f.active : f.statuses.cancelled}
              </small>
            </Card>
            </ScreenBlock>
          ))
        ) : (
          <EmptyState title={f.noTemplates} reason={f.templateHint} />
        ))}
      <Dialog
        open={Boolean(editing)}
        onOpenChange={(v) => {
          if (!v && !mutation.isPending) setEditing(null);
        }}
        title={editing === "new" ? f.create : f.edit}
        description={`${f.templateHint} ${f.triggerTemplateHint}`}
      >
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate(false);
          }}
        >
          <Input
            label={f.code}
            pattern="[a-z][a-z0-9_]{0,39}"
            maxLength={40}
            required
            disabled={editing !== "new"}
            value={value.code}
            onChange={(e) => setValue({ ...value, code: e.target.value })}
          />
          <Input
            label={f.templateTitle}
            minLength={3}
            maxLength={200}
            required
            value={value.title}
            onChange={(e) => setValue({ ...value, title: e.target.value })}
          />
          <label className="field">
            <span>{f.templateText}</span>
            <textarea
              aria-label={f.templateText}
              rows={6}
              required
              minLength={10}
              maxLength={4000}
              value={value.text}
              onChange={(e) => setValue({ ...value, text: e.target.value })}
            />
          </label>
          <label className="p11-check">
            <Checkbox
              label={f.active}
              checked={value.active}
              onChange={(active) => setValue({ ...value, active })}
            />
            {f.active}
          </label>
          <Button type="submit" disabled={mutation.isPending}>
            {f.save}
          </Button>
        </form>
      </Dialog>
      <Dialog
        open={Boolean(deleting)}
        onOpenChange={(v) => {
          if (!v && !mutation.isPending) setDeleting(null);
        }}
        title={f.remove}
        description={deleting?.title ?? f.templateHint}
      >
        <Button
          disabled={mutation.isPending}
          onClick={() => mutation.mutate(true)}
        >
          {f.remove}
        </Button>
      </Dialog>
    </ScreenLayout>
  );
}
