import { terms } from "./terms";

export const quickInput = {
  procurement: "Параметры закупок",
  missingParameters: "Без параметров",
  missingCosts: "Без себестоимости",
  parameterTemplate: "Скачать шаблон для товаров без параметров",
  costTemplate: "Скачать шаблон для товаров без себестоимости",
  importParameters: "Загрузить параметры из Excel",
  importCosts: "Загрузить себестоимость из Excel",
  bulkParameters: "Задать для выбранных…",
  bulkCosts: "Заполнить себестоимость пачкой",
  supplierDefaults: "Применить условия поставщика к его товарам без параметров",
  supplier: "Поставщик",
  category: "Категория",
  allSuppliers: "Все поставщики",
  allCategories: "Все категории",
  unassigned: "Без поставщика",
  selectAll: "Выбрать все отфильтрованные",
  selectProduct: (name: string) => `Выбрать товар ${name}`,
  selected: (count: number) =>
    `Выбрано товаров: ${count.toLocaleString("ru-RU")}`,
  selectedHint:
    "Укажите только те поля, которые хотите изменить. Пустые поля сохранят прежние значения.",
  defaultsHint:
    "Применяются срок, минимальная партия и кратность из карточки поставщика. Заполненные значения сохранятся.",
  keep: "Сохранить прежнего поставщика",
  preview: "Предпросмотр изменений",
  previewAction: "Проверить изменения",
  apply: "Сохранить параметры",
  cancel: "Отмена",
  back: "Изменить значения",
  reload: "Обновить список",
  none: "Нет данных",
  noChanges:
    "Изменений нет. У товаров уже указаны эти значения или нет свободных полей для условий поставщика.",
  empty:
    "Нет товаров по этим фильтрам. Чтобы увидеть другие товары, измените фильтры или сбросьте поиск.",
  changed: (count: number) =>
    `Изменится товаров: ${count.toLocaleString("ru-RU")}`,
  overwritten: (count: number) =>
    `Из них с перезаписью значений: ${count.toLocaleString("ru-RU")}`,
  saved: (count: number) =>
    `Параметры сохранены для товаров: ${count.toLocaleString("ru-RU")}`,
  product: "Товар",
  actions: "Действия",
  before: "Было",
  after: "Станет",
  field: "Параметр",
  procurementMapping:
    "Сопоставьте код товара или штрихкод и хотя бы один параметр закупки.",
  procurementFile:
    "Укажите код товара или штрихкод, поставщика по названию или ИНН и параметры закупки. Пустые поля сохранят прежние значения.",
  retryImport: "Повторить предпросмотр",
  returnParameters: "Вернуться в параметры закупок",
  fields: {
    supplier_id: "Поставщик",
    lead_days: "Срок поставки, дней",
    moq: "Минимальная партия, шт.",
    pack_units: terms.orderMultiple.label,
  },
} as const;
