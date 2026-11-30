import { ArrowLeft, MoreHorizontal } from "lucide-react";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Menu } from "../../ui/overlays";
import { Button, Select } from "../../ui/primitives";
import { e } from "./copy";
import { withPhoto, history, redo, template, undo } from "./model";
import { useEditorWorkspace } from "./useEditorWorkspace";

export function renderEditorActions({
  name,
  templateKey,
  state,
  setState,
  setSelected,
  project,
  setProject,
  title,
  setTitle,
  setBrief,
  setBaseline,
  busy,
  workspaceData,
  readonly,
  accept,
  initialPhoto,
  dirty,
  mutate,
  save,
}: Pick<ReturnType<typeof useEditorWorkspace>,
  "name" | "templateKey" | "state" | "setState" | "setSelected" | "project" | "setProject" | "title" | "setTitle" | "setBrief" | "setBaseline" | "busy" | "readonly" | "accept" | "initialPhoto" | "dirty" | "mutate" | "save"
> & { workspaceData: NonNullable<ReturnType<typeof useEditorWorkspace>["workspace"]["data"]> }) {
  return (
    <div className="toolbar p10b-actions">
      <Select
        label={e.open}
        value={project?.id ?? "choose"}
        options={[
          { value: "choose", label: e.projectPlaceholder },
          ...workspaceData.projects.map((p) => ({
            value: p.id,
            label: `${p.title} · v${p.version}`,
          })),
        ]}
        onChange={(id) =>
          id !== "choose" &&
          void mutate(async () =>
            accept(
              await result(
                api.GET("/v3/editor/projects/{project_id}", {
                  params: { path: { project_id: id } },
                }),
              ),
            ),
          )
        }
      />
      {!readonly && (
        <>
          <Button
            title={e.undo}
            aria-label={e.undo}
            disabled={busy || !state.past.length}
            onClick={() => setState(undo)}
          >
            <ArrowLeft size={16} />
          </Button>
          <Button
            title={e.redo}
            aria-label={e.redo}
            disabled={busy || !state.future.length}
            onClick={() => setState(redo)}
          >
            <ArrowLeft size={16} className="p10b-redo" />
          </Button>
          <Button
            variant="primary"
            disabled={busy || title.length < 3}
            onClick={() => void mutate(save)}
          >
            {e.save}
          </Button>
          {dirty && (
            <span
              className="p10b-dirty"
              role="img"
              title={e.unsaved}
              aria-label={e.unsaved}
            />
          )}
          <Menu
            trigger={
              <Button aria-label={e.more}>
                <MoreHorizontal size={16} />
              </Button>
            }
            items={[
              {
                label: e.new,
                action: () => {
                  setProject(null);
                  setState(
                    history(
                      withPhoto(template(templateKey, name), initialPhoto),
                    ),
                  );
                  setTitle(name);
                  setBrief("");
                  setBaseline("");
                  setSelected("");
                },
                disabled: busy,
              },
            ]}
          />
        </>
      )}
    </div>
  );
}
