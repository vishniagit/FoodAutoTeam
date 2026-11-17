const labels: Record<string, string> = {
  "finance.new_article": "Новая статья из подключённой таблицы",
  idea_committee_review: "Рассмотреть идею на комитете",
  idea_sku_request: "Завести товар для новой идеи",
  idea_supplier_search: "Найти поставщика для новой идеи",
  card_content: "Подготовить текст карточки",
  card_images: "Подготовить фото и инфографику",
  waiting: "Ожидает работы",
  in_progress: "В работе",
  dry_run_ok: "Проверка без публикации",
};
export function readable(value: string, fallback = "Рабочая задача") {
  if (labels[value]) return labels[value];
  const text = value.replace(/^S\d+\s*·\s*/, "");
  return /[a-z]+_[a-z_]+|\b[\da-f]{8}-[\da-f]{4}-[\da-f-]{20,}\b/i.test(text)
    ? fallback
    : text;
}
