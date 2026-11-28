import { registerHooks } from "node:module";
import { mkdir, writeFile } from "node:fs/promises";
import { extname } from "node:path";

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
const output = new URL("../../../docs/platform/guide/", import.meta.url);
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
      lines.push(
        "##### " + scenario.title,
        "",
        ...scenario.steps.map((step, index) => `${index + 1}. ${step}`),
        "",
      );
      if (scenario.result) {
        lines.push(`**${copy.result}:** ${scenario.result}`, "");
      }
      if (scenario.shot) {
        lines.push(
          `![${scenario.shot.target}](../../../apps/platform/public/help/${scenario.id}.webp)`,
          "",
          scenario.shot.caption,
          "",
        );
      }
    }
    lines.push(
      "#### " + copy.settings,
      "",
      topic.settings,
      "",
      ...(topic.example ? ["#### " + copy.example, "", topic.example, ""] : []),
      ...(topic.mistakes?.length
        ? ["#### " + copy.mistakes, "", ...topic.mistakes.map((text) => "- " + text), ""]
        : []),
      "#### " + copy.faq,
      "",
      ...(typeof topic.faq === "string"
        ? [topic.faq, ""]
        : topic.faq.flatMap((item) => [`**${item.q}**`, "", item.a, ""])),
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
await mkdir(output, { recursive: true });
const document = lines
  .join("\n")
  .replace(/\]\(\/settings\?tab=guide#(guide-[a-z-]+)\)/g, "](#$1)")
  .replace(
    /\]\(\/help\?section=([a-z-]+)(?:#([a-z-]+))?\)/g,
    (_, section, anchor) => `](#${anchor ?? "help-" + section})`,
  )
  .replace(/\]\((\/[a-z][^\s)]*)\)/g, "](https://platform.slimteam.ru$1)");
await writeFile(new URL("GUIDE.md", output), document);
