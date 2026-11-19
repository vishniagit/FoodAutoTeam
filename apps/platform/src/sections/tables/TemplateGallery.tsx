import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, FileSpreadsheet, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { Button } from "../../ui/primitives";
import { t24 } from "../../i18n/t24";
import { t21 } from "./copy";
import { tableKey, type Table } from "./model";
import { response } from "./shared";

type Template = components["schemas"]["TableTemplateOut"];
export const FRESH_KEY = "t24-fresh-table";

/** Remembers that a table was just created from a template: it opens with «Проба на 5 строках» highlighted. */
export function markFresh(id: string) {
  try {
    sessionStorage.setItem(FRESH_KEY, id);
  } catch {
    /* optional */
  }
}

/** T24 gallery: ready tables on the company's own data, one button each. */
export default function TemplateGallery({ open }: { open: (table: Table) => void }) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...tableKey, "templates"],
    queryFn: () => response(api.GET("/v3/tables/templates")),
    staleTime: 300_000,
  });
  const [busy, setBusy] = useState("");
  const file = useRef<HTMLInputElement>(null);
  async function create(template: Template, upload?: File) {
    setBusy(template.id);
    try {
      let extra = {};
      if (upload) {
        const preview = await response(
          api.POST("/v3/tables/import", {
            params: { query: { filename: upload.name } },
            body: "",
            bodySerializer: () => upload,
            headers: { "Content-Type": "application/octet-stream" },
          }),
        );
        extra = { preview: preview.preview, preview_hash: preview.preview_hash };
      }
      const table = await response(
        api.POST("/v3/tables/from-template", {
          body: { template: template.id, request_key: crypto.randomUUID(), ...extra },
        }),
      );
      markFresh(table.id);
      await client.invalidateQueries({ queryKey: [...tableKey, "list"] });
      open(table);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : t24.gallery.failed);
    } finally {
      setBusy("");
    }
  }
  const items = query.data?.items ?? [];
  if (query.isPending) return null;
  return (
    <section className="t24-gallery" aria-labelledby="t24-gallery-title" data-testid="template-gallery">
      <div className="t24-gallery-head">
        <h2 id="t24-gallery-title">
          <Sparkles size={18} aria-hidden="true" /> {t24.gallery.title}
        </h2>
        <p className="muted">{t24.gallery.lead}</p>
      </div>
      {!items.length && <p className="muted">{t24.gallery.none}</p>}
      <ul className="t24-templates">
        {items.map((template) => (
          <li key={template.id} className="t24-template" data-testid={`template-${template.id}`}>
            <h3>{template.title}</h3>
            <p className="t24-outcome">{template.outcome}</p>
            <div className="t24-preview" role="group" aria-label={`${t24.gallery.preview}: ${template.title}`}>
              <p className="t24-preview-head small muted" aria-hidden="true">
                <span>{t24.gallery.input}</span>
                <span />
                <span>{t24.gallery.result}</span>
              </p>
              <ul>
                {template.preview.map((row) => (
                  <li key={row.input}>
                    <span>{row.input}</span>
                    <ArrowRight size={14} aria-label="→" />
                    <span className="t24-ai-value">{row.result}</span>
                  </li>
                ))}
              </ul>
            </div>
            <p className="small muted">
              {t24.gallery.source}: {template.source_title} · {t24.gallery.refresh[template.refresh ?? "daily"]}
              <br />
              {t24.gallery.aiColumns}:{" "}
              {template.columns
                .map((c) => `${c.title} (${t21.kinds[c.kind as keyof typeof t21.kinds] ?? c.kind})`)
                .join(", ")}
            </p>
            {template.needs_file && <p className="small muted">{t24.gallery.fileHint}</p>}
            <div className="t24-template-action">
              {template.needs_file ? (
                <Button
                  variant="primary"
                  icon={<FileSpreadsheet size={16} />}
                  busy={busy === template.id}
                  disabled={!!busy}
                  onClick={() => {
                    if (file.current) {
                      file.current.dataset.template = template.id;
                      file.current.click();
                    }
                  }}
                >
                  {busy === template.id ? t24.gallery.creating : t24.gallery.createFile}
                </Button>
              ) : (
                <Button
                  variant="primary"
                  busy={busy === template.id}
                  disabled={!!busy}
                  onClick={() => void create(template)}
                  aria-label={`${t24.gallery.create}: ${template.title}`}
                >
                  {busy === template.id ? t24.gallery.creating : t24.gallery.create}
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
      <input
        ref={file}
        type="file"
        hidden
        accept=".xlsx,.csv"
        aria-label={t24.gallery.createFile}
        onChange={(e) => {
          const upload = e.target.files?.[0];
          const template = items.find((t) => t.id === e.target.dataset.template);
          e.target.value = "";
          if (upload && template) void create(template, upload);
        }}
      />
    </section>
  );
}
