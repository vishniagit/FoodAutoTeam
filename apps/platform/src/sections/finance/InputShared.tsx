import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { Button } from "../../ui/primitives";
import { Failure } from "./shared";
import { FinanceError } from "./model";
import { inputCopy as t } from "./inputCopy";

export async function readFile(file: File) {
  if (!file.size || file.size > 5 * 1024 * 1024)
    throw new FinanceError(422, t.invalidFile);
  const data = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (const byte of data) binary += String.fromCharCode(byte);
  return { filename: file.name, content: btoa(binary) };
}
type ExportInput = components["schemas"]["FinanceExport"];
export function ExportButton({
  body,
}: {
  body: Pick<ExportInput, "kind" | "months"> & Partial<ExportInput>;
}) {
  const [error, setError] = useState<unknown>(null);
  const mutation = useMutation({
    mutationFn: async () => {
      const result = await api.POST("/v3/finance/export", {
        body: {
          q: "",
          entry_kind: "",
          provider: "all",
          direction: "out",
          ...body,
        },
        parseAs: "blob",
      });
      const file: unknown = result.data;
      if (!result.response.ok || !(file instanceof Blob))
        throw new FinanceError(result.response.status, t.invalidFile);
      const url = URL.createObjectURL(file);
      const a = document.createElement("a");
      a.href = url;
      a.download = `finance-${body.kind}.xlsx`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
  });
  return (
    <>
      <Button
        disabled={mutation.isPending}
        onClick={() => {
          setError(null);
          mutation.mutate(undefined, { onError: setError });
        }}
      >
        {t.export}
      </Button>
      <Failure error={error} />
    </>
  );
}
