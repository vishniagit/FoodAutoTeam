import { useMutation } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Failure } from "../../ui/Operations";
import { Button } from "../../ui/primitives";
import { fillHandover } from "./shop-model";
import { copySiteValue } from "./SiteAccess";

type Format = "html" | "md";

function download(text: string, format: Format) {
  const blob = new Blob([text], {
    type:
      format === "html"
        ? "text/html;charset=utf-8"
        : "text/markdown;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `slimteam-shop.${format}`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function HandoverActions({
  identity,
  issuedKey,
}: {
  identity: string;
  issuedKey?: string;
}) {
  const handover = useMutation({
    gcTime: 0,
    mutationFn: async (action: Format | "copy") => {
      const format = action === "html" ? "html" : "md";
      const text = await result(
        api.GET("/v3/settings/site/clients/{identity}/handover", {
          params: { path: { identity }, query: { format } },
          parseAs: "text",
        }),
      );
      const contents = fillHandover(text, issuedKey);
      if (action === "copy") await copySiteValue(contents);
      else download(contents, format);
    },
  });
  return (
    <div className="stack">
      <div className="site-actions">
        <Button
          variant="primary"
          busy={handover.isPending && handover.variables === "html"}
          disabled={handover.isPending}
          onClick={() => handover.mutate("html")}
        >
          Скачать инструкцию для магазина (HTML)
        </Button>
        <Button
          disabled={handover.isPending}
          onClick={() => handover.mutate("md")}
        >
          Скачать Markdown
        </Button>
        <Button
          disabled={handover.isPending}
          onClick={() => handover.mutate("copy")}
        >
          Скопировать текст
        </Button>
      </div>
      <Failure error={handover.error} />
    </div>
  );
}
