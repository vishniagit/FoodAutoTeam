import { registerHooks } from "node:module";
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

const { guideCopy, guideSteps } =
  await import("../src/sections/settings/guide-content.ts");
const { articles } = await import("../src/help/articles/index.ts");
const { instructionCopy: copy } = await import("../src/help/copy.ts");
const { pictureGroups, pictureSize, scenarioPictures } =
  await import("../src/help/article.ts");
const output = new URL("../../../docs/platform/guide/GUIDE.md", import.meta.url);

if (process.argv.includes("--coverage")) {
  const missing = { topics: [], scenarios: [], pictures: [] };
  let topics = 0;
  let scenarios = 0;
  for (const [section, article] of Object.entries(articles)) {
    for (const topic of article.topics ?? []) {
      topics++;
      const address = `${section}/${topic.id}`;
      if (!topic.overview || !pictureSize(topic.overview.id))
        missing.topics.push(address);
      for (const scenario of topic.scenarios) {
        scenarios++;
        const pictures = scenarioPictures(scenario);
        if (!pictures.some(({ id }) => pictureSize(id)))
          missing.scenarios.push(`${address}/${scenario.id}`);
        for (const shot of pictures) {
          if (!pictureSize(shot.id)) missing.pictures.push(shot.id);
          if (shot.mobile && !pictureSize(shot.id + "-m"))
            missing.pictures.push(shot.id + "-m");
        }
      }
    }
  }
  console.log(`Темы без обзора (${missing.topics.length}/${topics})`);
  for (const id of missing.topics) console.log("  " + id);
  console.log(`Сценарии без картинок (${missing.scenarios.length}/${scenarios})`);
  for (const id of missing.scenarios) console.log("  " + id);
  console.log(`Объявленные кадры без файла (${missing.pictures.length})`);
  for (const id of missing.pictures) console.log("  " + id);
  process.exit(0);
}

const pictureLines = ({ id, target, caption }, indent = "") => {
  const alt = target.replace(/[\\[\]]/g, "\\$&");
  return [
    `${indent}![${alt}](../../../apps/platform/public/help/${id}.webp)`,
    "",
    `${indent}${caption}`,
    "",
  ];
};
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
  for (const block of chapter.blocks) {
    if (block.kind === "p") lines.push(block.text, "");
    else if (block.kind === "h") lines.push("### " + block.text, "");
    else if (block.kind === "table") table(block.head, block.rows);
    else
      lines.push(
        ...block.items.map((item, index) =>
          block.kind === "ol"
            ? `${index + 1}. ${item}`
            : block.kind === "check"
              ? `- [ ] ${item}`
              : `- ${item}`,
        ),
        "",
      );
  }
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
  .replace(/\]\(\/settings\?tab=guide#(guide-[a-z-]+)\)/g, "](#$1)")
  .replace(
    /\]\(\/help\?section=([a-z-]+)(?:#([a-z-]+))?\)/g,
    (_, section, anchor) => `](#${anchor ?? "help-" + section})`,
  )
  .replace(/\]\((\/[a-z][^\s)]*)\)/g, "](https://platform.slimteam.ru$1)");
const location = process.argv[2] ? pathToFileURL(process.argv[2]) : output;
await mkdir(new URL(".", location), { recursive: true });
await writeFile(location, document);
