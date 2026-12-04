import { registerHooks } from "node:module";
import { existsSync } from "node:fs";
import { mkdir, writeFile } from "node:fs/promises";
import { extname } from "node:path";
import { pathToFileURL } from "node:url";

// The content modules use the same extensionless imports as the Vite application.
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (!specifier.startsWith(".") || extname(specifier))
      return nextResolve(specifier, context);
    try {
      return nextResolve(specifier + ".ts", context);
    } catch (error) {
      if (error.code !== "ERR_MODULE_NOT_FOUND") throw error;
      return nextResolve(specifier + "/index.ts", context);
    }
  },
});

const { guideCopy, guidePictureGroups, guideSteps } =
  await import("../src/sections/settings/guide-content.ts");
const { articles } = await import("../src/help/articles/index.ts");
const { instructionCopy: copy } = await import("../src/help/copy.ts");
const { pictureGroups, pictureSize } =
  await import("../src/help/article.ts");
const output = new URL("../../../docs/platform/guide/GUIDE.md", import.meta.url);

if (process.argv.includes("--coverage") || process.argv.includes("--sweep-routes")) {
  const { helpCoverage } = await import("../src/help/coverage.ts");
  const coverage = helpCoverage((id) => existsSync(new URL(`../public/help/${id}.webp`, import.meta.url)));
  if (process.argv.includes("--sweep-routes")) {
    const topArticles = coverage.articleCounts
      .sort((a, b) => b.pictures - a.pictures)
      .slice(0, 3)
      .map(({ href }) => href);
    console.log(["/help", ...topArticles, "/help?section=platform-guide"].join(","));
    process.exit(0);
  }
  console.log("Темы без обзора:", coverage.missingOverviews.length);
  for (const id of coverage.missingOverviews) console.log("  " + id);
  console.log("Объявленные кадры без файла:", coverage.missingPictures.length);
  for (const id of coverage.missingPictures) console.log("  " + id);
  console.log("Сценарии без картинок:", coverage.missingScenarios.length);
  for (const id of coverage.missingScenarios) console.log("  " + id);
  for (const { id, reason } of coverage.exceptions) console.log(`  ${id} — ${reason}`);
  const uncovered = coverage.missingScenarios.length + coverage.exceptions.length;
  const shown = coverage.scenarios - uncovered;
  console.log(`Покрытие сценариев: ${(100 * shown / coverage.scenarios).toFixed(1)} % (${shown}/${coverage.scenarios})`);
  process.exit(coverage.missingOverviews.length || coverage.missingPictures.length ||
    coverage.missingScenarios.length || coverage.exceptions.length > coverage.scenarios * 0.1 ? 1 : 0);
}

const pictureLink = ({ id, target }) => {
  const alt = target.replace(/[\\[\]]/g, "\\$&");
  return `![${alt}](../../../apps/platform/public/help/${id}.webp)`;
};
const pictureLines = (shot, indent = "") => [
  indent + pictureLink(shot),
  "",
  indent + shot.caption,
  "",
];
const lines = [
  "# " + guideCopy.title,
  "",
  guideCopy.updated,
  "",
  guideCopy.lead,
  "",
  "## " + guideCopy.contents,
  "",
  ...guideSteps.map((step) => `- [${step.title}](#guide-${step.id})`),
  ...Object.entries(articles).map(
    ([id, article]) => `- [${article.title}](#help-${id})`,
  ),
  "",
];
const cell = (value) => value.replaceAll("|", "\\|").replaceAll("\n", "<br>");
function table(head, rows) {
  const row = (values) => "| " + values.map(cell).join(" | ") + " |";
  lines.push(row(head), row(head.map(() => "---")), ...rows.map(row), "");
}

for (const chapter of guideSteps) {
  lines.push(`<a id="guide-${chapter.id}"></a>`, "## " + chapter.title, "");
  if (chapter.link)
    lines.push(
      `[${guideCopy.open} (${chapter.link.label})](${chapter.link.href})`,
      "",
    );
  const pictures = guidePictureGroups(chapter);
  for (const [blockIndex, block] of chapter.blocks.entries()) {
    const items = pictures.blocks[blockIndex];
    if (block.kind === "p") lines.push(block.text, "");
    else if (block.kind === "h") lines.push("### " + block.text, "");
    else if (block.kind === "table") {
      table(block.head, block.rows.map(([name, value], index) => [
        name,
        [value, ...items[index].flatMap((shot) => [pictureLink(shot), shot.caption])].join("<br>"),
      ]));
    } else {
      block.items.forEach((item, index) => {
        const marker = block.kind === "ol" ? `${index + 1}. ` : block.kind === "check" ? "- [ ] " : "- ";
        lines.push(marker + item);
        for (const shot of items[index]) {
          lines.push("", ...pictureLines(shot, " ".repeat(block.kind === "check" ? 2 : marker.length)));
        }
      });
      lines.push("");
    }
  }
  for (const shot of pictures.after) lines.push(...pictureLines(shot));
}

lines.push("# " + guideCopy.articles, "");
for (const [id, article] of Object.entries(articles)) {
  lines.push(
    `<a id="help-${id}"></a>`,
    "## " + article.title,
    "",
    article.lead,
    "",
  );
  for (const topic of article.topics ?? []) {
    lines.push(
      `<a id="${id}-${topic.id}"></a>`,
      "### " + topic.title,
      "",
      ...(topic.overview && pictureSize(topic.overview.id) ? pictureLines(topic.overview) : []),
      `[${topic.href.includes("?tab=") ? copy.openTab : copy.openScreen}](${topic.href})`,
      "",
      "#### " + copy.audience,
      "",
      topic.audience,
      "",
      "#### " + copy.source,
      "",
      topic.source,
      "",
      "#### " + copy.fields,
      "",
    );
    table([copy.field, copy.meaning], topic.fields);
    lines.push("#### " + copy.scenarios, "");
    for (const scenario of topic.scenarios) {
      const pictures = pictureGroups(scenario);
      lines.push("##### " + scenario.title, "");
      for (const [index, step] of scenario.steps.entries()) {
        const marker = `${index + 1}. `;
        lines.push(marker + step);
        for (const shot of pictures.steps[index]) {
          lines.push("", ...pictureLines(shot, " ".repeat(marker.length)));
        }
      }
      lines.push("");
      for (const shot of pictures.after) lines.push(...pictureLines(shot));
      if (scenario.result) lines.push(`> **${copy.result}**`, ">", "> " + scenario.result, "");
    }
    if (topic.example) lines.push(`> **${copy.example}**`, ">", "> " + topic.example, "");
    if (topic.mistakes?.length) {
      lines.push(`> **${copy.mistakes}**`, ">", ...topic.mistakes.map((text) => "> - " + text), "");
    }
    lines.push(
      "#### " + copy.settings,
      "",
      topic.settings,
      "",
      "#### " + copy.faq,
      "",
      ...(typeof topic.faq === "string"
        ? ["- " + topic.faq, ""]
        : [...topic.faq.map((item) => `- **${item.q}**\n  ${item.a}`), ""]),
      "#### " + copy.permissions,
      "",
      topic.permissions,
      "",
    );
  }
  for (const part of article.sections) {
    lines.push(
      "### " + part.heading,
      "",
      ...(part.paragraphs ?? []).flatMap((text) => [text, ""]),
    );
    if (part.table) table(part.table.head, part.table.rows);
    if (part.items) lines.push(...part.items.map((text) => "- " + text), "");
  }
}
const document = lines
  .join("\n")
  .replace(/\]\(\/help\?section=platform-guide#(guide-[a-z-]+)\)/g, "](#$1)")
  .replace(
    /\]\(\/help\?section=([a-z-]+)(?:#([a-z-]+))?\)/g,
    (_, section, anchor) => `](#${anchor ?? "help-" + section})`,
  )
  .replace(/\]\((\/[a-z][^\s)]*)\)/g, "](https://platform.slimteam.ru$1)");
const location = process.argv[2] ? pathToFileURL(process.argv[2]) : output;
await mkdir(new URL(".", location), { recursive: true });
await writeFile(location, document);
