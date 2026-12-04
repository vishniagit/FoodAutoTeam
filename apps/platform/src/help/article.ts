import { parameterGroups } from "./articles/parameter-groups";
import { canonicalSectionAddress, platformGuideAddress } from "../experience/section-routing";
import { instructionShot } from "./shots";
import { shotManifest, type ShotSize } from "./shot-manifest";

export type ArticleSection = {
  heading: string;
  paragraphs?: string[];
  items?: string[];
  table?: { head: string[]; rows: string[][] };
};

/** One question and its answer in «Частые вопросы». */
export type Faq = { q: string; a: string };

/**
 * A picture for a scenario step or a topic. `id` is the file name in
 * `apps/platform/public/help/<id>.webp`; `step` is the 1-based step it
 * illustrates (omitted: the picture follows the whole scenario).
 */
export type Shot = {
  id: string;
  target: string;
  caption: string;
  step?: number;
  /** For the screenshot script only: how to find the element (test id, role and name). Not shown. */
  hint?: string;
  /** Working screen for a frame taken after navigating away from its topic. */
  href?: string;
  /** Also shoot at phone width 390. */
  mobile?: boolean;
};

export type Scenario = {
  id: string;
  title: string;
  steps: string[];
  /** What the person sees when the scenario is done, and how to check it. */
  result?: string;
  /** Legacy single picture named after the scenario id. */
  shot?: { target: string; caption: string };
  shots?: Shot[];
};

/** Optional parts of a topic beyond the fixed nine. */
export type TopicExtra = {
  /** A worked example with real-looking numbers. */
  example?: string;
  /** «Частые ошибки»: what people get wrong on this tab. */
  mistakes?: string[];
  /** Overview picture of the tab. */
  overview?: Shot;
};

export type Topic = {
  id: string;
  title: string;
  href: string;
  audience: string;
  source: string;
  fields: readonly (readonly [string, string])[];
  scenarios: Scenario[];
  settings: string;
  faq: string | readonly Faq[];
  permissions: string;
} & TopicExtra;

export type Article = {
  title: string;
  lead: string;
  topics?: Topic[];
  sections: ArticleSection[];
};

export function topic(
  id: string,
  title: string,
  audience: string,
  source: string,
  fields: Topic["fields"],
  scenarios: Scenario[],
  settings: string,
  faq: Topic["faq"],
  permissions: string,
  href?: string,
): Topic {
  return {
    id,
    title,
    audience,
    source,
    fields,
    scenarios,
    settings,
    faq,
    permissions,
    href: href ?? "",
  };
}

export function article(
  section: string,
  title: string,
  lead: string,
  topics: Topic[],
): Article {
  return {
    title,
    lead,
    topics: topics.map((item) => ({
      ...item,
      href: item.href || (section === "settings" ? canonicalSectionAddress(`/settings?tab=${item.id}`) : null) || `/${section}?tab=${item.id}`,
      overview: item.overview ?? {
        id: `${section}-${item.id}-overview`,
        target: item.title,
        caption: item.title,
      },
    })),
    sections: [],
  };
}

export function scenario(
  id: string,
  title: string,
  ...steps: string[]
): Scenario {
  const picture = instructionShot(id);
  return { id, title, steps, ...(picture && { shot: picture, shots: [picture] }) };
}

/** Adds the result line (and pictures) to a scenario. */
export function done(
  value: Scenario,
  result: string,
  shots?: Shot[],
): Scenario {
  if (!shots) return { ...value, result };
  const previous = scenarioPictures(value).filter(
    (picture) => !shots.some((entry) => entry.id === picture.id),
  );
  return { ...value, result, shots: [...shots, ...previous] };
}

/** Adds an example, common mistakes or an overview picture to a topic. */
export function extra(value: Topic, more: TopicExtra): Topic {
  return { ...value, ...more, overview: more.overview ?? value.overview };
}

export const faq = (...items: [string, string][]): Faq[] =>
  items.map(([q, a]) => ({ q, a }));

export function faqText(value: Topic["faq"]) {
  return typeof value === "string"
    ? [value]
    : value.flatMap((item) => [item.q, item.a]);
}

export const sync =
  "[Настройки → Расписание загрузок](/settings?tab=synchronizations)";
export const glossary = `[Глоссарий](${platformGuideAddress}#guide-glossary)`;
const parameterGroupNames: Record<string, string> = {
  "ABC/XYZ": parameterGroups.abc[0],
  "Реклама и биддер": parameterGroups.ads[0],
};
export const parameters = (group: string, key?: string) =>
  `[Настройки → Параметры расчётов → ${parameterGroupNames[group] ?? group}](/settings?tab=calculations${key ? `&parameter=${key}` : ""})`;
export const attention =
  "[Настройки → Пороги внимания](/settings?tab=attention)";
export const calendar = "[Настройки → Рабочий календарь](/settings?tab=calendar)";
export const readOnly =
  "Руководитель, менеджер маркетплейсов и дизайнер видят доступные записи в пределах своих товаров и прав.";
export const salesRights =
  "Руководитель и менеджер маркетплейсов видят данные своих кабинетов. Дизайнеру без права просмотра продаж вкладка недоступна.";
export const financeRights =
  "Из трёх основных ролей вкладка доступна руководителю. Права на финансовые данные выдаются отдельно.";
export const catalogRights =
  "Руководитель может изменить каталог. Менеджер маркетплейсов и дизайнер по умолчанию могут его читать.";
export const taskRights =
  "Руководитель, менеджер маркетплейсов и дизайнер работают с доступными задачами. Состав видимых задач зависит от участия и выданных прав.";
export const teamRights =
  "Все три роли видят доступные сведения команды. Руководитель управляет командой. Для отдельных записей могут действовать свои права.";

export function articleText(value: Article) {
  return [
    value.title,
    value.lead,
    ...(value.topics ?? []).map(topicText),
    ...value.sections.flatMap((section) => [
      section.heading,
      ...(section.paragraphs ?? []),
      ...(section.items ?? []),
      ...(section.table?.head ?? []),
      ...(section.table?.rows.flat() ?? []),
    ]),
  ].join(" ");
}

export function topicText(item: Topic) {
  return [
    item.title,
    item.audience,
    item.source,
    ...item.fields.flat(),
    item.settings,
    ...faqText(item.faq),
    item.permissions,
    item.example ?? "",
    ...(item.mistakes ?? []),
    ...item.scenarios.flatMap((entry) => [
      entry.title,
      ...entry.steps,
      entry.result ?? "",
    ]),
  ].join(" ");
}

export function helpAddress(section: string, tab?: string) {
  return `/help?section=${section}${tab ? `#${section}-${tab}` : ""}`;
}

export function scenarioPictures(value: Scenario): readonly Shot[] {
  return value.shots ?? (value.shot ? [{ id: value.id, ...value.shot }] : []);
}

export function pictureSize(id: string): ShotSize | undefined {
  return Object.hasOwn(shotManifest, id) ? shotManifest[id] : undefined;
}

export function pictureGroups(value: Scenario) {
  const pictures = scenarioPictures(value).filter(({ id }) => pictureSize(id));
  return {
    steps: value.steps.map((_, index) =>
      pictures.filter(({ step }) => step === index + 1),
    ),
    after: pictures.filter(({ step }) => step === undefined),
  };
}
