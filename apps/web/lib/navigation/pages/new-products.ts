import type {PageDefinition} from '../model';

export const new_productsPages:PageDefinition[]=[
  {
    "href": "/products/new",
    "label": "Новые продукты",
    "permission": "ideas.read",
    "order": 6,
    "workspace": "new-products",
    "group": "development",
    "menuOrder": 0,
    "guide": {
      "purpose": "Путь новинки от идеи до первых недель продаж.",
      "steps": [
        "Начните с застрявших стадий и остановившихся продаж",
        "Доведите черновик до готовности по списку",
        "Следите за первыми неделями продаж и запасом"
      ],
      "root": "/products/new"
    },
    "knowledge": {
      "code": "guide-new-products",
      "section": "pipeline"
    }
  },
  {
    "href": "/products/ideas",
    "label": "Идеи",
    "permission": "ideas.read",
    "order": 18,
    "workspace": "new-products",
    "group": "research",
    "menuOrder": 1,
    "guide": {
      "purpose": "Предложения для новых товаров и улучшений.",
      "steps": [
        "Посмотрите предложения",
        "Оцените обоснование и материалы",
        "Выберите следующий шаг по идее"
      ],
      "root": "/products/new"
    },
    "knowledge": {
      "code": "guide-new-products",
      "section": "ideas"
    }
  },
  {
    "href": "/products/discovery",
    "label": "Исследования и поиск",
    "permission": "ideas.read",
    "order": 19,
    "workspace": "new-products",
    "group": "research",
    "menuOrder": 0,
    "guide": {
      "purpose": "Поиск продуктов и производителей с проверяемыми источниками.",
      "steps": [
        "Подготовьте бриф и требования",
        "Сравните кандидатов и проверьте основания",
        "Передайте производителя в разработку"
      ]
    },
    "knowledge": {
      "code": "guide-new-products",
      "section": "discovery"
    }
  },
  {
    "href": "/products/development",
    "label": "Досье разработок",
    "permission": "development.read",
    "order": 23,
    "workspace": "new-products",
    "group": "development",
    "menuOrder": 1,
    "guide": {
      "purpose": "Единый путь продукта от ТЗ до первой партии.",
      "steps": [
        "Свяжите товар и производителя",
        "Проверьте образцы, экономику и согласования",
        "Примите партию и оцените результаты запуска"
      ]
    },
    "knowledge": {
      "code": "guide-new-products",
      "section": "development"
    }
  },
  {
    "href": "/products/samples",
    "label": "Образцы",
    "permission": "samples.read",
    "order": 24,
    "workspace": "new-products",
    "group": "development",
    "menuOrder": 2,
    "guide": {
      "purpose": "Образцы от поставщиков до запуска новинки.",
      "steps": [
        "Запросите образец с критериями проверки",
        "Отметьте отправку и получение",
        "Оцените по критериям и примите решение"
      ],
      "root": "/products/new"
    },
    "knowledge": {
      "code": "guide-new-products",
      "section": "samples"
    }
  }
];
