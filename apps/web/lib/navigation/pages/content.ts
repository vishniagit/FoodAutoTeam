import type {PageDefinition} from '../model';

export const contentPages:PageDefinition[]=[
  {
    "href": "/content",
    "label": "Контент и дизайн",
    "anyPermissions": [
      "content.read",
      "design.read"
    ],
    "redirectTo": "/products/content",
    "order": 7,
    "workspace": "content",
    "group": "content",
    "guide": {
      "purpose": "Материалы, изображения и оформление всего ассортимента.",
      "steps": [
        "Выберите товар",
        "Подготовьте материалы или оформление",
        "Передайте результат на согласование"
      ],
      "root": "/content"
    },
    "knowledge": {
      "code": "guide-content",
      "section": "purpose"
    }
  },
  {
    "href": "/products/design",
    "label": "Упаковка",
    "permission": "design.read",
    "order": 13,
    "workspace": "content",
    "group": "content",
    "menuOrder": 2,
    "guide": {
      "purpose": "Создание и изменение упаковки по промпту и референсам.",
      "steps": [
        "Выберите товар; восстановите черновик или опишите новую идею",
        "Добавьте до трёх референсов: из библиотеки, файла, перетаскиванием или вставкой",
        "Создайте упаковку, сравните варианты и доработайте результат промптом"
      ],
      "root": "/products/new"
    },
    "knowledge": {
      "code": "guide-content",
      "section": "packaging"
    }
  },
  {
    "href": "/products/cards",
    "label": "Создание с ИИ",
    "permission": "design.read",
    "order": 14,
    "workspace": "content",
    "group": "content",
    "objectHref": "/products/content",
    "tabOrder": 1,
    "guide": {
      "purpose": "Создание и редактирование изображений товара с ИИ.",
      "steps": [
        "Выберите товар и тип изображения: главное фото, инфографика или в окружении",
        "Опишите задачу и добавьте фото товара; дополнительные настройки раскрываются отдельно",
        "Создайте варианты, доработайте промптом или в PhotoCraft и откройте выбранный проект для согласования"
      ],
      "root": "/products/new"
    },
    "knowledge": {
      "code": "guide-content",
      "section": "cards-ai"
    }
  },
  {
    "href": "/products/editor",
    "label": "Изображения",
    "permission": "design.read",
    "order": 15,
    "workspace": "content",
    "group": "content",
    "menuOrder": 1,
    "guide": {
      "purpose": "Создавайте изображения по описанию и изменяйте фотографии с помощью ИИ.",
      "steps": [
        "Выберите товар и напишите промпт",
        "Создайте изображение или добавьте фото для изменений",
        "Проверьте результат и при необходимости откройте PhotoCraft"
      ]
    },
    "knowledge": {
      "code": "guide-content",
      "section": "editor"
    }
  },
  {
    "href": "/products/designer",
    "label": "Студия дизайнера",
    "permission": "design.read",
    "order": 17,
    "workspace": "content",
    "group": "content",
    "menuOrder": 3,
    "guide": {
      "purpose": "Единая библиотека проектов, исходников и согласования.",
      "steps": [
        "Выберите товар или найдите проект по названию и артикулу",
        "Откройте сохранённый PNG, проверьте бриф и историю версий",
        "Отправьте версию на согласование; правки изображения доступны в PhotoCraft"
      ],
      "root": "/content"
    },
    "knowledge": {
      "code": "guide-content",
      "section": "designer"
    }
  },
  {
    "href": "/products/content",
    "label": "Материалы",
    "permission": "content.read",
    "order": 25,
    "workspace": "content",
    "group": "content",
    "menuOrder": 0,
    "objectHref": "/products/content",
    "tabOrder": 0,
    "objectLabel": "Карточки",
    "objectOrder": 1,
    "guide": {
      "purpose": "Тексты и изображения для отдельного товара и WB/Ozon. Утверждение материала не означает публикацию на площадке.",
      "steps": [
        "Явно выберите товар и площадку, затем сохраните материалы",
        "Добавьте своё изображение или выберите его из страниц библиотеки",
        "Обновите проверку и передайте на согласование; исправьте замечания перед утверждением"
      ]
    },
    "knowledge": {
      "code": "guide-content",
      "section": "materials"
    }
  }
];
