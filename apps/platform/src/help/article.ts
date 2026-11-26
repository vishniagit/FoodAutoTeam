import { instructionShots } from "./shots";

export type ArticleSection = {
  heading: string;
  paragraphs?: string[];
  items?: string[];
  table?: { head: string[]; rows: string[][] };
};

export type Scenario = {
  id: string;
  title: string;
  steps: string[];
  shot?: { target: string; caption: string };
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
  faq: string;
  permissions: string;
};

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
  faq: string,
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
      href: item.href || `/${section}?tab=${item.id}`,
    })),
    sections: [],
  };
}

export function scenario(
  id: string,
  title: string,
  ...steps: string[]
): Scenario {
  return { id, title, steps, shot: instructionShots[id] };
}

export const sync =
  "[Настройки → Синхронизации](/settings?tab=synchronizations)";
export const glossary = "[Глоссарий](/settings?tab=guide#guide-glossary)";
export const parameters = (group: string) =>
  `[Настройки → Параметры → ${group}](/settings?tab=calculations)`;
export const attention =
  "[Настройки → Пороги внимания](/settings?tab=attention)";
export const calendar = "[Настройки → Календарь](/settings?tab=calendar)";
export const marketplaceSource = `Платформа показывает сохранённые данные площадок. Расписание и последнюю успешную загрузку смотрите в ${sync}. При ожидании лимита WB очередь показывает время следующей попытки по Москве.`;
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
export const settingsRights =
  "Руководитель меняет общие настройки в пределах выданного права. Менеджер маркетплейсов и дизайнер работают с личными настройками и доступными вкладками.";
export const noPeriod =
  "Если пусто, снимите лишние фильтры и проверьте период. Прочерк означает, что исходного значения нет. Причина доступна рядом с показателем, если экран её показывает.";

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
    item.faq,
    item.permissions,
    ...item.scenarios.flatMap((entry) => [entry.title, ...entry.steps]),
  ].join(" ");
}

export function helpAddress(section: string, tab?: string) {
  return `/help?section=${section}${tab ? `#${section}-${tab}` : ""}`;
}
