import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Input } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { response, text, record, type Data } from "./model";
import { a } from "./advanced-copy";
import { useWrite, Failure, Value } from "./shared";
import { Grid, NativeSelect, Note } from "./advanced-shared";
export default function WbReportImport({
  accounts,
  month,
}: {
  accounts: Data[];
  month: string;
}) {
  const [account, setAccount] = useState(""),
    [report, setReport] = useState(""),
    [since, setSince] = useState(`${month}-01`),
    [until, setUntil] = useState(`${month}-01`),
    [count, setCount] = useState(""),
    [payout, setPayout] = useState(""),
    [source, setSource] = useState(""),
    [confirmed, setConfirmed] = useState(false),
    [file, setFile] = useState<{ filename: string; content: string } | null>(
      null,
    ),
    [preview, setPreview] = useState<Data | null>(null),
    [type, setType] = useState("1"),
    [fileError, setFileError] = useState("");
  const body = {
    manifest: {
      account_id: account,
      report_id: report,
      since,
      until,
      currency: "RUB",
      report_type: Number(type),
      expected_rows: Number(count),
      expected_payout: payout,
      source_ref: source,
      full_report_confirmed: confirmed,
    },
    filename: file?.filename || "",
    content: file?.content || "",
  };
  const calculate = useMutation({
    mutationFn: () =>
      response(api.POST("/v3/finance/advanced/wb/import/preview", { body })),
    onSuccess: (d) =>
      setPreview({ ...record(d), fingerprint: JSON.stringify(body) }),
  });
  const save = useWrite(
    () =>
      response(
        api.POST("/v3/finance/advanced/wb/import", {
          body: { ...body, preview_hash: text(preview?.preview_hash) },
        }),
      ),
    () => {
      setFile(null);
      setPreview(null);
    },
  );
  async function read(value: File) {
    setPreview(null);
    setFile(null);
    if (value.size > 8 * 1024 * 1024) {
      setFileError(a.fileTooLarge);
      return;
    }
    setFileError("");
    const content = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",")[1]);
      reader.onerror = () => reject(new Error(a.fileTooLarge));
      reader.readAsDataURL(value);
    });
    setFile({ filename: value.name, content });
  }
  return (
    <details className="p21-card">
      <summary>{a.wbImport}</summary>
      <form
        className="p6-editor"
        onSubmit={(e) => {
          e.preventDefault();
          calculate.mutate();
        }}
      >
        <FormSection>
          <fieldset disabled={calculate.isPending || save.isPending}>
            <Grid>
              <NativeSelect
                label={a.headings.account}
                value={account}
                required
                onChange={setAccount}
                options={[
                  { value: "", label: a.choose },
                  ...accounts.map((r) => ({
                    value: text(r.id),
                    label: text(r.label),
                  })),
                ]}
              />
              <Input
                label={a.reportNumber}
                value={report}
                onChange={(e) => setReport(e.target.value)}
                pattern="[1-9][0-9]{0,19}"
                required
              />
              <PeriodPicker
                mode="date"
                label={a.headings.since}
                value={since}
                onChange={setSince}
                required
              />
              <PeriodPicker
                mode="date"
                label={a.headings.until}
                value={until}
                onChange={setUntil}
                required
                min={since}
              />
              <NativeSelect
                label={a.reportType}
                value={type}
                onChange={setType}
                options={[
                  { value: "1", label: a.weekly },
                  { value: "2", label: a.daily },
                ]}
              />
              <Input
                label={a.expectedRows}
                value={count}
                onChange={(e) => setCount(e.target.value)}
                inputMode="numeric"
                required
              />
              <Input
                label={a.expected}
                value={payout}
                onChange={(e) => setPayout(e.target.value.replace(",", "."))}
                inputMode="decimal"
                required
              />
              <Note label={a.source} value={source} onChange={setSource} />
              <Input
                label={a.file}
                type="file"
                accept=".xlsx,.csv,.json"
                onChange={(e) => {
                  setConfirmed(false);
                  setPreview(null);
                  setFileError("");
                  if (!e.target.files?.[0]) {
                    setFile(null);
                    return;
                  }
                  if (e.target.files?.[0])
                    void read(e.target.files[0]).catch(() =>
                      setFileError(a.fileTooLarge),
                    );
                }}
              />
            </Grid>
            <label className="p6-check">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
              />
              {a.fullReport}
            </label>
          </fieldset>
          <Button
            type="submit"
            disabled={!file || !confirmed || calculate.isPending}
          >
            {a.importPreview}
          </Button>
          {fileError && <p role="alert">{fileError}</p>}
          <Failure error={calculate.error} />
          <Failure error={save.error} />
          {preview?.fingerprint === JSON.stringify(body) && (
            <>
              <p>
                {a.expectedRows}: {text(preview.rows)} · {a.expected}:{" "}
                <Value value={preview.payout} />
              </p>
              <Button
                type="button"
                disabled={save.isPending}
                onClick={() => save.mutate()}
              >
                {a.importSave}
              </Button>
            </>
          )}
        </FormSection>
      </form>
    </details>
  );
}
