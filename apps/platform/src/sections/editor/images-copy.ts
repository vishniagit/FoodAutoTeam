export type CardKind = "hero" | "features" | "lifestyle";

export const imagesCopy = {
  title: "Редактор",
  tab: "Новое изображение",
  subtitle: "Создайте картинку или измените фото товара с помощью ИИ.",
  homeSubtitle:
    "Создайте изображение для карточки с нуля, измените фото товара или сделайте варианты.",
  start: "Создать изображение",
  startHint: "Выберите товар — для него откроется панель генерации.",
  create: "Создать с нуля",
  edit: "Изменить фото",
  modeLabel: "Что сделать",
  product: "Товар для редактора",
  change: "Сменить товар",
  choose: "Выберите товар, чтобы увидеть историю и создать изображение.",
  prompt: "Что должно быть на изображении",
  promptHint:
    "Опишите фон, композицию и детали. Указывайте только подтверждённые свойства товара.",
  examples: "Примеры запросов",
  suggestions: [
    "Товар крупно на светлом фоне с мягкой тенью",
    "Покажи особенности товара в аккуратной инфографике",
    "Товар на кухонном столе в естественном дневном свете",
  ],
  kind: "Тип изображения",
  kinds: {
    hero: "Главное фото",
    features: "Преимущества",
    lifestyle: "В жизни",
  } satisfies Record<CardKind, string>,
  kindText: {
    hero: "Товар крупно на чистом фоне — первый слайд карточки.",
    features: "Товар и 3–4 подписи о составе и пользе — инфографика.",
    lifestyle: "Товар в сцене: кухня, перекус, спорт — настроение и сценарий.",
  } satisfies Record<CardKind, string>,
  kindPrompts: {
    hero: [
      "Товар крупно на светлом фоне с мягкой тенью",
      "Упаковка по центру на пастельном фоне, вокруг ингредиенты",
    ],
    features: [
      "Покажи особенности товара в аккуратной инфографике",
      "Три преимущества товара крупными иконками вокруг упаковки",
    ],
    lifestyle: [
      "Товар на кухонном столе в естественном дневном свете",
      "Перекус в офисе: товар рядом с ноутбуком и чашкой кофе",
    ],
  } satisfies Record<CardKind, readonly string[]>,
  logo: "Сохранить логотип",
  logoHint: "Для SLIM TEAM выберите исходное фото с настоящим логотипом.",
  source: "Исходное фото",
  sourceOptional: "Исходное фото · необязательно",
  sourceHint: "Выберите фото из библиотеки товара или загрузите своё.",
  sourceCreateHint:
    "Можно выбрать фото товара как образец — ИИ сохранит упаковку и цвета.",
  noSource: "Без исходного фото",
  upload: "Загрузить исходное фото",
  rights: "Права на исходное фото",
  rightsHint: "Укажите автора или основание использования изображения.",
  generate: "Создать изображение",
  retry: "Проверить снова",
  busy: "Отправляем задание…",
  waitRunning: "Дождитесь окончания текущей генерации",
  save: "Сохранить в товар",
  saveShort: "В товар",
  saved: "Сохранено в товар",
  savedShort: "Фото в карточке",
  photo: "Открыть в PhotoCraft",
  variant: "Сделать ещё вариант",
  repeat: "Повторить",
  repeatLong: "Повторить с изменениями",
  open: "Открыть",
  history: "Последние работы по товару",
  variants: "Варианты по товару",
  noVariants: "Вариантов пока нет — создайте первое изображение.",
  result: "Результат",
  cardImage: "Карточка",
  resultEmpty: "Здесь появится результат",
  resultEmptyHint: "Генерация занимает от 40 секунд до 6 минут.",
  settings: "Настройки",
  readonly:
    "Доступен только просмотр истории: нет права создавать изображения.",
  unavailable: "Нет данных о доступности генератора. Проверьте соединение.",
  error: "Не удалось выполнить действие. Повторите попытку.",
  refresh: "Обновить",
  selected: "Выбрать исходник: ",
  emptySource:
    "Нет данных: в библиотеке товара пока нет фото. Загрузите исходное фото.",
  previous: "Предыдущие фото",
  next: "Следующие фото",
  // E26 workspace without a product
  pickerTitle: "Выберите товар",
  pickerSearch: "Название или артикул",
  filters: "Фильтр товаров",
  filterAll: "Все",
  filterWithout: "Без изображений",
  filterRecent: "Недавно изменённые",
  category: "Категория",
  allCategories: "Все категории",
  more: "Показать ещё",
  noProducts: "Товары не найдены",
  resetFilters: "Сбросить фильтры",
  needs: "Нет изображений",
  inProduct: (n: number) => `Фото в карточке: ${n}`,
  generated: "Генерация",
  noGeneration: "Ещё не создавали с ИИ",
  recentTitle: "Последние изображения",
  recentEmpty: "Изображения ещё не создавали.",
  recentAction: "Выбрать товар",
  status: {
    queued: "В очереди",
    running: "В работе",
    done: "Готово",
    failed: "Ошибка",
  },
  templatesTitle: "Шаблоны",
  templatesHint: "Выберите тип и пример запроса, затем товар.",
  templateChosen: "Шаблон",
  templateClear: "Сбросить шаблон",
  queueTitle: "Очередь генерации",
  queuePosition: (n: number) => `${n}-й в очереди`,
  queueWait: "Ждёт своей очереди: генератор создаёт одно изображение за раз.",
  openProduct: (name: string) => `Открыть товар ${name}`,
  openJob: (name: string) => `Открыть изображение: ${name}`,
  noName: "Товар",
} as const;

export function imagesHref(
  sku = "",
  extra: { kind?: string; prompt?: string; job?: string } = {},
) {
  const params = new URLSearchParams({ mode: "images" });
  if (sku) params.set("sku", sku);
  for (const [key, value] of Object.entries(extra))
    if (value) params.set(key, value);
  return `/editor?${params}`;
}
