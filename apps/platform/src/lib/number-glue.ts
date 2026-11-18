import { keepNumbers } from "./format";

const SKIP = "script,style,textarea,input,code,pre,[contenteditable]";

function glue(node: Text) {
  const parent = node.parentElement;
  if (!parent || !/\d[ \u202f]/.test(node.data) || parent.closest(SKIP)) return;
  const next = keepNumbers(node.data);
  if (next !== node.data) node.data = next;
}

function walk(node: Node) {
  if (node.nodeType === Node.TEXT_NODE) return glue(node as Text);
  if (node.nodeType !== Node.ELEMENT_NODE) return;
  const texts = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  for (let text = texts.nextNode(); text; text = texts.nextNode()) glue(text as Text);
}

/**
 * F21 (V20 №06): one shared output rule for numbers. Server texts and names
 * («3 438 708,12 ₽», «2 шт», «50 %») keep digit groups and their unit on one
 * line: plain spaces inside a number token become non-breaking. Text still
 * wraps around the token. Inputs and editable content are never touched.
 */
export function installNumberGlue(root: Node = document.body) {
  if (typeof MutationObserver === "undefined") return () => {};
  walk(root);
  const observer = new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === "characterData") glue(record.target as Text);
      else record.addedNodes.forEach(walk);
    }
  });
  observer.observe(root, { subtree: true, childList: true, characterData: true });
  return () => observer.disconnect();
}
