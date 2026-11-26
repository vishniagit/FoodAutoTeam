export const matrixFormatCopy = {
  instructions: "Укажите заголовок для выгрузки и дополнительные названия для загрузки. Каждый синоним вводите с новой строки.",
  sheet: "Лист",
  sheetName: "Имя листа в XLSX",
  column: "Колонка",
  statuses: "Слова для статусов",
  selected: "Отмечать при загрузке",
  exportWord: (label: string) => `${label} · в выгрузке`,
  aliases: (label: string) => `${label} · синонимы при загрузке`,
  sheets: { main: "Матрица", recipes: "Комплектация", offers: "Карточки SlimTeam" },
  headers: {
    main: {
      code: "Код товара", name: "Название товара", kind: "Комплектация", status: "Статус",
      wb_article: "Артикул продавца WB", wb_sku: "SKU WB",
      ozon_article: "Артикул продавца Ozon", ozon_sku: "SKU Ozon",
      ean: "Штрихкод", ff_code: "Код фулфилмента", sku_id: "Внутренний ID",
    },
    recipes: { code: "Код товара", wb_article: "Артикул WB", ozon_article: "Артикул Ozon", status: "Статус" },
    offers: { id: "ID карточки платформы", provider: "Площадка", sku_id: "Внутренний ID", external_sku: "SKU площадки" },
  },
  status: { active: "Активен", paused: "Пауза", archived: "Архив", draft: "Черновик" },
  groups: {
    code_differs: "Коды", data_differs: "Названия и штрихкоды", card_link: "Связи с площадками",
    missing_sku: "Создание товаров", composition_differs: "Комплектация", status_differs: "Статусы",
  },
  headerMatches: "Распознанные синонимы колонок",
};
