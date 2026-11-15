import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { ExportButton as WorkbookButton } from "../../ui/WorkbookExport";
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
<<<<<<< HEAD
||||||| 241cff4
  const [error, setError] = useState<unknown>(null);
  const mutation = useMutation({
    mutationFn: async () => {
      const result = await api.POST("/v3/finance/export", {
        body: { q: "", entry_kind: "", provider: "all", ...body },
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
=======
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
>>>>>>> platform/F2
  return (
    <WorkbookButton
      label={t.export}
      run={async () => {
        const result = await api.POST("/v3/finance/export", {
          body: { q: "", entry_kind: "", provider: "all", ...body },
          parseAs: "blob",
        });
        const file: unknown = result.data;
        if (!result.response.ok || !(file instanceof Blob)) {
          const error = result.error as { detail?: unknown } | undefined;
          throw new FinanceError(
            result.response.status,
            typeof error?.detail === "string" ? error.detail : t.invalidFile,
          );
        }
        return { blob: file, response: result.response };
      }}
    />
  );
}
