import { copy2 } from "../../i18n/iteration2";
import { msg } from "../../i18n/ru";
import { lazy, Suspense, useState } from "react";
import { Sparkles } from "lucide-react";
import { toast } from "sonner";
import { data } from ".././content";
import {
  Button,
  Card,
  Money,
  ProductThumb,
  Toolbar,
  JobProgress,
  Skeleton,
} from "../../ui/primitives";
import { Kanban } from "../../ui/data";
import { Tabs, Dialog } from "../../ui/overlays";
const Grid = lazy(() => import("../../ui/Grid"));
export default function Tables() {
  const [view, setView] = useState("grid");
  const [promptOpen, setPromptOpen] = useState(false);
  const [prompt, setPrompt] = useState<string>(
    msg("dlya_tovar_prover_kakih_rashodov_ne_hvataet_sebestoimost"),
  );
  const [stress, setStress] = useState(false);
  return (
    <div className="stack">
      <Toolbar>
        <Tabs
          value={view}
          onChange={setView}
          items={[
            { value: "grid", label: msg("setka") },
            { value: "kanban", label: msg("kanban") },
            { value: "gallery", label: msg("galereya") },
          ]}
        />
        <div className="grow" />
        <Button
          icon={<Sparkles size={16} />}
          onClick={() => setPromptOpen(true)}
        >
          {msg("prompt_ii_kolonki")}
        </Button>
        <Button onClick={() => setStress((v) => !v)}>
          {stress ? copy2.f12(data.products.length) : msg("10_000_strok")}
        </Button>
      </Toolbar>
      <Card>
        {view === "grid" ? (
          <Suspense fallback={<Skeleton rows={6} />}>
            <Grid stress={stress} />
          </Suspense>
        ) : view === "kanban" ? (
          <Kanban
            items={data.products}
            columns={[msg("zapolneno"), msg("nuzhna_proverka")]}
            groupBy={(p) =>
              p.cost === null ? msg("nuzhna_proverka") : msg("zapolneno")
            }
            render={(p) => (
              <>
                <h3>{p.name}</h3>
                <Money value={p.cost} reason={msg("ne_zapolneno")} />
              </>
            )}
          />
        ) : (
          <div className="product-gallery">
            {data.products.map((p, i) => (
              <div key={p.id} className="product-tile">
                <ProductThumb name={p.name} photo={p.photo} index={i} large />
                <strong>{p.name}</strong>
                <Money value={p.cost} />
              </div>
            ))}
          </div>
        )}
      </Card>
      <Card title={msg("ochered_ii_maket")}>
        <JobProgress
          label={msg("proverka_sebestoimosti_6_yacheek")}
          value={0}
          state="queued"
        />
      </Card>
      <Dialog
        open={promptOpen}
        onOpenChange={setPromptOpen}
        title={msg("prompt_kolonki")}
        description={msg(
          "ssylki_na_znacheniya_stroki_zadayutsya_v_figurnyh_skobka",
        )}
      >
        <label className="field">
          <span>{msg("instrukciya")}</span>
          <textarea
            aria-label={msg("instrukciya_ii_kolonki")}
            rows={5}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
          />
        </label>
        <Button
          variant="primary"
          onClick={() => {
            setPromptOpen(false);
            toast.success(msg("prompt_sohranen_do_uhoda_s_ekrana"));
          }}
        >
          {msg("sohranit_prompt")}
        </Button>
      </Dialog>
    </div>
  );
}
