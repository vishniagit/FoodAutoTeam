import { analyticsArticles } from "./analytics";
import { contentArticles } from "./content-work";
import { operationsArticles } from "./operations";
import { settingsArticle } from "./settings";
import { workArticles } from "./work";

export const articles = {
  ...workArticles,
  ...analyticsArticles,
  ...operationsArticles,
  ...contentArticles,
  settings: settingsArticle,
};

export type ArticleId = keyof typeof articles;
