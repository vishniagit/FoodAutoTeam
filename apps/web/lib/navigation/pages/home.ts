import type {PageDefinition} from '../model';

export const homePages:PageDefinition[]=[
  {
    "href": "/",
    "label": "Главная",
    "permission": "tasks.read",
    "order": 0,
    "workspace": "home",
    "group": "day",
    "menuOrder": 0,
    "guide": {
      "purpose": "Выберите приоритет и переходите к работе.",
      "steps": [
        "Посмотрите задачи и отклонения",
        "Выберите нужный раздел",
        "Проверьте результат выполненных действий"
      ]
    },
    "knowledge": {
      "code": "guide-tasks",
      "section": "home"
    }
  }
];
