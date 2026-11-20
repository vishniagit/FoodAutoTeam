import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { useScreenParams } from "../../experience/Navigation";
import { useExperience } from "../../experience/context";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Input,
  Skeleton,
} from "../../ui/primitives";
import { DataTable } from "../../ui/data";
import { QueryState } from "../../shell/Screens";
import { date } from "../../lib/format";
import { Photo } from "../products/shared";
import { e } from "./copy";
import { start as t } from "./start-copy";
import { projectAge } from "./project-age";
import TemplatePreview from "./TemplatePreview";
import type { Document } from "./model";
import "./images.css";

export default function Start({ me }: { me: Me }) {
  const params = useScreenParams();
  const experience = useExperience();
  const all = params.get("view") === "projects";
  const [q, setQ] = useState(params.get("q") ?? "");
  const [productQ, setProductQ] = useState(params.get("product_q") ?? "");
  const without = params.get("without_projects") === "true";
  const selectedTemplate = Object.keys(e.templateNames).includes(
    params.get("template") ?? "",
  )
    ? (params.get("template") as Document["template"])
    : undefined;
  const writable = me.permissions.includes("design.write");
  const go = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    next.set("mode", "layout");
    for (const [key, value] of Object.entries(patch)) {
      if (value === null) next.delete(key);
      else next.set(key, value);
    }
    const href = "/editor?" + next;
    if (experience) experience.go(href);
    else location.assign(href);
  };
  const projects = useQuery({
    queryKey: [
      "platform",
      "editor",
      "projects",
      all,
      params.get("q"),
      params.get("cursor"),
    ],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/editor/projects", {
          params: {
            query: {
              q: params.get("q") ?? "",
              limit: all ? 20 : 8,
              cursor: params.get("cursor") ?? undefined,
            },
          },
          signal,
        }),
      ),
    staleTime: 30_000,
  });
  const products = useQuery({
    queryKey: [
      "platform",
      "editor",
      "start-products",
      params.get("product_q"),
      without,
      params.get("product_cursor"),
    ],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/editor/products", {
          params: {
            query: {
              q: params.get("product_q") ?? "",
              without_projects: without,
              limit: 12,
              cursor: params.get("product_cursor") ?? undefined,
            },
          },
          signal,
        }),
      ),
    staleTime: 30_000,
  });
  const open = (id: string, sku: string) =>
    go({ sku, project: id, template: null, new: null });
  const photo = (url: string | null, name: string) => (
    <Photo key={url ?? name} product={{ photo_url: url, name }} large />
  );
  const scrollToProducts = () =>
    document
      .getElementById("editor-products")
      ?.scrollIntoView?.({ block: "start" });
  const productFilter = !!params.get("product_q") || without;
  // E26: every section is a card with a one-row header; empty states are one line with an action.
  return (
    <div className="editor-start">
      <Card
        title={all ? t.all : t.continue}
        className="e26-card"
        aside={
          <Button
            size="compact"
            onClick={() =>
              go({ view: all ? null : "projects", cursor: null, q: null })
            }
          >
            {all ? t.recent : t.all}
          </Button>
        }
      >
        <div className="e26-body">
          {projects.data && (
            <div className="row">
              <span>{t.shownProjects} <ExplainValue request={countRequest("content_queue", {
                view: "editor", q: params.get("q") ?? "", cursor: params.get("cursor") ?? undefined, limit: all ? 20 : 8,
              })}>
                {projects.data.items.length}
              </ExplainValue></span>
            </div>
          )}
          {all && (
            <form
              className="toolbar"
              onSubmit={(event) => {
                event.preventDefault();
                go({ q, cursor: null });
              }}
            >
              <Input
                label={t.searchProjects}
                value={q}
                onChange={(event) => setQ(event.target.value)}
              />
              <Button type="submit">{t.find}</Button>
            </form>
          )}
          <QueryState
            pending={projects.isPending}
            error={projects.error}
            retry={() => void projects.refetch()}
          />
          {projects.data && !projects.data.items.length && (
            <p className="e26-line" role="status">
              <span>
                <strong>{t.noProjects}.</strong>{" "}
                {projects.data.reason ?? t.projectsReason}
              </span>
              <Button size="compact" onClick={scrollToProducts}>
                {t.products}
              </Button>
            </p>
          )}
          {all ? (
            projects.data &&
            !!projects.data.items.length && (
              <DataTable
                defaultVisible={(ids) => ids.slice(0, 6)}
                tableId="editor.start.1"
                caption={t.all}
                data={projects.data.items}
                onOpen={(p) => open(p.id, p.sku_id)}
                columns={[
                  {
                    accessorKey: "title",
                    header: e.name,
                    cell: ({ row: { original: p } }) => (
                      <strong title={p.title}>{p.title}</strong>
                    ),
                  },
                  { accessorKey: "sku_code", header: e.product },
                  {
                    accessorKey: "updated_at",
                    header: t.changed,
                    cell: ({ row }) => date(row.original.updated_at),
                  },
                  { accessorKey: "updated_by_name", header: t.author },
                  {
                    accessorKey: "publication_status",
                    header: t.status,
                    cell: ({ row }) => (
                      <Badge>
                        {t.publication[row.original.publication_status]}
                      </Badge>
                    ),
                  },
                ]}
              />
            )
          ) : (
            !!projects.data?.items.length && (
              <div className="editor-start-grid">
                {projects.data.items.map((p) => (
                  <button
                    type="button"
                    className="editor-start-tile"
                    key={p.id}
                    onClick={() => open(p.id, p.sku_id)}
                  >
                    <div className="editor-project-photo">
                      {photo(
                        p.preview_asset_id
                          ? `/api/v3/editor/assets/${encodeURIComponent(p.preview_asset_id)}/image`
                          : p.photo_url,
                        p.sku_name,
                      )}
                    </div>
                    <strong title={p.title}>{p.title}</strong>
                    <span className="e26-meta e26-clamp" title={`${p.sku_code} · ${p.sku_name}`}>
                      {p.sku_code} · {p.sku_name}
                    </span>
                    <span className="e26-meta">
                      {t.changed}{" "}
                      <time dateTime={p.updated_at} title={date(p.updated_at)}>
                        {projectAge(p.updated_at)}
                      </time>{" "}
                      · {p.updated_by_name ?? t.unknownAuthor}
                    </span>
                    <Badge
                      tone={
                        p.publication_status === "published"
                          ? "success"
                          : p.publication_status === "exported"
                            ? "info"
                            : "neutral"
                      }
                    >
                      {t.publication[p.publication_status]}
                    </Badge>
                  </button>
                ))}
              </div>
            )
          )}
          {all && (
            <div className="button-group">
              <Button
                disabled={!params.has("cursor")}
                onClick={() => go({ cursor: null })}
              >
                {t.first}
              </Button>
              <Button
                disabled={!projects.data?.next_cursor}
                onClick={() => go({ cursor: projects.data!.next_cursor })}
              >
                {t.next}
              </Button>
            </div>
          )}
        </div>
      </Card>
      <div id="editor-products" className="editor-start-anchor">
        <Card
          title={t.products}
          subtitle={!writable ? t.readonly : undefined}
          className="e26-card"
        >
          <div className="e26-body">
            {selectedTemplate && (
              <p role="status" className="e26-line e26-template-notice">
                <span>
                  {t.choose}: <strong>{e.templateNames[selectedTemplate]}</strong>
                </span>
              </p>
            )}
            <form
              className="toolbar"
              onSubmit={(event) => {
                event.preventDefault();
                go({ product_q: productQ, product_cursor: null });
              }}
            >
              <Input
                label={t.searchProducts}
                value={productQ}
                onChange={(event) => setProductQ(event.target.value)}
              />
              <Button type="submit">{t.find}</Button>
              <label className="editor-start-check">
                <Checkbox
                  label={t.without}
                  checked={without}
                  onChange={(value) =>
                    go({
                      without_projects: value ? "true" : null,
                      product_cursor: null,
                    })
                  }
                />
                <span>{t.without}</span>
              </label>
            </form>
            <QueryState
              pending={false}
              error={products.error}
              retry={() => void products.refetch()}
            />
            {products.data && !products.data.items.length && (
              <p className="e26-line" role="status">
                <span>
                  <strong>{t.noProducts}.</strong>{" "}
                  {products.data.reason ?? e.emptyReason}
                </span>
                {productFilter && (
                  <Button
                    size="compact"
                    onClick={() => {
                      setProductQ("");
                      go({
                        product_q: null,
                        without_projects: null,
                        product_cursor: null,
                      });
                    }}
                  >
                    {t.reset}
                  </Button>
                )}
              </p>
            )}
            {products.isPending ? (
              <Skeleton rows={2} />
            ) : (
              !!products.data?.items.length && (
                <div className="editor-product-grid">
                  {products.data.items.map((p) => (
                    <button
                      type="button"
                      className="editor-start-tile editor-product-tile"
                      key={p.id}
                      disabled={!writable}
                      title={!writable ? t.readonly : undefined}
                      onClick={() =>
                        go({ sku: p.id, project: null, new: "true" })
                      }
                    >
                      <div className="editor-product-photo">
                        {photo(p.photo_url, p.name)}
                      </div>
                      <strong title={p.name}>{p.name}</strong>
                      <span className="e26-meta">{p.code}</span>
                    </button>
                  ))}
                </div>
              )
            )}
            {(params.has("product_cursor") || !!products.data?.next_cursor) && (
              <div className="button-group">
                <Button
                  disabled={!params.has("product_cursor")}
                  onClick={() => go({ product_cursor: null })}
                >
                  {t.first}
                </Button>
                <Button
                  disabled={!products.data?.next_cursor}
                  onClick={() =>
                    go({ product_cursor: products.data!.next_cursor })
                  }
                >
                  {t.next}
                </Button>
              </div>
            )}
          </div>
        </Card>
      </div>
      <Card title={t.templates} subtitle={t.templatesHint} className="e26-card">
        <div className="e26-body">
          <div className="editor-template-gallery">
            {(Object.keys(e.templateNames) as Document["template"][]).map(
              (key) => (
                <button
                  type="button"
                  key={key}
                  className="editor-start-tile"
                  disabled={!writable}
                  aria-pressed={selectedTemplate === key}
                  onClick={() => {
                    go({ template: key, product_cursor: null });
                    scrollToProducts();
                  }}
                >
                  <TemplatePreview name={key} title={e.templateNames[key]} />
                  <strong title={e.templateNames[key]}>
                    {e.templateNames[key]}
                  </strong>
                  <span className="e26-meta">{t.descriptions[key][0]}</span>
                </button>
              ),
            )}
          </div>
        </div>
      </Card>
    </div>
  );
}
