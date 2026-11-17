import { api } from "../api/client";
/** Reuse the existing workbook endpoint; no extra export format or data query. */
export async function downloadBlockWorkbook(id: string, name: string) {
  const { data, response } = await api.GET(
    "/v3/tables/{identity}/export.xlsx",
    {
      params: { path: { identity: id } },
      parseAs: "blob",
    },
  );
  if (!response.ok || !data) throw new Error("workbook_export_failed");
  const url = URL.createObjectURL(data),
    anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${name}.xlsx`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
