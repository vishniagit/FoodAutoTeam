import { x14 } from "../i18n/x14";
import { imagesCopy, imagesHref } from "../sections/editor/images-copy";
import { NavIcon } from "../ui/NavIcon";
import { commandQuestion } from "../sections/ai-data/model";
import { a9 } from "../i18n/a9";
import { p12 } from "../i18n/p12";
import { safeAccents } from "../ui/safe-accents";
import { helpCommands } from "../help/Help";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import { api } from "../api/client";
import { Dialog } from "../ui/overlays";
import { shell as s } from "../i18n/shell";
import { copy3 } from "../i18n/iteration3";
import { result, type Me, type Prefs, type SearchItem } from "./model";
import QuickCreate, { quickTitles, type QuickKind } from "./QuickCreate";
import { t as p18 } from "../sections/settings/p18-copy";

export function Commands({
  open,
  close,
  sections,
  go,
  select,
  update,
  create,
  me,
}: {
  open: boolean;
  close: () => void;
  sections: string[];
  go: (path: string) => void;
  select: (item: SearchItem) => void;
  update: (patch: Partial<Prefs>) => void;
  create?: () => void;
  me: Me;
}) {
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [quick, setQuick] = useState<QuickKind>();
  useEffect(() => {
    const timer = setTimeout(() => setTerm(text.trim()), 180);
    return () => clearTimeout(timer);
  }, [text]);
  const search = useQuery({
    queryKey: ["platform", "search", term],
    enabled: open && !!term && !commandQuestion(term),
    queryFn: () =>
      result(api.GET("/v3/search", { params: { query: { q: term } } })),
  });
  const question = commandQuestion(text);
  const commands = [...helpCommands(sections, me, go, text), ...[
    ...(sections.includes("settings") && me.permissions.includes("site.read")
      ? [{ id: "shop-settings", label: p12.settingsTabs.site, action: () => go("/settings?tab=site") }]
      : []),
    ...(["catalog.write", "finance.write", "procurement.write", "tables.write"].some((p) => me.permissions.includes(p)) ? [{ id: "import-data", label: x14.title, action: () => go("/settings?tab=import") }] : []),
    ...(sections.includes("editor")
      ? [
          {
            id: "editor-images",
            label: imagesCopy.title,
            action: () => go(imagesHref()),
          },
        ]
      : []),
    ...sections.map((id) => ({
      id,
      label: `${s.go} ${s.sections[id as keyof typeof s.sections]}`,
      action: () => go(`/${id}`),
    })),
    ...Object.entries(s.themes).map(([theme, label]) => ({
      id: `theme-${theme}`,
      label: `${s.theme}: ${label}`,
      action: () => update({ theme: theme as Prefs["theme"] }),
    })),
    ...Object.entries(copy3.accents)
      .filter(([id]) => safeAccents.has(id))
      .map(([accent, label]) => ({
        id: `accent-${accent}`,
        label: `${copy3.accent}: ${label}`,
        action: () => update({ accent: accent as Prefs["accent"] }),
      })),
    ...Object.entries(copy3.densities).map(([density, label]) => ({
      id: `density-${density}`,
      label: `${copy3.density}: ${label}`,
      action: () => update({ density: density as Prefs["density"] }),
    })),
    ...(create ? [{ id: "create", label: s.createTask, action: create }] : []),
    ...(
      [
        ["product", "catalog.write"],
        ["idea", "ideas.write"],
        ["expense", "finance.write"],
      ] as const
    )
      .filter(([, permission]) => me.permissions.includes(permission))
      .map(([kind]) => ({
        id: `create-${kind}`,
        label: quickTitles[kind],
        action: () => setQuick(kind),
      })),
  ].filter((item) =>
    item.label.toLocaleLowerCase("ru").includes(text.toLocaleLowerCase("ru")),
  )];
  return (
    <>
      <Dialog
        open={open && !quick}
        onOpenChange={(value) => {
          if (!value) close();
        }}
        title={s.search}
        description={s.searchHint}
      >
        <Command shouldFilter={false} label={s.search}>
          <div className="command-search">
            <Command.Input
              value={text}
              onValueChange={setText}
              aria-label={s.search}
              placeholder={s.searchPlaceholder}
              autoFocus
            />
          </div>
          <Command.List>
            {search.isFetching && <p role="status">{s.searching}</p>}
            {search.isError && <p role="alert">{s.networkError}</p>}
            {!search.isFetching &&
              !question &&
              !commands.length &&
              !search.data?.items.length && <p>{s.noResults}</p>}
            {(
              [
                "product",
                "task",
                "table",
                "report",
                "knowledge",
                "supplier",
                "purchase_order",
              ] as const
            ).map((kind) => (
              <Command.Group
                key={kind}
                heading={
                  kind === "supplier" || kind === "purchase_order"
                    ? p18[kind]
                    : s.groups[kind]
                }
              >
                {search.data?.items
                  .filter((item) => item.kind === kind)
                  .map((item) => (
                    <Command.Item
                      key={`${kind}:${item.id}`}
                      value={`${kind}:${item.id}`}
                      onSelect={() => {
                        select(item);
                        close();
                      }}
                    >
                      <NavIcon
                        id={
                          kind === "product"
                            ? "products"
                            : kind === "task"
                              ? "tasks"
                              : kind === "table"
                                ? "tables"
                                : kind === "report"
                                  ? "reports"
                                  : "team"
                        }
                      />
                      {item.title}
                      {item.subtitle && <small>{item.subtitle}</small>}
                    </Command.Item>
                  ))}
              </Command.Group>
            ))}
            <Command.Group heading={s.commands}>
              {me.permissions.includes("reports.read") && question && (
                <Command.Item
                  value="ask-data"
                  onSelect={() => {
                    go(
                      `/reports?tab=builder&ask=${encodeURIComponent(question)}`,
                    );
                    close();
                  }}
                >
                  {a9.ask}: {question}
                </Command.Item>
              )}
              {commands.map((item) => (
                <Command.Item
                  key={item.id}
                  value={item.id}
                  onSelect={() => {
                    item.action();
                    if (!item.id.startsWith("create-")) close();
                  }}
                >
                  {sections.includes(item.id) && <NavIcon id={item.id} />}
                  {item.label}
                </Command.Item>
              ))}
            </Command.Group>
          </Command.List>
        </Command>
      </Dialog>
      <Dialog
        open={!!quick}
        onOpenChange={(value) => {
          if (!value) setQuick(undefined);
        }}
        title={quick ? quickTitles[quick] : p18.create}
        description={p18.quickHint}
      >
        {quick && (
          <QuickCreate
            key={quick}
            kind={quick}
            select={select}
            go={go}
            done={() => {
              setQuick(undefined);
              close();
            }}
          />
        )}
      </Dialog>
    </>
  );
}
