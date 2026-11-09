import type {PageDefinition} from '../model';

export const supplyPages:PageDefinition[]=[
  {href:'/supply/issues',label:'Отпуск со склада',permission:'procurement.read',order:68,workspace:'supply',group:'stock',menuOrder:5,
   guide:{purpose:'Фактическая передача товара и журнал отпуска по партиям.',steps:['Выберите товар и количество','Проверьте подбор годных партий по FEFO','Подтвердите передачу и проведите отпуск']},knowledge:{code:'guide-supply',section:'stock'}},
  {href:'/supply/parameters',label:'Параметры закупки',permission:'procurement.read',order:66,workspace:'supply',group:'planning',menuOrder:3,
   guide:{purpose:'Условия закупки SKU и сверка источников.',steps:['Заполните подтверждённые параметры','Проверьте предложения из документов','Сравните остатки на одинаковую дату']},knowledge:{code:'guide-supply',section:'planning'}},
  {
    "href": "/supply",
    "label": "Пополнение",
    "permission": "procurement.read",
    "order": 9,
    "workspace": "supply",
    "group": "planning",
    "menuOrder": 0,
    "guide": {
      "purpose": "Приоритеты пополнения и рекомендации к закупке.",
      "steps": [
        "Сравните запас со сроком поставки",
        "Выберите товары для заказа",
        "Проверьте условия в предпросмотре"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "planning"
    }
  },
  {
    "href": "/supply/orders",
    "label": "Заказы поставщикам",
    "permission": "procurement.read",
    "order": 55,
    "workspace": "supply",
    "group": "operations",
    "menuOrder": 0,
    "guide": {
      "purpose": "Сроки и остаток к получению по заказам.",
      "steps": [
        "Выберите этап заказа",
        "Проверьте просроченные поставки",
        "Откройте заказ для следующего действия"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "orders"
    }
  },
  {
    "href": "/supply/stock",
    "label": "Остатки по складам",
    "permission": "catalog.read",
    "order": 56,
    "workspace": "supply",
    "group": "stock",
    "menuOrder": 0,
    "guide": {
      "purpose": "Наличие товара и дефицит по регионам.",
      "steps": [
        "Выберите статус запаса",
        "Проверьте скорость продаж и регионы",
        "Откройте товар или план поставок"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "stock"
    }
  },
  {
    "href": "/supply/warehouse",
    "label": "Свой склад (1С)",
    "permission": "catalog.read",
    "order": 57,
    "workspace": "supply",
    "group": "stock",
    "menuOrder": 1,
    "guide": {
      "purpose": "Остатки на собственных складах из ведомости 1С, по товарам и складам.",
      "steps": [
        "Загрузите ведомость по товарам на складах",
        "Проверьте товары, которых нет в каталоге",
        "Сравните остаток своего склада с запасом на площадках"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "stock"
    }
  },
  {
    "href": "/supply/stuck",
    "label": "Проблемный запас Ozon",
    "permission": "catalog.read",
    "order": 58,
    "workspace": "supply",
    "group": "stock",
    "menuOrder": 3,
    "guide": {
      "purpose": "Товар на складах Ozon, который нельзя продать как есть.",
      "steps": [
        "Начните с истекающего срока годности",
        "Оформите вывоз в кабинете Ozon",
        "Узнайте причину запаса, недоступного к продаже"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "stock"
    }
  },
  {
    "href": "/supply/wb",
    "label": "Запас на складах WB",
    "permission": "catalog.read",
    "order": 59,
    "workspace": "supply",
    "group": "stock",
    "menuOrder": 2,
    "guide": {
      "purpose": "Сколько товара лежит на складах Wildberries, продаётся ли он оттуда и что можно довезти.",
      "steps": [
        "Начните с запаса, который не продаётся",
        "Проверьте склад и доступность в кабинете WB",
        "Выберите срок и посмотрите, что довезти"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "stock"
    }
  },
  {
    "href": "/supply/turnover",
    "label": "Оборачиваемость запаса",
    "permission": "catalog.read",
    "order": 60,
    "workspace": "supply",
    "group": "planning",
    "menuOrder": 2,
    "guide": {
      "purpose": "Как быстро уходит запас со складов площадок и сколько денег в нём лежит.",
      "steps": [
        "Посмотрите, сколько денег в медленном запасе",
        "Отберите площадку и скорость",
        "Решите, что продать по акции и что не довозить"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "planning"
    }
  },
  {
    "href": "/supply/ozon",
    "label": "Распределение Ozon по регионам",
    "permission": "catalog.read",
    "order": 61,
    "workspace": "supply",
    "group": "planning",
    "menuOrder": 1,
    "guide": {
      "purpose": "Распределение товара по регионам площадки.",
      "steps": [
        "Выберите срок запаса",
        "Посмотрите нужные количества по регионам",
        "Проверьте товары и выгрузите план"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "planning"
    }
  },
  {
    "href": "/supply/shipments",
    "label": "Отгрузки на площадки",
    "permission": "procurement.read",
    "order": 62,
    "workspace": "supply",
    "group": "operations",
    "menuOrder": 1,
    "guide": {
      "purpose": "Планы отправки и результаты приёмки.",
      "steps": [
        "Выберите поставку",
        "Проверьте состав и сроки",
        "Уточните статус отправки или приёмки"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "orders"
    }
  },
  {
    "href": "/supply/suppliers",
    "label": "Поставщики",
    "permission": "suppliers.read",
    "order": 63,
    "workspace": "supply",
    "group": "suppliers",
    "menuOrder": 0,
    "guide": {
      "purpose": "Контакты, условия и история закупок.",
      "steps": [
        "Найдите поставщика",
        "Проверьте условия и контакты",
        "Откройте карточку или предложения"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "suppliers"
    }
  },
  {
    "href": "/supply/rfq",
    "label": "Запросы КП",
    "permission": "suppliers.read",
    "order": 64,
    "workspace": "supply",
    "group": "suppliers",
    "menuOrder": 2,
    "guide": {
      "purpose": "Сравнение коммерческих предложений.",
      "steps": [
        "Выберите запрос",
        "Сравните цену, сроки и ограничения",
        "Зафиксируйте обоснованный выбор"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "suppliers"
    }
  },
  {
    "href": "/supply/sourcing",
    "label": "Кто поставляет",
    "permission": "suppliers.read",
    "order": 65,
    "workspace": "supply",
    "group": "suppliers",
    "menuOrder": 1,
    "guide": {
      "purpose": "Основной и резервный поставщик каждого товара.",
      "steps": [
        "Найдите товары без основного поставщика",
        "Проверьте условия для товара",
        "Назначьте основного или резервного поставщика"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "suppliers"
    }
  },
  {
    "href": "/supply/contracts",
    "label": "Договоры",
    "permission": "suppliers.read",
    "order": 66,
    "workspace": "supply",
    "group": "suppliers",
    "menuOrder": 3,
    "guide": {
      "purpose": "Договоры с поставщиками от проекта до подписания.",
      "steps": [
        "Внесите текст и ключевые условия",
        "Отметьте замечания цитатой из текста",
        "Согласуйте и зафиксируйте подписание"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "suppliers"
    }
  },
  {
    "href": "/supply/lots",
    "label": "Партии и сроки",
    "permission": "procurement.read",
    "order": 67,
    "workspace": "supply",
    "group": "stock",
    "menuOrder": 4,
    "guide": {
      "purpose": "Остатки партий, сроки годности, карантин и списания.",
      "steps": [
        "Посмотрите партии, которые скоро истекают",
        "Переведите сомнительную партию на карантин",
        "Оформите и проведите списание"
      ]
    },
    "knowledge": {
      "code": "guide-supply",
      "section": "stock"
    }
  }
];
