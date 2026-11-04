/**
 * Find passages from the actual backend citation on a particular PDF.js page.
 * The two text extractors may disagree on whitespace, punctuation and accents.
 * Never replace the source quote with arbitrary text from the PDF.
 */
const wordPattern = /[\p{L}\p{N}]+(?:['’][\p{L}\p{N}]+)*/gu;
const MAX_WORDS_PER_SEARCH = 14;
const MAX_SEARCH_TERMS = 64;

interface WordSpan {
  from: number;
  to: number;
  key: string;
}

interface MatchRun {
  quoteStart: number;
  pageStart: number;
  length: number;
}

export interface CitationSearchResult {
  terms: string[];
  matchedWords: number;
  totalWords: number;
}

function normalizeWord(word: string): string {
  return word
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .replace(/’/g, "'")
    .toLocaleLowerCase();
}

function tokenize(text: string): WordSpan[] {
  return [...text.matchAll(wordPattern)].map((match) => ({
    from: match.index,
    to: match.index + match[0].length,
    key: normalizeWord(match[0]),
  }));
}

function addSearchTerm(
  words: WordSpan[],
  text: string,
  start: number,
  length: number,
  terms: string[],
  seen: Set<string>,
): void {
  const raw = text
    .slice(words[start].from, words[start + length - 1].to)
    .replace(/\s+/g, ' ')
    .trim();
  const key = raw.normalize('NFKD').toLocaleLowerCase();
  if (raw && !seen.has(key)) {
    seen.add(key);
    terms.push(raw);
  }
}

/**
 * Align the entire backend quote against the specified page (not just its
 * first sentence). Match runs are split into reasonable PDF.js search queries
 * so long paragraphs, headings and line breaks do not defeat highlighting.
 *
 * Unmatched text stays visible in the quote panel, but is never highlighted.
 */
export function findCitationPassages(
  quote: string,
  pageText: string,
): CitationSearchResult {
  const quoteWords = tokenize(quote);
  const pageWords = tokenize(pageText);
  const totalWords = quoteWords.length;
  const empty = { terms: [], matchedWords: 0, totalWords };

  if (totalWords < 3 || pageWords.length < 3) return empty;

  const anchorLength = Math.min(5, totalWords);
  const pageIndex = new Map<string, number[]>();
  const anchorKey = (items: WordSpan[], start: number) =>
    items
      .slice(start, start + anchorLength)
      .map((item) => item.key)
      .join('\u0001');

  for (let p = 0; p <= pageWords.length - anchorLength; p++) {
    const key = anchorKey(pageWords, p);
    const positions = pageIndex.get(key) ?? [];
    positions.push(p);
    pageIndex.set(key, positions);
  }

  const candidates: MatchRun[] = [];
  for (let q = 0; q <= quoteWords.length - anchorLength; q++) {
    const matches = pageIndex.get(anchorKey(quoteWords, q)) ?? [];
    for (const p of matches) {
      let length = anchorLength;
      while (
        q + length < quoteWords.length &&
        p + length < pageWords.length &&
        quoteWords[q + length].key === pageWords[p + length].key
      ) {
        length++;
      }

      const characters = quoteWords[q + length - 1].to - quoteWords[q].from;
      if (characters >= 20)
        candidates.push({ quoteStart: q, pageStart: p, length });
    }
  }

  // Prefer long, specific matches over shared common phrases.
  candidates.sort(
    (a, b) =>
      b.length - a.length ||
      a.quoteStart - b.quoteStart ||
      a.pageStart - b.pageStart,
  );

  const quoteClaimed = new Uint8Array(quoteWords.length);
  const pageClaimed = new Uint8Array(pageWords.length);
  const runs: MatchRun[] = [];

  for (const candidate of candidates) {
    let offset = 0;
    while (offset < candidate.length) {
      while (
        offset < candidate.length &&
        (quoteClaimed[candidate.quoteStart + offset] ||
          pageClaimed[candidate.pageStart + offset])
      ) {
        offset++;
      }
      const startOffset = offset;
      while (
        offset < candidate.length &&
        !quoteClaimed[candidate.quoteStart + offset] &&
        !pageClaimed[candidate.pageStart + offset]
      ) {
        offset++;
      }
      const length = offset - startOffset;
      if (length < anchorLength) continue;

      const q = candidate.quoteStart + startOffset;
      const p = candidate.pageStart + startOffset;
      const characters = quoteWords[q + length - 1].to - quoteWords[q].from;
      if (characters < 20) continue;

      for (let i = 0; i < length; i++) {
        quoteClaimed[q + i] = 1;
        pageClaimed[p + i] = 1;
      }
      runs.push({ quoteStart: q, pageStart: p, length });
    }
  }

  runs.sort((a, b) => a.quoteStart - b.quoteStart);
  const terms: string[] = [];
  const seen = new Set<string>();

  for (const run of runs) {
    let consumed = 0;
    while (consumed < run.length && terms.length < MAX_SEARCH_TERMS) {
      const remaining = run.length - consumed;
      // Avoid losing short trailing fragments; include them in the last query.
      const length =
        remaining <= MAX_WORDS_PER_SEARCH + 4
          ? remaining
          : MAX_WORDS_PER_SEARCH;
      addSearchTerm(
        pageWords,
        pageText,
        run.pageStart + consumed,
        length,
        terms,
        seen,
      );
      consumed += length;
    }
  }

  return {
    terms,
    matchedWords: quoteClaimed.reduce((sum, value) => sum + value, 0),
    totalWords,
  };
}

/** Compatibility for callers that need only the PDF.js search strings. */
export function buildCitationSearchTerms(
  quotes: readonly string[],
  pageText: string,
): string[] {
  return quotes.flatMap((quote) => findCitationPassages(quote, pageText).terms);
}
