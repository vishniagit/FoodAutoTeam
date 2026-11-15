import { c } from "../i18n/real";
import { AccentPicker } from "../ui/Personalization";
import { msg } from "../i18n/ru";
import { lazy, Suspense, useState, type ReactNode } from "react";
import { Plus, MoreHorizontal, Settings } from "lucide-react";
import { toast } from "sonner";
import * as UI from "../ui/primitives";
import {
  ActionPreview,
  Combobox,
  CommandPalette,
  Dialog,
  Inspector,
  Menu,
  Popover,
  Tabs,
} from "../ui/overlays";
import { data, markets, screens } from "./content";
import { useLab } from "./context";
import { DeferredSample } from "./DeferredSample";
import { ChartPreview } from "./shared";
const Grid = lazy(() => import("../ui/Grid"));
const TableSample = lazy(() =>
  import("./DataSamples").then((m) => ({ default: m.TableSample })),
);
const KanbanSample = lazy(() =>
  import("./DataSamples").then((m) => ({ default: m.KanbanSample })),
);

export const componentNames = [
  "Button",
  "IconButton",
  "Input",
  "Select",
  "Combobox",
  "DatePicker",
  "PeriodPicker",
  "Checkbox",
  "Switch",
  "Tabs",
  "Dialog",
  "Inspector",
  "Popover",
  "Tooltip",
  "Menu",
  "CommandPalette",
  "Toast",
  "Badge",
  "Kpi",
  "Card",
  "EmptyState",
  "Skeleton",
  "DataTable",
  "Grid",
  "Chart",
  "Avatar",
  "Kanban",
  "MarketplaceTag",
  "Money",
  "Delta",
  "ProductThumb",
  "ActionPreview",
  "JobProgress",
  "Sparkline",
  "Metric",
  "FilterChip",
  "PageHeader",
  "Toolbar",
  "Separator",
  "TokenSwatch",
] as const;
export default function Gallery() {
  const { navigate } = useLab();
  const [selection, setSelection] = useState("wb");
  const [checked, setChecked] = useState(false);
  const [tab, setTab] = useState("one");
  const [dialog, setDialog] = useState(false);
  const [inspector, setInspector] = useState(false);
  const [command, setCommand] = useState(false);
  const [date, setDate] = useState("2026-11-14");
  const [period, setPeriod] = useState("oct");
  const [combo, setCombo] = useState<string>(msg("kedrovyi_grilyazh"));
  const [state, setState] = useState("ready");
  const samples: Record<(typeof componentNames)[number], ReactNode> = {
    Button: (
      <div className="inline wrap">
        <UI.Button variant="primary">{msg("osnovnoe")}</UI.Button>
        <UI.Button>{msg("obychnoe")}</UI.Button>
        <UI.Button disabled>{msg("nedostupno")}</UI.Button>
      </div>
    ),
    IconButton: (
      <UI.IconButton
        label={msg("nastroiki_komponenta")}
        onClick={() =>
          toast.info(msg("nastroiki_otkryvayutsya_v_kontekste_ekrana"))
        }
      >
        <Settings size={18} />
      </UI.IconButton>
    ),
    Input: (
      <>
        <UI.Input
          label={msg("nazvanie_tovara")}
          placeholder={msg("naprimer_grilyazh")}
        />
        <UI.Input
          label={msg("pole_s_oshibkoi")}
          aria-invalid
          defaultValue=""
          hint={msg("ukazhite_nazvanie")}
        />
      </>
    ),
    Select: (
      <UI.Select
        label={msg("ploschadka")}
        value={selection}
        onChange={setSelection}
        options={markets.slice(1)}
      />
    ),
    Combobox: (
      <Combobox
        label={msg("naiti_tovar")}
        value={combo}
        onChange={setCombo}
        options={data.products.map((p) => p.name)}
      />
    ),
    DatePicker: <UI.DatePicker value={date} onChange={setDate} />,
    PeriodPicker: <UI.PeriodPicker value={period} onChange={setPeriod} />,
    Checkbox: (
      <label className="check-label">
        <UI.Checkbox
          label={msg("vybrat_tovar")}
          checked={checked}
          onChange={setChecked}
        />
        {msg("vybrat_tovar")}
      </label>
    ),
    Switch: (
      <UI.Switch
        label={msg("uvedomlyat_o_rezultate")}
        checked={checked}
        onChange={setChecked}
      />
    ),
    Tabs: (
      <Tabs
        value={tab}
        onChange={setTab}
        items={[
          {
            value: "one",
            label: msg("dannye"),
            content: <p className="tab-body">{msg("soderzhimoe_dannyh")}</p>,
          },
          {
            value: "two",
            label: msg("kontent"),
            content: <p className="tab-body">{msg("soderzhimoe_kontenta")}</p>,
          },
        ]}
      />
    ),
    Dialog: (
      <UI.Button onClick={() => setDialog(true)}>
        {msg("otkryt_dialog")}
      </UI.Button>
    ),
    Inspector: (
      <UI.Button onClick={() => setInspector(true)}>
        {msg("otkryt_inspektor")}
      </UI.Button>
    ),
    Popover: (
      <Popover
        title={msg("parametry")}
        trigger={<UI.Button>{msg("parametry")}</UI.Button>}
      >
        <UI.Switch
          label={msg("tolko_moi")}
          checked={checked}
          onChange={setChecked}
        />
      </Popover>
    ),
    Tooltip: (
      <UI.Tooltip text={msg("sozdat_zadachu")}>
        <UI.IconButton
          label={msg("sozdat_zadachu_v_vitrine")}
          onClick={() => toast.info(msg("primer_deistviya"))}
        >
          <Plus size={18} />
        </UI.IconButton>
      </UI.Tooltip>
    ),
    Menu: (
      <Menu
        trigger={
          <UI.IconButton label={msg("menyu_deistvii")}>
            <MoreHorizontal size={18} />
          </UI.IconButton>
        }
        items={[
          {
            label: msg("sozdat_kopiyu"),
            action: () => toast.success(msg("kopiya_v_makete")),
          },
          { label: msg("arhivirovat"), action: () => {}, disabled: true },
        ]}
      />
    ),
    CommandPalette: (
      <UI.Button onClick={() => setCommand(true)}>
        {msg("poisk_i_komandy_ctrl_k")}
      </UI.Button>
    ),
    Toast: (
      <div className="inline wrap">
        <UI.Button
          onClick={() => toast.success(msg("izmeneniya_sohraneny_v_makete"))}
        >
          {msg("pokazat_uvedomlenie")}
        </UI.Button>
        <UI.Button onClick={() => toast.info(msg("toast_info"))}>
          {msg("toast_info")}
        </UI.Button>
        <UI.Button onClick={() => toast.warning(msg("toast_warning"))}>
          {msg("toast_warning")}
        </UI.Button>
        <UI.Button onClick={() => toast.error(msg("toast_error"))}>
          {msg("toast_error")}
        </UI.Button>
      </div>
    ),
    Badge: (
      <div className="inline wrap">
        {(
          [
            "neutral",
            "success",
            "warning",
            "serious",
            "danger",
            "info",
          ] as const
        ).map((t, i) => (
          <UI.Badge key={t} tone={t}>
            {
              [
                msg("chernovik"),
                msg("gotovo"),
                msg("proverit"),
                msg("serious_status"),
                msg("oshibka"),
                msg("v_ocheredi"),
              ][i]
            }
          </UI.Badge>
        ))}
      </div>
    ),
    Kpi: (
      <UI.Kpi
        label={msg("vyruchka_maket")}
        value={<UI.Money value={128000} />}
        change={12.4}
        values={data.trend}
      />
    ),
    Card: (
      <UI.Card title={msg("zagolovok")}>{msg("soderzhimoe_kartochki")}</UI.Card>
    ),
    EmptyState: (
      <UI.EmptyState reason={msg("dobavte_pervyi_tovar_ili_izmenite_filtry")} />
    ),
    Skeleton: <UI.Skeleton />,
    DataTable: (
      <Suspense fallback={<UI.Skeleton />}>
        <TableSample />
      </Suspense>
    ),
    Grid: (
      <Suspense fallback={<UI.Skeleton />}>
        <Grid />
      </Suspense>
    ),
    Chart: <ChartPreview />,
    Avatar: (
      <div className="inline">
        <UI.Avatar name={msg("anna")} initials={msg("an")} />
        <UI.Avatar name={msg("mariya")} initials={msg("mr")} />
      </div>
    ),
    Kanban: (
      <Suspense fallback={<UI.Skeleton />}>
        <KanbanSample />
      </Suspense>
    ),
    MarketplaceTag: (
      <div className="inline">
        {markets.slice(1).map((m) => (
          <UI.MarketplaceTag key={m.value} market={m.value} />
        ))}
      </div>
    ),
    Money: (
      <div className="stack">
        <UI.Money value={1234567.89} />
        <UI.Money value={0} />
        <UI.Money value={null} reason={msg("istochnik_ne_podklyuchen")} />
      </div>
    ),
    Delta: (
      <div className="inline">
        <UI.Delta value={12.4} />
        <UI.Delta value={-3.1} />
        <UI.Delta value={null} />
      </div>
    ),
    ProductThumb: (
      <div className="inline">
        <UI.ProductThumb
          name={data.products[0].name}
          photo={data.products[0].photo}
        />
        <UI.ProductThumb
          name={data.products[1].name}
          photo={data.products[1].photo}
          index={1}
        />
      </div>
    ),
    ActionPreview: (
      <ActionPreview
        title={msg("izmenenie_ceny_wb")}
        before={<UI.Money value={490} />}
        after={<UI.Money value={520} />}
      />
    ),
    JobProgress: (
      <div className="stack">
        <UI.JobProgress label={msg("teksty_3_iz_6")} value={50} />
        <UI.JobProgress label={msg("foto")} value={0} state="queued" />
        <UI.JobProgress
          label={msg("ne_udalos_sozdat")}
          value={30}
          state="error"
        />
        <UI.JobProgress label={msg("provereno")} value={100} state="done" />
      </div>
    ),
    Sparkline: <UI.Sparkline values={data.trend} />,
    Metric: <UI.Metric label={msg("v_nalichii")} value={msg("248_sht")} />,
    FilterChip: (
      <UI.FilterChip active={checked} onClick={() => setChecked((v) => !v)}>
        {msg("trebuyut_vnimaniya_3")}
      </UI.FilterChip>
    ),
    PageHeader: (
      <UI.PageHeader
        level={2}
        title={msg("tovary")}
        subtitle={msg("odin_katalog_dlya_treh_ploschadok")}
      />
    ),
    Toolbar: (
      <UI.Toolbar>
        <UI.Button>{msg("filtry")}</UI.Button>
        <UI.Button>{msg("eksport")}</UI.Button>
      </UI.Toolbar>
    ),
    Separator: (
      <>
        <span>{msg("dannye")}</span>
        <UI.Separator />
        <span>{msg("deistviya")}</span>
      </>
    ),
    TokenSwatch: (
      <div className="swatches">
        {[
          "--accent",
          "--surface",
          "--text",
          "--warning",
          "--danger",
          "--wb",
          "--ozon",
          "--ym",
        ].map((token) => (
          <UI.TokenSwatch key={token} token={token} />
        ))}
      </div>
    ),
  };
  return (
    <div className="stack wide-gap">
      <div className="lab-personalization">
        <AccentPicker />
      </div>
      <section className="font-proof" aria-label={c.measured}>
        <span className="eyebrow">{c.measured}</span>
        <p data-testid="cyrillic-proof">{c.fontLine}</p>
        <small>{c.fontDescription}</small>
      </section>
      <div className="welcome">
        <div>
          <span className="eyebrow">SlimTeam / Foundation 01</span>
          <h2>{msg("menshe_shuma_bolshe_yasnosti")}</h2>
          <p>{msg("40_komponentov_dve_temy_odna_logika_raboty")}</p>
        </div>
      </div>
      <UI.Card title={msg("10_rabochih_scenariev")}>
        <div className="screen-links">
          {screens.map((s, i) => (
            <button key={s.id} onClick={() => navigate(s.id)}>
              <span className="screen-index">
                {String(i + 1).padStart(2, "0")}
              </span>
              <span>
                <strong>{s.title}</strong>
                <small>{s.subtitle}</small>
              </span>
              <ArrowRightIcon />
            </button>
          ))}
        </div>
      </UI.Card>
      <UI.Card title={msg("sostoyaniya_resursov")}>
        <UI.Select
          label={msg("sostoyanie_primera")}
          value={state}
          onChange={setState}
          options={[
            { value: "ready", label: msg("dannye_zagruzheny") },
            { value: "empty", label: msg("pusto") },
            { value: "loading", label: msg("zagruzka") },
            { value: "error", label: msg("oshibka") },
            { value: "restricted", label: msg("net_prav") },
            { value: "missing", label: msg("net_dannyh") },
          ]}
        />
        <div className="tab-body">
          {state === "loading" ? (
            <UI.Skeleton />
          ) : state === "ready" ? (
            <UI.Badge tone="success">
              {msg("dannye_zagruzheny_6_tovarov")}
            </UI.Badge>
          ) : (
            <UI.EmptyState
              title={
                {
                  empty: msg("nichego_ne_naideno"),
                  error: msg("ne_udalos_zagruzit"),
                  restricted: msg("net_dostupa"),
                  missing: msg("net_dannyh"),
                }[state]
              }
              reason={
                {
                  empty: msg("izmenite_filtry_ili_sozdaite_pervuyu_zapis"),
                  error: msg(
                    "stend_nedostupen_uzhe_zagruzhennye_dannye_ostayutsya_na_",
                  ),
                  restricted: msg(
                    "dlya_etogo_razdela_nuzhny_prava_rukovoditelya_zaprosite_",
                  ),
                  missing: msg(
                    "istochnik_esche_ne_podklyuchen_neizvestnoe_znachenie_ne_",
                  ),
                }[state] ?? ""
              }
              action={
                state === "error" ? (
                  <UI.Button onClick={() => setState("ready")}>
                    {msg("povtorit_v_makete")}
                  </UI.Button>
                ) : undefined
              }
            />
          )}
        </div>
      </UI.Card>
      <div className="component-grid">
        {componentNames.map((name, i) => (
          <UI.Card
            key={name}
            title={
              <>
                <span className="component-index">
                  {String(i + 1).padStart(2, "0")}
                </span>
                {name}
              </>
            }
            className={
              ["Grid", "Chart", "ActionPreview", "Kanban"].includes(name)
                ? "span-two"
                : ""
            }
          >
            <div className="component-sample">
              {["DataTable", "Grid", "Chart", "Kanban"].includes(name) ? (
                <DeferredSample name={name}>{samples[name]}</DeferredSample>
              ) : (
                samples[name]
              )}
            </div>
          </UI.Card>
        ))}
      </div>
      <Dialog
        open={dialog}
        onOpenChange={setDialog}
        title={msg("sohranit_predstavlenie")}
        description={msg(
          "dialog_poluchaet_fokus_i_vozvraschaet_ego_k_knopke_posle",
        )}
      >
        <UI.Input
          label={msg("nazvanie")}
          defaultValue={msg("tovary_bez_sebestoimosti")}
        />
        <UI.Button onClick={() => setDialog(false)}>{msg("gotovo")}</UI.Button>
      </Dialog>
      <Inspector
        open={inspector}
        onOpenChange={setInspector}
        title={msg("kedrovyi_grilyazh")}
      >
        <UI.ProductThumb name={msg("kedrovyi_grilyazh")} large />
        <UI.Metric label={msg("artikul")} value="ST-101" />
        <UI.Money value={490} />
      </Inspector>
      <CommandPalette
        open={command}
        onOpenChange={setCommand}
        items={screens.map((s) => ({
          id: s.id,
          label: s.title,
          group: msg("ekrany"),
          action: () => navigate(s.id),
        }))}
      />
    </div>
  );
}
function ArrowRightIcon() {
  return <span aria-hidden="true">↗</span>;
}
