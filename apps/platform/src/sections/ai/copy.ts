import { aiDisabled } from "../../i18n/terms";

const summaryOff = aiDisabled("Сводка дня");

export const ai = {
  ask: "Спросить ИИ",
  answer: "Ответ ИИ",
  answerHint: "Объяснение блока. Сверьте выводы с данными экрана.",
  answerPending: "ИИ ещё готовит ответ…",
  answerFailed: "ИИ не смог подготовить ответ",
  summaryDisabled: summaryOff.title,
  summaryDisabledImpact: "Новая сводка с выводами и первым шагом не формируется.",
  summaryHelp: "Как включить сводку дня",
  askAdmin: summaryOff.action,
  summary: "Сводка дня",
  refresh: "Обновить",
  empty: "нет данных: сводка ещё не подготовлена. Нажмите «Обновить».",
  anomalies: "Резкие скачки и падения",
  allAnomalies: "Все скачки и падения",
  why: "Почему?",
  open: "Открыть",
  observed: "Факт",
  expected: "Обычно",
  caveats: "Ограничения",
  steps: "Что можно сделать",
  clarify: "Задать уточнение",
  question: "Уточнение по этому блоку",
  task: "Создать задачу из рекомендации",
  article: "Подсказать статьи ИИ",
  articleReady:
    "Подсказки ИИ готовы. Проверьте статью через предпросмотр правила.",
  badge: "ИИ",
  price: "Рекомендация цены",
  calculatePrice: "Рассчитать рекомендуемую цену",
  calculatePriceHint: "Расчёт сам по себе не меняет цену на площадке.",
  apply: "Применить",
  applied: "Задача на изменение цены создана",
  priceHint:
    "Рекомендация требует проверки. «Применить» создаст задачу менеджеру.",
  actions: { raise: "Повысить", lower: "Снизить", keep: "Сохранить" } as Record<
    string,
    string
  >,
  metrics: {
    units: "Продажи, шт.",
    revenue: "Выручка",
    expense: "Расход",
    stock: "Остаток, шт.",
  } as Record<string, string>,
  providers: { wb: "WB", ozon: "Ozon", ym: "Яндекс Маркет" } as Record<
    string,
    string
  >,
  limit: "Месячный лимит",
  enabled: "Включено",
};
