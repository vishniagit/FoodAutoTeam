export const layoutCopy = {
  chooseFile: "Выбрать файл",
  removeFile: "Убрать",
  dropFile: "Перетащите файл сюда или выберите на устройстве",
  fileSize: (bytes: number) =>
    bytes < 1024
      ? `${bytes} Б`
      : bytes < 1024 * 1024
        ? `${new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 }).format(bytes / 1024)} КБ`
        : `${new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 }).format(bytes / 1024 / 1024)} МБ`,
  moreTabs: (count: number) => `Ещё ${count}`,
  backToProducts: "Назад к товарам",
  data: "Данные",
  content: "Контент",
  economics: "Себестоимость",
  documents: "Документы",
  details: "Продажи и остатки",
  accept: "Принять",
  correct: "Исправить",
  ignore: "Игнорировать",
  emptyDefects: "Дефектов пока нет",
  emptyImports: "Импортов пока нет",
  emptyHistory: "История пока пуста",
  decision: "Решение по дефекту",
  correctHint:
    "Исправьте исходную строку в матрице и выберите файл заново. После проверки примите дефект.",
  reasonHint: "Укажите основание для этого дефекта (не менее 3 символов)",
} as const;
