import { p20 } from "../../i18n/p20";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { Button, Card, Input } from "../../ui/primitives";
import { DateValue, State, record, rows, text } from "../../ui/Operations";
import { ProcurementForm } from "./ProcurementForm";
import { number, saveBlob } from "./procurement-model";
import { supplyKey } from "./queries";

export function ReceiptEvidence({
  identity,
  me,
  done,
}: {
  identity: string;
  me: Me;
  done: () => void;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "evidence", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/receipts/{identity}/evidence", {
          params: { path: { identity } },
          signal,
        }),
      ).then(record),
  });
  const [file, setFile] = useState<{
      name: string;
      type: string;
      data: string;
    } | null>(null),
    [fileError, setFileError] = useState("");
  const data = query.data ?? {},
    context = record(data.context);
  return (
    <Card title={p20.copy091}>
      <State query={query} />
      {query.data && (
        <>
          <ul>
            {rows(data.photos)
              .filter((r) => text(r.mime_type).startsWith("image/"))
              .map((r) => (
                <li key={text(r.id)}>
                  <Button
                    variant="ghost"
                    onClick={() => {
                      void result(
                        api.GET(
                          "/v3/supply/procurement/receipts/{identity}/photos/{attachment_id}/download",
                          {
                            params: {
                              path: { identity, attachment_id: text(r.id) },
                            },
                            parseAs: "blob",
                          },
                        ),
                      )
                        .then((blob) => saveBlob(blob, text(r.file_name)))
                        .catch(() => setFileError(p20.copy092));
                    }}
                  >
                    {text(r.file_name)}
                  </Button>
                </li>
              ))}
          </ul>
          {rows(data.items).map((r, i) => (
            <p key={i}>
              {text(r.note)} · <DateValue value={r.created_at} />
            </p>
          ))}
          {data.can_record === true &&
            me.permissions.includes("procurement.write") && (
              <>
                <Input
                  label={p20.copy093}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={(e) => {
                    const chosen = e.target.files?.[0];
                    setFile(null);
                    setFileError("");
                    if (!chosen) return;
                    if (chosen.size > 5 * 1024 * 1024) {
                      setFileError(p20.copy094);
                      return;
                    }
                    const reader = new FileReader();
                    reader.onload = () =>
                      setFile({
                        name: chosen.name,
                        type: chosen.type,
                        data: String(reader.result).split(",")[1],
                      });
                    reader.onerror = () => setFileError(p20.copy095);
                    reader.readAsDataURL(chosen);
                  }}
                />
                {fileError && <p role="alert">{fileError}</p>}
                <ProcurementForm
                  fields={[
                    { key: "barcode", label: p20.copy096, required: false },
                    {
                      key: "note",
                      label: p20.copy097,
                      type: "textarea",
                      required: true,
                    },
                  ]}
                  initial={{ barcode: "", note: "" }}
                  validate={(v) => (!v.barcode && !file ? p20.copy098 : "")}
                  submit={(v, key) =>
                    result(
                      api.POST(
                        "/v3/supply/procurement/receipts/{identity}/evidence",
                        {
                          params: { path: { identity } },
                          body: {
                            receipt_version: number(context.receipt_version),
                            sku_version: number(context.sku_version),
                            idempotency_key: key,
                            note: v.note,
                            barcode: v.barcode || undefined,
                            file_name: file?.name,
                            mime_type: file?.type,
                            content_base64: file?.data,
                          },
                        },
                      ),
                    )
                  }
                  done={done}
                />
              </>
            )}
          <ReceiptDocuments identity={identity} done={done} />
        </>
      )}
    </Card>
  );
}

function ReceiptDocuments({
  identity,
  done,
}: {
  identity: string;
  done: () => void;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "receipt-documents", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/receipts/{identity}/attachments", {
          params: { path: { identity } },
          signal,
        }),
      ).then(record),
  });
  const [file, setFile] = useState<{
      name: string;
      type: string;
      data: string;
    } | null>(null),
    [error, setError] = useState("");
  const data = query.data ?? {};
  return (
    <div className="stack p20-form">
      <h3>{p20.copy099}</h3>
      <State query={query} />
      {rows(data.attachments)
        .filter((r) => !text(r.mime_type).startsWith("image/"))
        .map((r) => (
          <Button
            key={text(r.id)}
            variant="ghost"
            onClick={() => {
              void result(
                api.GET(
                  "/v3/supply/procurement/attachments/{identity}/download",
                  {
                    params: { path: { identity: text(r.id) } },
                    parseAs: "blob",
                  },
                ),
              )
                .then((blob) => saveBlob(blob, text(r.file_name)))
                .catch(() => setError(p20.copy092));
            }}
          >
            {text(r.file_name)}
          </Button>
        ))}
      {data.can_upload === true && (
        <>
          <Input
            label={p20.copy100}
            type="file"
            accept="application/pdf,text/plain"
            onChange={(e) => {
              const chosen = e.target.files?.[0];
              setFile(null);
              setError("");
              if (!chosen) return;
              if (chosen.size > 5 * 1024 * 1024) {
                setError(p20.copy094);
                return;
              }
              const reader = new FileReader();
              reader.onload = () =>
                setFile({
                  name: chosen.name,
                  type:
                    chosen.type ||
                    (chosen.name.endsWith(".txt")
                      ? "text/plain"
                      : "application/pdf"),
                  data: String(reader.result).split(",")[1],
                });
              reader.onerror = () => setError(p20.copy095);
              reader.readAsDataURL(chosen);
            }}
          />
          <ProcurementForm
            fields={[{ key: "note", label: p20.copy101, type: "textarea" }]}
            initial={{ note: "" }}
            validate={() => (!file ? p20.copy102 : "")}
            submit={(v) => {
              if (!file) throw new Error(p20.copy102);
              return result(
                api.POST(
                  "/v3/supply/procurement/receipts/{identity}/attachments",
                  {
                    params: { path: { identity } },
                    body: {
                      object_version: number(data.object_version),
                      file_name: file.name,
                      mime_type: file.type,
                      content_base64: file.data,
                      note: v.note,
                    },
                  },
                ),
              );
            }}
            done={done}
            label={p20.copy103}
          />
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
