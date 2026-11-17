import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { useScreenParams } from "../../experience/Navigation";
import { useExperience } from "../../experience/context";
import {
  Badge,
  Button,
  Checkbox,
  EmptyState,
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
  return (
    <div className="editor-start stack dashboard-gap">
      <section aria-label={t.continue}>
        <div className="editor-start-heading">
          <h2>{all ? t.all : t.continue}</h2>
          <Button
            onClick={() =>
              go({ view: all ? null : "projects", cursor: null, q: null })
            }
          >
            {all ? t.recent : t.all}
          </Button>
        </div>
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
          <EmptyState
            title={t.noProjects}
            reason={projects.data.reason ?? t.projectsReason}
            action={
              <Button
                onClick={() =>
                  document
                    .getElementById("editor-products")
                    ?.scrollIntoView({ block: "start" })
                }
              >
                {t.products}
              </Button>
            }
          />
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
          <div className="editor-start-grid">
            {projects.data?.items.map((p) => (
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
                <span className="muted">
                  {p.sku_code} · {p.sku_name}
                </span>
                <span className="small muted">
                  {t.changed}{" "}
                  <time dateTime={p.updated_at} title={date(p.updated_at)}>
                    {projectAge(p.updated_at)}
                  </time>{" "}
                  · {p.updated_by_name ?? t.unknownAuthor}
                </span>
                <Badge>{t.publication[p.publication_status]}</Badge>
              </button>
            ))}
          </div>
        )}
        {all && (
          <div className="toolbar">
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
      </section>
      <section id="editor-products" aria-label={t.products}>
        <h2>{t.products}</h2>
        {selectedTemplate && (
          <p role="status">
            {t.choose}: <strong>{e.templateNames[selectedTemplate]}</strong>
          </p>
        )}
        {!writable && <p className="small muted">{t.readonly}</p>}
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
          pending={products.isPending}
          error={products.error}
          retry={() => void products.refetch()}
        />
        {products.data && !products.data.items.length && (
          <EmptyState
            title={t.noProducts}
            reason={products.data.reason ?? e.emptyReason}
          />
        )}
        {products.isPending ? (
          <Skeleton rows={2} />
        ) : (
          <div className="editor-product-grid">
            {products.data?.items.map((p) => (
              <button
                type="button"
                className="editor-start-tile editor-product-tile"
                key={p.id}
                disabled={!writable}
                title={!writable ? t.readonly : undefined}
                onClick={() => go({ sku: p.id, project: null, new: "true" })}
              >
                <div className="editor-product-photo">
                  {photo(p.photo_url, p.name)}
                </div>
                <strong title={p.name}>{p.name}</strong>
                <span className="muted">{p.code}</span>
              </button>
            ))}
          </div>
        )}
        <div className="toolbar">
          <Button
            disabled={!params.has("product_cursor")}
            onClick={() => go({ product_cursor: null })}
          >
            {t.first}
          </Button>
          <Button
            disabled={!products.data?.next_cursor}
            onClick={() => go({ product_cursor: products.data!.next_cursor })}
          >
            {t.next}
          </Button>
        </div>
      </section>
      <section aria-label={t.templates}>
        <h2>{t.templates}</h2>
        <div className="editor-template-gallery">
          {(Object.keys(e.templateNames) as Document["template"][]).map(
            (key) => (
              <button
                type="button"
                key={key}
                className="editor-start-tile"
                disabled={!writable}
                aria-pressed={selectedTemplate === key}
                onClick={() => go({ template: key, product_cursor: null })}
              >
                <TemplatePreview name={key} title={e.templateNames[key]} />
                <strong title={e.templateNames[key]}>
                  {e.templateNames[key]}
                </strong>
                <span>{t.descriptions[key][0]}</span>
                <span className="small muted">{t.descriptions[key][1]}</span>
              </button>
            ),
          )}
        </div>
      </section>
    </div>
  );
}
