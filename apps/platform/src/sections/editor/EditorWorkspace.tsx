import { type Me } from "../../shell/model";
import { Badge, EmptyState, Skeleton } from "../../ui/primitives";
import { e } from "./copy";
import { sizes } from "./model";
import Canvas from "./Canvas";
import { useEditorWorkspace } from "./useEditorWorkspace";
import { renderEditorActions } from "./EditorActions";
import { renderLayers } from "./EditorLayers";
import { renderLayerProperties } from "./EditorProperties";
import { renderEditorOutput } from "./EditorOutput";

export function Workspace({
  sku,
  name,
  source,
  me,
  requestedTemplate,
}: {
  sku: string;
  name: string;
  source: string | null;
  me: Me;
  requestedTemplate: string | null;
}) {
  const view = useEditorWorkspace({ sku, name, source, me, requestedTemplate });
  const {
    canvas, root, fileInput, selected, setSelected, busy, safe, setSafe, rights,
    workspace, doc, readonly, patch, keys,
  } = view;
  if (workspace.isPending) return <Skeleton rows={5} />;
  if (workspace.isError) return <EmptyState title={e.empty} reason={e.error} />;
  return (
    <div
      ref={root}
      className="p10b-work"
      onKeyDown={keys}
      tabIndex={-1}
      aria-busy={busy}
    >
      {readonly && <p className="muted">{e.readonly}</p>}
      {renderEditorActions( { ...view, workspaceData: workspace.data})}
      <div className="editor-v2">
        {renderLayers(view)}
        <div className="editor-workspace">
          <div className="row-between">
            <span className="small muted">{e.subtitle}</span>
            <Badge>{sizes[doc.format].join(" × ")}</Badge>
          </div>
          <Canvas
            ref={canvas}
            doc={doc}
            selected={selected}
            select={setSelected}
            change={patch}
            readonly={readonly || busy}
            safe={safe}
            addPhoto={() => {
              if (rights.trim().length < 3)
                root.current
                  ?.querySelector<HTMLInputElement>(
                    'input[name="photo_rights"]',
                  )
                  ?.focus();
              else fileInput.current?.click();
            }}
          />
          <label className="p10b-check">
            <input
              type="checkbox"
              checked={safe}
              onChange={(ev) => setSafe(ev.target.checked)}
            />
            {e.safe}
          </label>
          <p className="small muted">{e.safeHint}</p>
          <p className="small muted" id="p10b-keyboard">
            {e.keys}
          </p>
        </div>
        {renderLayerProperties( { ...view, workspaceData: workspace.data})}
      </div>
      {renderEditorOutput( { ...view, workspaceData: workspace.data})}
    </div>
  );
}
