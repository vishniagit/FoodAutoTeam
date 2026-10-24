import type {PageDefinition} from '../model';

export const productsPages:PageDefinition[]=[
  {
    "href": "/products",
    "label": "Товары",
    "permission": "catalog.read",
    "order": 5,
    "workspace": "products",
    "group": "catalog",
    "menuOrder": 0,
    "guide": {
      "purpose": "Найдите товар и оцените его состояние на площадках.",
      "steps": [
        "Найдите название или артикул",
        "Проверьте продажи, запас и проблемы",
        "Откройте карточку для следующего действия"
      ]
    },
    "knowledge": {
      "code": "guide-products",
      "section": "catalog"
    }
  },
  {
    "href": "/products/quality",
    "label": "Сопоставление с площадками",
    "permission": "catalog.read",
    "order": 26,
    "workspace": "products",
    "group": "details",
    "menuOrder": 0,
    "guide": {
      "purpose": "Сопоставление товаров каталога с предложениями WB, Ozon и Яндекс Маркета и исправление связей.",
      "steps": [
        "Выберите тип проблемы",
        "Посмотрите затронутые товары",
        "Исправьте данные и проверьте результат"
      ]
    },
    "knowledge": {
      "code": "guide-products",
      "section": "mapping"
    }
  },
  {
    "href": "/products/readiness",
    "label": "Готовность товаров",
    "permission": "catalog.read",
    "order": 27,
    "workspace": "products",
    "group": "quality",
    "menuOrder": 0,
    "guide": {
      "purpose": "Что мешает товару продаваться без риска.",
      "steps": [
        "Выберите проверку, которой не хватает",
        "Откройте экран проверки по ссылке",
        "Исправьте данные и вернитесь к списку"
      ]
    },
    "knowledge": {
      "code": "guide-products",
      "section": "readiness"
    }
  },
  {
    "href": "/products/documents",
    "label": "Документы качества",
    "permission": "compliance.read",
    "order": 28,
    "workspace": "products",
    "group": "quality",
    "menuOrder": 1,
    "guide": {
      "purpose": "Декларации и сертификаты товаров и их сроки.",
      "steps": [
        "Найдите товары без действующего документа",
        "Проверьте срок и ссылку на файл",
        "Добавьте новый документ до окончания старого"
      ]
    },
    "knowledge": {
      "code": "guide-products",
      "section": "documents"
    }
  },
  {
    "href": "/products/specs",
    "label": "Пищевая информация",
    "permission": "catalog.read",
    "order": 29,
    "workspace": "products",
    "group": "details",
    "menuOrder": 1,
    "guide": {
      "purpose": "Состав, аллергены, КБЖУ и сроки для упаковки и карточек.",
      "steps": [
        "Найдите товары с пробелами",
        "Заполните данные по упаковке или ТУ",
        "Сверьте и подтвердите информацию"
      ]
    },
    "knowledge": {
      "code": "guide-products",
      "section": "specs"
    }
  },
  {
    "href": "/products/attributes",
    "label": "Особенности товара",
    "permission": "catalog.read",
    "order": 30,
    "workspace": "products",
    "group": "details",
    "menuOrder": 2,
    "guide": {
      "purpose": "Сроки отправки, упаковка, хрупкость и примечания по ролям.",
      "steps": [
        "Найдите товары, которые нужно сверить",
        "Заполните свои поля и укажите источник",
        "Отметьте сверенные значения"
      ]
    },
    "knowledge": {
      "code": "guide-products",
      "section": "attributes"
    }
  },
  {
    "href": "/products/import",
    "label": "Загрузка из Excel",
    "permission": "catalog.write",
    "order": 31,
    "workspace": "products",
    "group": "catalog",
    "menuOrder": 2,
    "guide": {
      "purpose": "Новые товары и связи из прайса или матрицы.",
      "steps": [
        "Выберите файл и проверьте колонки",
        "Сверьте строки со справочником",
        "Добавьте новые товары и свяжите существующие"
      ]
    },
    "knowledge": {
      "code": "guide-products",
      "section": "import"
    }
  },
  {
    "href": "/products/fill",
    "label": "Заполнение данных",
    "permission": "catalog.read",
    "order": 32,
    "workspace": "products",
    "group": "catalog",
    "menuOrder": 1,
    "guide": {
      "purpose": "Недостающие данные в каталоге.",
      "steps": [
        "Выберите недостающее поле",
        "Найдите нужный товар",
        "Заполните данные и проверьте карточку"
      ]
    },
    "knowledge": {
      "code": "guide-products",
      "section": "fill"
    }
  }
];
