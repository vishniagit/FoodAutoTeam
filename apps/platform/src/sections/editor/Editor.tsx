import Start from "./Start";
import { type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { api } from "../../api/client";
import { result, factoryReturn, type Me } from "../../shell/model";
import { ProductDrop } from "../../ui/DragDrop";
import { Button, EmptyState, PageHeader, Skeleton } from "../../ui/primitives";
import { e } from "./copy";
import { mobileCopy } from "../../i18n/mobile";
import "./editor.css";
import { Workspace } from "./EditorWorkspace";

export default function Editor({
  me,
  action,
  sku,
  onSkuChange,
}: {
  me: Me;
  action?: ReactNode;
  sku: string;
  onSkuChange: (id: string) => void;
}) {
  const back = factoryReturn(
    new URLSearchParams(location.search).get("return"),
  );
  const detail = useQuery({
    queryKey: ["platform", "factory", "product", sku],
    enabled: !!sku,
    queryFn: () =>
      result(
        api.GET("/v3/factory/products/{sku}", { params: { path: { sku } } }),
      ),
    staleTime: 60_000,
  });
  return (
    <section className="p10b-editor">
      <PageHeader title={e.title} subtitle={e.subtitle} action={action} />
      {sku && <ProductDrop accept={onSkuChange} />}
      <p className="mobile-editor-hint">{mobileCopy.editorHint}</p>
      {back && (
        <Button asChild variant="primary">
          <a href={back}>
            <ArrowLeft size={16} />
            {e.back}
          </a>
        </Button>
      )}
      {!sku ? (
        <Start me={me} />
      ) : sku && detail.data ? (
        <Workspace
          key={sku}
          sku={sku}
          name={detail.data.name}
          requestedTemplate={new URLSearchParams(location.search).get(
            "template",
          )}
          source={detail.data.photo_url}
          me={me}
        />
      ) : sku && detail.isPending ? (
        <Skeleton rows={3} />
      ) : sku && detail.isError ? (
        <EmptyState title={e.empty} reason={e.error} />
      ) : (
        <EmptyState title={e.empty} reason={e.emptyReason} />
      )}
    </section>
  );
}
