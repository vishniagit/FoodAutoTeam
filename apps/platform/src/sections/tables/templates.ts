import type { components } from "../../api/schema";
type Definition = components["schemas"]["ColumnCreate"];
export const columnTemplates = [
  {
    id: "classify",
    title: "Классифицировать по списку",
    instruction: "Верни ровно один класс из списка",
  },
  {
    id: "extract",
    title: "Извлечь значение",
    instruction: "Извлеки указанное значение, без пояснений",
  },
  {
    id: "sentiment",
    title: "Тональность",
    instruction: "Определи тональность: позитивная, нейтральная или негативная",
  },
  {
    id: "expense",
    title: "Статья расхода",
    instruction: "Предложи статью расхода из указанного списка",
  },
  {
    id: "summary",
    title: "Кратко",
    instruction: "Кратко изложи смысл в одном предложении",
  },
];
export function templateConfig(
  id: string,
  source: string,
  instruction = "",
  example = "",
  auto_accept = false,
) {
  const template = columnTemplates.find((v) => v.id === id);
  if (!template || !/^[a-zA-Z][a-zA-Z0-9_]*$/.test(source)) return null;
  return {
    template: id,
    template_source: source,
    template_instruction: instruction,
    prompt: `${template.instruction}. ${instruction.trim()}\nИсходные данные: {${source}}`,
    example,
    auto_accept,
    result_type: "text",
  };
}
const col = (
  key: string,
  title: string,
  type: Definition["type"] = "text",
  config = {},
): Definition => ({
  key,
  title,
  type,
  config,
  position: 0,
  width: 160,
  hidden: false,
});
export const tableTemplates = [
  {
    id: "cost",
    title: "Себестоимость",
    columns: [
      col("sku", "Код SKU"),
      col("purchase", "Себестоимость с фантиком", "money"),
      col("delivery", "Доставка до ФФ", "money"),
      col("packaging", "ФФ-упаковка", "money"),
      col("confirmed", "Подтверждено", "checkbox"),
    ],
  },
  {
    id: "expenses",
    title: "Расходы на разбор",
    columns: [
      col("day", "Дата", "date"),
      col("note", "Описание"),
      col("amount", "Сумма", "money"),
      col(
        "category",
        "Статья расхода",
        "ai",
        templateConfig(
          "expense",
          "note",
          "Аренда, логистика, упаковка, прочее",
        )!,
      ),
    ],
  },
  {
    id: "reviews",
    title: "Анализ отзывов",
    columns: [
      col("sku", "Код SKU"),
      col("text", "Отзыв"),
      col("rating", "Оценка", "number"),
      col(
        "sentiment",
        "Тональность",
        "ai",
        templateConfig("sentiment", "text")!,
      ),
      col("summary", "Кратко", "ai", templateConfig("summary", "text")!),
    ],
  },
  {
    id: "assortment",
    title: "Ассортимент",
    columns: [
      col("sku", "Код SKU"),
      col("name", "Название"),
      col("category", "Категория"),
      col("status", "Статус"),
      col("summary", "Кратко", "ai", templateConfig("summary", "name")!),
    ],
  },
];
