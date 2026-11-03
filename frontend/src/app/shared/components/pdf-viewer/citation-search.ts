/**
 * Map indexed RAG chunk text to a short passage actually present on the
 * selected PDF.js page. The backend extracts via pypdf, so spacing, line
 * breaks and punctuation frequently differ from ngx-extended-pdf-viewer's
 * text extractor. Searching the entire ~1000-character chunk never matches.
 */
const wordPattern = /[\\p{L}\\p{N}]+(?:['’][\\p{L}\\p{N}]+)*/gu;

interface WordSpan {
  text: string;
  from: number;
  to: number;
  normalized: string;
}

function normalizeWord(word: string): string {
  return word
    .normalize('NFKD')
    .replace(/\\p{M}/gu, '')
    .replace(/’/g, "'")
    .toLocaleLowerCase();
}

function wordsWithPositions(text: string): WordSpan[] {
  return [...text.matchAll(wordPattern)].map((match) => ({
    text: match[0],
    from: match.index,
    to: match.index + match[0].length,
    normalized: normalizeWord(match[0]),
  }));
}

/**
 * Returns one search phrase per chunk, not a truncated arbitrary substring.
 * Phrases come from the *PDF page itself*, preserving its punctuation.
 * If the phrase cannot be located on the cited page, we intentionally leave
 * it unhighlighted rather than marking unrelated text.
 */
export function buildCitationSearchTerms(
  quotes: readonly string[],
  pageText: string,
): string[] {
  const pageWords = wordsWithPositions(pageText);
  if (!pageWords.length) return [];
  const pageKeys = pageWords.map((word) => word.normalized);
  const results: string[] = [];
  const used = new Set<string>();

  for (const quote of quotes) {
    const quoteWords = wordsWithPositions(quote).map((word) => word.normalized);
    let term: string | null = null;

    // Prefer a distinctive contiguous passage over isolated common words.
    for (const length of [9, 7, 5, 3]) {
      if (quoteWords.length < length) continue;

      for (let quoteStart = 0; quoteStart <= quoteWords.length - length && !term; quoteStart++) {
        const phraseKeys = quoteWords.slice(quoteStart, quoteStart + length);
        if (phraseKeys.join('').length < 15) continue;

        for (let pageStart = 0; pageStart <= pageKeys.length - length; pageStart++) {
          if (phraseKeys.every((word, offset) => word === pageKeys[pageStart + offset])) {
            const begin = pageWords[pageStart].from;
            const end = pageWords[pageStart + length - 1].to;
            term = pageText.slice(begin, end).replace(/\\s+/g, ' ').trim();
            break;
          }
        }
      }
      if (term) break;
    }

    if (!term) continue;
    const key = normalizeWord(term);
    if (!used.has(key)) {
      used.add(key);
      results.push(term);
    }
  }

  return results;
}
