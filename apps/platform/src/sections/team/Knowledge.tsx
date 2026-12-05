import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result, type Me } from "../../shell/model";
import {
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  Switch,
  Toolbar,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import PeriodPicker from "../../ui/PeriodPicker";
import {
  DateValue,
  Failure,
  State,
  Table,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import { t } from "../settings/p18-copy";
import { toggleValue } from "../settings/p18-model";
import { teamKey } from "./model";
import { t as teamCopy } from "./copy";
import "../settings/p18.css";
type Article =
  components["schemas"]["apps__api__domains__knowledge__CreateInput"];

export default function Knowledge({ id, me }: { id?: string; me: Me }) {
  const client = useQueryClient();
  const [q, setQ] = useState(""),
    [selected, setSelected] = useState<string>(),
    [versionId, setVersionId] = useState<string>(),
    [manage, setManage] = useState(false),
    [editor, setEditor] = useState<Row>();
  const identity = selected ?? id;
  const canWrite = me.permissions.includes("team.write");
  const list = useQuery({
    queryKey: [...teamKey, "knowledge", q, manage],
    queryFn: async () =>
      manage
        ? result(api.GET("/v3/team/knowledge/manage"))
        : rows(
            (
              await result(
                api.GET("/v3/team/knowledge", { params: { query: { q } } }),
              )
            ).data.items,
          ).map((v) => record(v.document)),
    staleTime: 60_000,
  });
  const detail = useQuery({
    queryKey: [...teamKey, "knowledge-detail", identity, versionId, manage],
    queryFn: async () => {
      if (manage)
        return result(
          api.GET("/v3/team/knowledge/manage/{document_id}", {
            params: { path: { document_id: identity! } },
          }),
        );
      if (versionId)
        return result(
          api.GET("/v3/team/knowledge/{document_id}/versions/{version_id}", {
            params: { path: { document_id: identity!, version_id: versionId } },
          }),
        );
      return (
        await result(
          api.GET("/v3/team/knowledge/{identity}", {
            params: { path: { identity: identity! } },
          }),
        )
      ).data;
    },
    enabled: !!identity,
  });
  const versions = useQuery({
    queryKey: [...teamKey, "knowledge-versions", identity],
    queryFn: () =>
      result(
        api.GET("/v3/team/knowledge/{document_id}/versions", {
          params: { path: { document_id: identity! } },
        }),
      ),
    enabled: !!identity && !manage,
  });
  const content = record(detail.data?.content),
    document = record(detail.data?.document);
  const refresh = async () => {
    await client.invalidateQueries({ queryKey: teamKey });
    await client.invalidateQueries({ queryKey: ["platform", "search"] });
  };
  const archive = useMutation({
    mutationFn: () =>
      result(
        api.PATCH("/v3/team/knowledge/{document_id}/archive", {
          params: { path: { document_id: identity! } },
          body: {
            version: Number(document.version),
            archived: !document.archived,
          },
        }),
      ),
    onSuccess: refresh,
  });
  return (
    <ScreenLayout page="team:knowledge">
      <>
      <Toolbar>
        <Input
          label={t.articleSearch}
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        {canWrite && (
          <>
            <Switch
              label={t.manage}
              checked={manage}
              onChange={(v) => {
                setManage(v);
                setVersionId(undefined);
              }}
            />
            <Button
              type="button"
              variant="primary"
              onClick={() => setEditor({})}
            >
              {t.newArticle}
            </Button>
          </>
        )}
      </Toolbar>
      <State query={list} />
      <div className="p13b-knowledge">
          <ScreenBlock
            id="details"
            title={blockTitle(t.knowledge, layoutCopy.details)}
          >
            <Card title={t.knowledge}>
          {!!list.data?.length && !identity && <p className="muted">{teamCopy.chooseArticle}</p>}
          {list.data?.length
            ? list.data
                .filter(
                  (v) =>
                    !manage ||
                    !q ||
                    text(v.title)
                      .toLocaleLowerCase("ru")
                      .includes(q.toLocaleLowerCase("ru")),
                )
                .map((v) => (
                  <div key={text(v.id)} className="p13b-article">
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={() => {
                        setSelected(text(v.id));
                        setVersionId(undefined);
                      }}
                    >
                      {text(v.title)}
                    </Button>
                    <small className="muted">
                      {text(v.owner)} · <DateValue value={v.review_on} />{" "}
                      {v.archived ? t.archived : ""}
                    </small>
                  </div>
                ))
            : !list.isPending && (
                <EmptyState title={t.empty} reason={t.noRows} />
              )}
        </Card>
          </ScreenBlock>
          {identity && (
            <ScreenBlock id="details-1" title={layoutCopy.details}>
              <Card>
            <State query={detail} />
            {detail.data && (
              <article className="stack">
                <h2>{text(content.title)}</h2>
                <p className="muted">
                  {t.version} {text(content.revision)} ·{" "}
                      {text(content.owner)} ·{" "}
                  <DateValue value={content.review_on} />
                </p>
                {canWrite && (
                  <div className="p18-actions">
                    <Button
                      type="button"
                      disabled={!!document.archived}
                      onClick={() => setEditor({ document, content })}
                    >
                      {t.newVersion}
                    </Button>
                    <Button
                      type="button"
                      disabled={archive.isPending}
                      onClick={() => archive.mutate()}
                    >
                      {document.archived ? t.restore : t.archive}
                    </Button>
                  </div>
                )}
                <Failure error={archive.error} />
                {rows(content.sections).map((v) => (
                  <section key={text(v.key)}>
                    <h3>{text(v.title)}</h3>
                    <p className="p18-text">{text(v.text)}</p>
                  </section>
                ))}
                {!manage && (
                  <>
                    <h3>{t.history}</h3>
                    <State query={versions} />
                    <Table
                      label={t.history}
                      headings={[t.version, t.name, t.reviewOn, t.actions]}
                    >
                      {versions.data?.map((v) => (
                        <tr key={text(v.id)}>
                          <th scope="row">{text(v.revision)}</th>
                          <td>{text(v.title)}</td>
                          <td>
                            <DateValue value={v.review_on} />
                          </td>
                          <td>
                            <Button
                              type="button"
                              onClick={() => setVersionId(text(v.id))}
                            >
                              {t.preview}
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </Table>
                  </>
                )}
              </article>
            )}
          </Card>
            </ScreenBlock>
          )}
      </div>
      <Dialog
        open={!!editor}
        onOpenChange={(open) => {
          if (!open) setEditor(undefined);
        }}
        title={editor?.document ? t.newVersion : t.newArticle}
        description={t.articleHint}
      >
        {editor && (
          <ArticleForm
            initial={editor}
            me={me}
            done={(id) => {
              setEditor(undefined);
              setSelected(id);
              setVersionId(undefined);
              void refresh();
            }}
          />
        )}
      </Dialog>
    </>
    </ScreenLayout>
  );
}
function ArticleForm({
  initial,
  me,
  done,
}: {
  initial: Row;
  me: Me;
  done: (id: string) => void;
}) {
  const content = record(initial.content),
    document = record(initial.document);
  const today = new Date().toISOString().slice(0, 10);
  const [code, setCode] = useState(""),
    [title, setTitle] = useState(text(content.title, "")),
    [owner, setOwner] = useState(text(content.owner, me.name ?? "")),
    [source, setSource] = useState(text(content.source_ref, ""));
  const [effective, setEffective] = useState(
      text(content.effective_from, today),
    ),
    [review, setReview] = useState(text(content.review_on, today));
  const [roles, setRoles] = useState<string[]>(
    Array.isArray(content.access_roles) ? content.access_roles : [...me.roles],
  );
  const [sections, setSections] = useState<Article["sections"]>(
    content.sections
      ? rows(content.sections).map((v) => ({
          key: text(v.key),
          title: text(v.title),
          text: text(v.text),
        }))
      : [{ key: "main", title: "", text: "" }],
  );
  const roleOptions = useQuery({
    queryKey: [...teamKey, "knowledge-roles"],
    queryFn: () => result(api.GET("/v3/team/knowledge/roles")),
  });
  const mutation = useMutation({
    mutationFn: () => {
      const body = {
        title,
        owner,
        source_ref: source,
        effective_from: effective,
        review_on: review,
        access_roles: roles,
        sections,
      };
      return document.id
        ? result(
            api.POST("/v3/team/knowledge/{document_id}/versions", {
              params: { path: { document_id: text(document.id) } },
              body: { ...body, version: Number(document.version) },
            }),
          )
        : result(api.POST("/v3/team/knowledge", { body: { ...body, code } }));
    },
    onSuccess: (value) => done(text(record(value.document).id)),
  });
  return (
    <form
      className="p18-form"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      {!document.id && (
        <Input
          label={t.code}
          value={code}
          onChange={(e) => setCode(e.target.value)}
          required
          pattern="[a-z][a-z0-9_-]{2,79}"
          maxLength={80}
        />
      )}
      <Input
        label={t.name}
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        required
        minLength={3}
        maxLength={200}
      />
      <Input
        label={t.owner}
        value={owner}
        onChange={(e) => setOwner(e.target.value)}
        required
        minLength={2}
        maxLength={200}
      />
      <Input
        label={t.source}
        value={source}
        onChange={(e) => setSource(e.target.value)}
        required
        minLength={3}
        maxLength={500}
      />
      <PeriodPicker
        mode="date"
        label={t.effectiveFrom}
        value={effective}
        onChange={setEffective}
        required
      />
      <PeriodPicker
        mode="date"
        label={t.reviewOn}
        value={review}
        onChange={setReview}
        min={effective}
        required
      />
      <State query={roleOptions} />
      <fieldset>
        <legend>{t.access}</legend>
        {Object.entries(roleOptions.data ?? {}).map(([role, label]) => (
          <Checkbox
            key={role}
            label={label}
            showLabel
            checked={roles.includes(role)}
            onChange={(checked) => setRoles(toggleValue(roles, role, checked))}
          />
        ))}
      </fieldset>
      {sections.map((v, index) => (
        <fieldset key={v.key}>
          <legend>
            {t.articleSections} {index + 1}
          </legend>
          <Input
            label={t.sectionTitle}
            value={v.title}
            required
            minLength={2}
            maxLength={200}
            onChange={(e) =>
              setSections(
                sections.map((old, i) =>
                  i === index ? { ...old, title: e.target.value } : old,
                ),
              )
            }
          />
          <label>
            {t.sectionText}
            <textarea
              aria-label={t.sectionText}
              required
              minLength={3}
              maxLength={15000}
              value={v.text}
              onChange={(e) =>
                setSections(
                  sections.map((old, i) =>
                    i === index ? { ...old, text: e.target.value } : old,
                  ),
                )
              }
            />
          </label>
          <Button
            type="button"
            disabled={sections.length <= 1}
            onClick={() => setSections(sections.filter((_, i) => i !== index))}
          >
            {t.removeSection}
          </Button>
        </fieldset>
      ))}
      <Button
        type="button"
        disabled={sections.length >= 20}
        onClick={() =>
          setSections([
            ...sections,
            {
              key: `s_${crypto.randomUUID().replaceAll("-", "")}`,
              title: "",
              text: "",
            },
          ])
        }
      >
        {t.addSection}
      </Button>
      <Failure error={mutation.error} />
      <Button
        type="submit"
        variant="primary"
        disabled={mutation.isPending || !roles.length}
      >
        {t.save}
      </Button>
    </form>
  );
}
