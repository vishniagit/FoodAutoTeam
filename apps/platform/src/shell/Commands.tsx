import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import { api } from "../api/client";
import { Dialog } from "../ui/overlays";
import { shell as s } from "../i18n/shell";
import { copy3 } from "../i18n/iteration3";
import { result, type Me, type Prefs, type SearchItem } from "./model";

export function Commands({
  open,
  close,
  sections,
  go,
  select,
  update,
  create,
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
  useEffect(() => {
    const timer = setTimeout(() => setTerm(text.trim()), 180);
    return () => clearTimeout(timer);
  }, [text]);
  const search = useQuery({
    queryKey: ["platform", "search", term],
    enabled: open && !!term,
    queryFn: () =>
      result(api.GET("/v3/search", { params: { query: { q: term } } })),
  });
  const commands = [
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
    ...Object.entries(copy3.accents).map(([accent, label]) => ({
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
  ].filter((item) =>
    item.label.toLocaleLowerCase("ru").includes(text.toLocaleLowerCase("ru")),
  );
  return (
    <Dialog
      open={open}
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
            !commands.length &&
            !search.data?.items.length && <p>{s.noResults}</p>}
          {(["product", "task", "table", "report", "knowledge"] as const).map((kind) => (
            <Command.Group key={kind} heading={s.groups[kind]}>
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
                    {item.title}
                    {item.subtitle && <small>{item.subtitle}</small>}
                  </Command.Item>
                ))}
            </Command.Group>
          ))}
          <Command.Group heading={s.commands}>
            {commands.map((item) => (
              <Command.Item
                key={item.id}
                value={item.id}
                onSelect={() => {
                  item.action();
                  close();
                }}
              >
                {item.label}
              </Command.Item>
            ))}
          </Command.Group>
        </Command.List>
      </Command>
    </Dialog>
  );
}
