// PDF text extraction commonly emits one newline per visual line and no blank
// line between paragraphs, so splitting only on blank lines renders a whole
// page as a single block. Rebuild paragraphs from wrapped lines: join a line
// to the previous one unless the previous line closes a sentence, reads like a
// short heading followed by a new sentence, or the line starts a list item.

const CLOSES_SENTENCE = /[.!?।॥:;]["'”’)\]]*$/;
// Uppercase Latin, a digit, or a letter from a caseless script (e.g. Devanagari).
const STARTS_SENTENCE = /^[[\]"'“”‘’(]?(?:[A-Z0-9]|(?![A-Za-z])\p{L})/u;
const STARTS_LIST_ITEM = /^(?:[-•*–—]|\d+[.)])\s+/;

function looksLikeHeading(current: string, next: string): boolean {
  return current.length <= 60 && STARTS_SENTENCE.test(next);
}

export function splitParagraphs(text: string): string[] {
  const normalized = text.replace(/\r\n?/g, "\n").trim();
  if (!normalized) return [];
  const paragraphs: string[] = [];
  for (const block of normalized.split(/\n{2,}/)) {
    const lines = block.split("\n").map((line) => line.trim()).filter(Boolean);
    let current = "";
    for (const line of lines) {
      if (!current) {
        current = line;
        continue;
      }
      const startsNew =
        CLOSES_SENTENCE.test(current) ||
        looksLikeHeading(current, line) ||
        STARTS_LIST_ITEM.test(line);
      if (startsNew) {
        paragraphs.push(current);
        current = line;
      } else {
        current = `${current} ${line}`;
      }
    }
    if (current) paragraphs.push(current);
  }
  return paragraphs;
}
