import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { effectiveRoles } from "../../shell/model";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Card, Input, Select } from "../../ui/primitives";
import { e } from "./copy";
import { history, type Format } from "./model";
import Publications from "./Publications";
import { useEditorWorkspace } from "./useEditorWorkspace";

export function EditorOutput({
  sku,
  me,
  setState,
  setSelected,
  project,
  setProject,
  title,
  setTitle,
  brief,
  setBrief,
  busy,
  comment,
  setComment,
  revision,
  setRevision,
  exportFormat,
  setExportFormat,
  encoding,
  setEncoding,
  quality,
  setQuality,
  setJobId,
  applied,
  setApplied,
  workspaceData,
  workspace,
  job,
  readonly,
  accept,
  dirty,
  mutate,
  save,
  addPhoto,
  download,
}: Pick<ReturnType<typeof useEditorWorkspace>,
  "sku" | "me" | "setState" | "setSelected" | "project" | "setProject" | "title" | "setTitle" | "brief" | "setBrief" | "busy" | "comment" | "setComment" | "revision" | "setRevision" | "exportFormat" | "setExportFormat" | "encoding" | "setEncoding" | "quality" | "setQuality" | "setJobId" | "applied" | "setApplied" | "workspace" | "job" | "readonly" | "accept" | "dirty" | "mutate" | "save" | "addPhoto" | "download"
> & { workspaceData: NonNullable<ReturnType<typeof useEditorWorkspace>["workspace"]["data"]> }) {
  const availability = useAIAvailability("card_images", e.generate, !readonly && workspaceData.can_generate);
  return (
    <div className="p10b-bottom">
      <Card title={e.export}>
        <div className="stack">
          <fieldset disabled={readonly || busy} className="p10b-fieldset">
            <Select
              label={e.exportFormat}
              hint="Выберите размеры готового изображения для нужной площадки. Размер исходного холста задаётся отдельно."
              value={exportFormat}
              options={e.formats}
              onChange={(v) => setExportFormat(v as Format)}
            />
            <Select
              label={e.encoding}
              value={encoding}
              options={[
                { value: "png", label: "PNG" },
                { value: "jpeg", label: "JPG" },
              ]}
              onChange={(v) => setEncoding(v as "png" | "jpeg")}
            />
            <Input
              label={e.quality}
              type="number"
              min={65}
              max={100}
              step={1}
              value={Math.round(quality * 100)}
              disabled={encoding === "png"}
              onChange={(ev) =>
                setQuality(
                  Math.max(0.65, Math.min(1, Number(ev.target.value) / 100)),
                )
              }
            />
            <Button
              variant="primary"
              disabled={title.length < 3}
              onClick={() => void mutate(download)}
            >
              {e.export}
            </Button>
          </fieldset>
          <p className="small muted">{e.limit}</p>
          <Publications
            sku={sku}
            canRevoke={effectiveRoles(me).some(
              (role) => role === "head" || role === "admin",
            )}
          />
        </div>
      </Card>
      <Card title={e.generate}>
        <div className="stack">
          <Input
            label={e.scene}
            value={brief}
            maxLength={4000}
            disabled={readonly || busy}
            onChange={(ev) => setBrief(ev.target.value)}
          />
          <p className="small muted">{e.queueHint}</p>
          {!workspaceData.runner_ready && (
            <p className="small muted">{e.unavailable}</p>
          )}
          <Button
            busy={["queued", "running"].includes(job.data?.status ?? "")}
            disabled={
              readonly ||
              busy ||
              !workspaceData.can_generate || !availability.available ||
              !workspaceData.runner_ready ||
              ["queued", "running"].includes(job.data?.status ?? "")
            }
            onClick={() =>
              void mutate(async () => {
                const saved = dirty || !project ? await save() : project;
                const next = await result(
                  api.POST("/v3/editor/projects/{project_id}/images", {
                    params: { path: { project_id: saved.id } },
                    body: {
                      version: saved.version,
                      idempotency_key: crypto.randomUUID(),
                    },
                  }),
                );
                setJobId(next.id);
              })
            }
          >
            {e.generate}
          </Button>
          <AIAvailabilityNotice availability={availability} />
          {job.data && (
            <AiProgress
              phase={aiPhase(job.data.status)}
              since={imageJobStart(job.data.id)}
              label={
                job.data.status === "queued"
                  ? `${e.queued} ${job.data.position ?? ""}`.trim()
                  : job.data.status === "running"
                    ? e.generating
                    : undefined
              }
              detail={job.data.status === "done" ? e.apply : undefined}
              error={job.data.error}
              expected={u22.ai.typicalImages}
            />
          )}
          {job.data?.asset_id && (
            <Button
              disabled={readonly || applied === job.data.asset_id}
              onClick={() =>
                void mutate(async () => {
                  const data = await workspace.refetch();
                  const asset = data.data?.assets.find(
                    (a) => a.id === job.data?.asset_id,
                  );
                  if (asset) {
                    addPhoto(asset, true);
                    setApplied(asset.id);
                  }
                })
              }
            >
              {e.apply}
            </Button>
          )}
        </div>
      </Card>
      <Card title={e.versions}>
        <div className="stack">
          <Select
            label={e.selectedVersion}
            value={revision}
            options={(project?.versions ?? []).map((v) => ({
              value: v.id,
              label: `v${v.version} · ${new Date(v.created_at).toLocaleDateString("ru-RU")}`,
            }))}
            onChange={setRevision}
          />
          {project && (
            <img
              className="p10b-version-preview"
              src={
                project.versions.find((v) => v.id === revision)
                  ?.preview_url ?? project.preview_url
              }
              alt={e.selectedVersion}
            />
          )}
          <Button
            disabled={busy || !project || !revision}
            onClick={() =>
              void mutate(async () => {
                if (project) {
                  const next = await result(
                    api.GET(
                      "/v3/editor/projects/{project_id}/versions/{revision_id}",
                      {
                        params: {
                          path: {
                            project_id: project.id,
                            revision_id: revision,
                          },
                        },
                      },
                    ),
                  );
                  setState(history(next.document));
                  setTitle(next.title);
                  setBrief(next.brief);
                  setSelected("");
                }
              })
            }
          >
            {e.openVersion}
          </Button>
          <Button
            disabled={readonly || busy || !project || !revision}
            onClick={() =>
              void mutate(async () => {
                if (project) {
                  accept(
                    await result(
                      api.POST("/v3/editor/projects/{project_id}/restore", {
                        params: { path: { project_id: project.id } },
                        body: {
                          version: project.version,
                          revision_id: revision,
                        },
                      }),
                    ),
                  );
                  toast.success(e.restored);
                }
              })
            }
          >
            {e.restore}
          </Button>
          <Input
            label={e.comment}
            value={comment}
            maxLength={2000}
            onChange={(ev) => setComment(ev.target.value)}
          />
          <Button
            disabled={busy || !project || !comment.trim()}
            onClick={() =>
              void mutate(async () => {
                if (project) {
                  const comments = await result(
                    api.POST("/v3/editor/projects/{project_id}/comments", {
                      params: { path: { project_id: project.id } },
                      body: { text: comment },
                    }),
                  );
                  setProject({ ...project, comments });
                  setComment("");
                }
              })
            }
          >
            {e.sendComment}
          </Button>
          {project?.comments.map((c) => (
            <p key={c.id} className="small">
              {c.text}
              <br />
              <span className="muted">
                {c.author} ·{" "}
                {new Date(c.created_at).toLocaleDateString("ru-RU")}
              </span>
            </p>
          ))}
        </div>
      </Card>
    </div>
  );
}

const imageStarts = new Map<string, number>();

/** Image jobs carry no start time: remember the first time this tab saw the job. */
function imageJobStart(id: string) {
  if (!imageStarts.has(id)) imageStarts.set(id, Date.now());
  return imageStarts.get(id)!;
}
