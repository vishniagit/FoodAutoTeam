import type {PageDefinition} from '../model';

export const salesPages:PageDefinition[]=[
  {href:'/sales/b2b/orders',label:'Заказы B2B',anyPermissions:['crm.read','finance.read'],order:22.1,workspace:'sales',group:'wholesale',menuOrder:2,
   guide:{purpose:'Товарные заказы клиентов, частичные отгрузки, оплаты и повторные заказы.',steps:['Создайте заказ по сделке и согласованным ценам','Свяжите фактические отгрузки и поступления','Сверьте задолженность и оформите повторный заказ']},knowledge:{code:'guide-sales',section:'b2b'}},
  {href:'/sales/actions',label:'Решения по продажам',permission:'sales.read',order:34.1,workspace:'sales',group:'overview',menuOrder:4,
   guide:{purpose:'Решения по предложениям, исходные показатели и наблюдаемый результат.',steps:['Выберите завершённый период и предложение','Запишите решение и подтвердите фактическое выполнение','Сравните одинаковые периоды и сохраните оценку']},knowledge:{code:'guide-sales',section:'decisions'}},
  {
    href:'/sales/yandex', label:'Яндекс Маркет', permission:'marketplace_reports.read', order:45.5,redirectTo:'/sales?provider=ym',
    workspace:'sales', group:'overview',
    guide:{purpose:'Данные магазинов FBS/FBY: каталог, заказы, цены, запасы и проверка полноты отчётов.',steps:['Проверьте время загрузки и период','Сверьте FBS и FBY, резервы и отсутствующие цены','Откройте исходные отчёты и сопоставление товаров']},
    knowledge:{code:'guide-sales',section:'analytics'}
  },
  {
    "href": "/sales",
    "label": "Продажи",
    "permission": "marketplace_reports.read",
    "order": 8,
    "workspace": "sales",
    "group": "overview",
    "menuOrder": 0,
    "guide": {
      "purpose": "Результаты площадок и причины изменения выручки.",
      "steps": [
        "Выберите период",
        "Сравните площадки и отклонения",
        "Откройте товары с ростом или падением"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "summary"
    }
  },
  {
    "href": "/sales/b2b",
    "label": "Запуски B2B",
    "permission": "crm.read",
    "order": 22,
    "workspace": "sales",
    "group": "wholesale",
    "menuOrder": 1,
    "guide": {
      "purpose": "Путь товара от образца клиенту до подтверждённого повторного заказа.",
      "steps": [
        "Свяжите товар и сделку",
        "Запишите основание результата текущего этапа",
        "Назначьте следующий шаг и проверьте историю"
      ],
      "root": "/sales"
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "b2b"
    }
  },
  {
    "href": "/sales/signals",
    "label": "Сигналы продаж",
    "permission": "sales.read",
    "order": 34,
    "workspace": "sales",
    "group": "overview",
    "menuOrder": 3,
    "guide": {
      "purpose": "Падения продаж, дефицит и неравномерные остатки.",
      "steps": [
        "Посмотрите сигналы по категориям",
        "Проверьте причины по товару",
        "Перейдите к задаче или пополнению"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "summary"
    }
  },
  {
    "href": "/sales/prices",
    "label": "Цены",
    "permission": "sales.read",
    "order": 35,
    "workspace": "sales",
    "group": "pricing",
    "menuOrder": 0,
    "objectHref": "/sales/prices",
    "tabOrder": 0,
    "objectLabel": "Цены",
    "objectOrder": 0,
    "guide": {
      "purpose": "Фактические цены продаж и текущие условия площадок.",
      "steps": [
        "Найдите товар и площадку",
        "Сравните текущую и фактическую цену",
        "Проверьте результат в расчёте цены"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "prices"
    }
  },
  {
    "href": "/sales/prices/competition",
    "label": "Конкуренты и цены",
    "permission": "sales.read",
    "order": 35.5,
    "workspace": "sales",
    "group": "pricing",
    "objectHref": "/sales/prices",
    "tabOrder": 1,
    "guide": {"purpose": "Сравните цены и ориентиры на WB, Ozon и Яндекс Маркете.", "steps": ["Выберите товар и площадку", "Проверьте источник и свежесть цены", "Сравните упаковки и допустимую цену"]},
    "knowledge": {"code": "guide-sales", "section": "prices"}
  },
  {
    "href": "/sales/prices/index",
    "label": "Индекс Ozon",
    "permission": "sales.read",
    "order": 36,
    "workspace": "sales",
    "group": "pricing",
    "objectHref": "/sales/prices",
    "tabOrder": 3,
    "guide": {
      "purpose": "Предложения с невыгодным индексом цены.",
      "steps": [
        "Посмотрите предложения с отклонением",
        "Проверьте условия товара",
        "Оцените изменение в предпросмотре цены"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "prices"
    }
  },
  {
    "href": "/sales/prices/preview",
    "label": "Изменение цены",
    "permission": "sales.read",
    "order": 37,
    "workspace": "sales",
    "group": "pricing",
    "objectHref": "/sales/prices",
    "tabOrder": 2,
    "guide": {
      "purpose": "Расчёт варианта при прежнем объёме продаж. Цены на площадках автоматически не меняются.",
      "steps": [
        "Выберите товар и целую цену от 1 до 1 000 000 ₽",
        "Сравните выплату и прибыль; без себестоимости прибыль неизвестна",
        "Передайте вариант задачей; при неизвестном ответе сначала проверьте очередь"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "prices"
    }
  },
  {
    "href": "/sales/prices/promos",
    "label": "Акции",
    "permission": "sales.read",
    "order": 38,
    "workspace": "sales",
    "group": "pricing",
    "objectHref": "/sales/prices",
    "tabOrder": 4,
    "guide": {
      "purpose": "Загруженные календари WB и Ozon и участие товаров; просмотр не включает товар в акцию.",
      "steps": [
        "Выберите текущую или будущую акцию",
        "Проверьте условия, участников и даты",
        "Сверьте экономику; участие меняется отдельно в кабинете"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "prices"
    }
  },
  {
    "href": "/sales/reviews",
    "label": "Отзывы",
    "permission": "reviews.read",
    "order": 39,
    "workspace": "sales",
    "group": "customers",
    "menuOrder": 0,
    "objectHref": "/sales/reviews",
    "tabOrder": 0,
    "objectLabel": "Отзывы и вопросы",
    "objectOrder": 2,
    "guide": {
      "purpose": "Оценки покупателей и вопросы, требующие ответа.",
      "steps": [
        "Выберите площадку и фильтр",
        "Прочитайте отзыв и контекст товара",
        "Подготовьте ответ или задачу"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "reviews"
    }
  },
  {
    "href": "/sales/reviews/drafts",
    "label": "Черновики ответов",
    "permission": "reviews.read",
    "order": 40,
    "workspace": "sales",
    "group": "customers",
    "objectHref": "/sales/reviews",
    "tabOrder": 2,
    "guide": {
      "purpose": "Редактор готовит текст; сайт сам не отправляет ответ покупателю.",
      "steps": [
        "Сверьте отзыв, товар и шаблон, сохраните черновик",
        "Скопируйте ответ и отправьте его в кабинете площадки",
        "Только после отправки подтвердите «Ответ отправлен»"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "reviews"
    }
  },
  {
    "href": "/sales/reviews/questions",
    "label": "Вопросы покупателей",
    "permission": "reviews.read",
    "order": 41,
    "workspace": "sales",
    "group": "customers",
    "objectHref": "/sales/reviews",
    "tabOrder": 1,
    "guide": {
      "purpose": "Вопросы о товарах и подготовка ответов.",
      "steps": [
        "Найдите вопрос без ответа",
        "Сверьте информацию с карточкой",
        "Подготовьте корректный ответ"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "reviews"
    }
  },
  {
    "href": "/sales/reviews/templates",
    "label": "Шаблоны ответов",
    "permission": "reviews.read",
    "order": 42,
    "workspace": "sales",
    "group": "customers",
    "objectHref": "/sales/reviews",
    "tabOrder": 3,
    "guide": {
      "purpose": "Повторно используемые ответы покупателям.",
      "steps": [
        "Выберите тему ответа",
        "Проверьте текст и актуальность",
        "Сохраните шаблон для дальнейшей работы"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "reviews"
    }
  },
  {
    "href": "/sales/reviews/insights",
    "label": "Аналитика отзывов",
    "permission": "reviews.read",
    "order": 43,
    "workspace": "sales",
    "group": "customers",
    "objectHref": "/sales/reviews",
    "tabOrder": 4,
    "guide": {
      "purpose": "Повторяющиеся замечания и ожидания покупателей.",
      "steps": [
        "Посмотрите частые темы",
        "Проверьте затронутые товары",
        "Выберите улучшение карточки или продукта"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "reviews"
    }
  },
  {
    "href": "/sales/ads",
    "label": "Реклама",
    "permission": "sales.read",
    "order": 44,
    "workspace": "sales",
    "group": "pricing",
    "menuOrder": 1,
    "guide": {
      "purpose": "Расходы кампаний и их связь с продажами.",
      "steps": [
        "Сравните расходы и результат",
        "Посмотрите товары и кампании",
        "Проверьте отклонения перед изменениями"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "ads"
    }
  },
  {
    "href": "/sales/report",
    "label": "Отчёт о продажах",
    "permission": "marketplace_reports.read",
    "order": 45,
    "workspace": "sales",
    "group": "analytics",
    "menuOrder": 0,
    "guide": {
      "purpose": "Продажи и возвраты WB, Ozon и Яндекс Маркета за период до 31 дня. Это выручка, не прибыль или банковское поступление.",
      "steps": [
        "Выберите даты и площадку; они сохраняются в адресе",
        "Сверьте итоги с днями и товарами, скачайте CSV",
        "При ошибке повторите чтение; для длинного периода выберите до 31 дня"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "analytics"
    }
  },
  {
    "href": "/sales/focus",
    "label": "Главное за неделю",
    "permission": "sales.read",
    "order": 46,
    "workspace": "sales",
    "group": "overview",
    "menuOrder": 1,
    "guide": {
      "purpose": "Что требует внимания в продажах и запасе — коротко, со ссылками на подробные экраны.",
      "steps": [
        "Начните с карточек, выделенных красным",
        "Откройте товар из списка",
        "Перейдите на подробный экран по ссылке"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "summary"
    }
  },
  {
    "href": "/sales/month",
    "label": "Прогноз месяца",
    "permission": "marketplace_reports.read",
    "order": 47,
    "workspace": "sales",
    "group": "overview",
    "menuOrder": 2,
    "guide": {
      "purpose": "Сколько уже продали в этом месяце и сколько выйдет к концу — в сравнении с прошлым месяцем.",
      "steps": [
        "Сравните с теми же днями прошлого месяца",
        "Посмотрите прогноз по площадкам",
        "Откройте товары, которые отстают больше всего"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "summary"
    }
  },
  {
    "href": "/sales/trends",
    "label": "Динамика продаж",
    "permission": "sales.read",
    "order": 48,
    "workspace": "sales",
    "group": "analytics",
    "menuOrder": 1,
    "guide": {
      "purpose": "Какие товары растут, падают, появились или перестали продаваться.",
      "steps": [
        "Начните с тех, что перестали продаваться",
        "Проверьте запас у растущих товаров",
        "Отберите динамику и скачайте список"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "analytics"
    }
  },
  {
    "href": "/sales/channels",
    "label": "Сравнение площадок",
    "permission": "sales.read",
    "order": 49,
    "workspace": "sales",
    "group": "analytics",
    "menuOrder": 2,
    "guide": {
      "purpose": "Где товар продаётся заметно хуже, чем на другой площадке, и что проверить там.",
      "steps": [
        "Начните с товаров без карточки на второй площадке",
        "Проверьте запас и цену там, где продаж меньше",
        "Отберите товары и скачайте список"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "analytics"
    }
  },
  {
    "href": "/sales/abc",
    "label": "ABC-анализ",
    "permission": "marketplace_reports.read",
    "order": 50,
    "workspace": "sales",
    "group": "analytics",
    "menuOrder": 3,
    "guide": {
      "purpose": "Какие товары дают основную выручку, а какие почти не влияют на неё.",
      "steps": [
        "Выберите период",
        "Проверьте лидеров с малым запасом",
        "Посмотрите, кто выпал из группы A"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "analytics"
    }
  },
  {
    "href": "/sales/geo",
    "label": "География продаж",
    "permission": "marketplace_reports.read",
    "order": 51,
    "workspace": "sales",
    "group": "analytics",
    "menuOrder": 4,
    "guide": {
      "purpose": "Где живут покупатели Wildberries: округа, регионы и страны.",
      "steps": [
        "Выберите период",
        "Сравните округа с прошлым периодом",
        "Проверьте, откуда отгружены заказы"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "analytics"
    }
  },
  {
    "href": "/sales/funnel",
    "label": "Воронка продаж",
    "permission": "sales.read",
    "order": 52,
    "workspace": "sales",
    "group": "analytics",
    "menuOrder": 5,
    "guide": {
      "purpose": "Как покупатели выбранной площадки доходят от карточки до заказа за неделю.",
      "steps": [
        "Сравните конверсию с прошлой неделей",
        "Проверьте карточки, где теряются покупатели",
        "Откройте товар и поправьте цену, фото или отзывы"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "analytics"
    }
  },
  {
    "href": "/sales/price-effect",
    "label": "Цена и продажи",
    "permission": "sales.read",
    "order": 53,
    "workspace": "sales",
    "group": "pricing",
    "objectHref": "/sales/prices",
    "tabOrder": 5,
    "guide": {
      "purpose": "Как продажи и выручка менялись после изменения цены — в сравнении со всей площадкой.",
      "steps": [
        "Отберите подорожания или снижения",
        "Сравните выручку товара с площадкой",
        "Откройте товар и посмотрите цену по неделям"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "prices"
    }
  },
  {
    "href": "/sales/clients",
    "label": "Клиенты и сделки",
    "permission": "crm.read",
    "order": 54,
    "workspace": "sales",
    "group": "wholesale",
    "menuOrder": 0,
    "guide": {
      "purpose": "Внутренний реестр контактов, этапов сделки и следующих шагов. Сумма сделки не является оплатой.",
      "steps": [
        "Добавьте клиента и явно выберите его при создании сделки",
        "Запланируйте контакт; звонок или встреча создаёт задачу",
        "При конфликте сохраните правки и проверьте реестр; неизвестное создание не повторяйте"
      ]
    },
    "knowledge": {
      "code": "guide-sales",
      "section": "b2b"
    }
  }
];
