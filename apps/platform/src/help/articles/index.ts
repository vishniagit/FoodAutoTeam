import { analyticsArticles } from "./analytics";
import { contentArticles } from "./content-work";
import { operationsArticles } from "./operations";
import { siteArticle } from "./site-api";
import { settingsArticle } from "./settings";
import { workArticles } from "./work";

export const articles = {
  ...workArticles,
  ...analyticsArticles,
  ...operationsArticles,
  ...contentArticles,
  settings: settingsArticle,
  "site-api": siteArticle,
};

export type ArticleId = keyof typeof articles;
