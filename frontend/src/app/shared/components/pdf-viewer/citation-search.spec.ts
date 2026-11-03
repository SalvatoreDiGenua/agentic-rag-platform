import {
  buildCitationSearchTerms,
  findCitationPassages,
} from './citation-search';

describe('PDF citation passage matching', () => {
  it('matches the entire backend passage, not just its first nine words', () => {
    const pdf =
      'La soluzione IBRIDA: progetto affidato ad una coppia di manager, ' +
      'ognuno proviene da una funzione differente dell’impresa. ' +
      'Devono fondere le loro competenze per emulare il lavoro svolto da un PM pesante. ' +
      'MODELLO MCDONOUGH: questo modello spiega da dove deriva il successo di un progetto. ' +
      'Considera una catena che parte dall’inizio e termina coi risultati.';
    const quote = pdf.replace('dell’impresa.', "dell'impresa ->");
    const result = findCitationPassages(quote, pdf);

    expect(result.totalWords).toBeGreaterThan(40);
    expect(result.matchedWords / result.totalWords).toBeGreaterThan(0.8);
    expect(result.terms.length).toBeGreaterThan(2);
    expect(
      result.terms.some((term) => term.includes('MODELLO MCDONOUGH')),
    ).toBe(true);
    expect(
      result.terms.some((term) => term.includes('termina coi risultati')),
    ).toBe(true);
    expect(result.terms.every((term) => pdf.includes(term))).toBe(true);
  });

  it('covers every paragraph in a long citation, including its ending', () => {
    const body = Array.from(
      { length: 9 },
      (_, index) =>
        'Il paragrafo ' +
        index +
        ' descrive la procedura di verifica e i risultati delle analisi finali.',
    ).join(' ');
    const result = findCitationPassages(body, body);
    expect(result.matchedWords).toBe(result.totalWords);
    expect(result.terms.length).toBeGreaterThan(4);
    expect(result.terms.some((term) => term.includes('paragrafo 8'))).toBe(
      true,
    );
  });

  it('recovers text across punctuation, line breaks, apostrophes and accents', () => {
    const pdf =
      'Una valutazione, clinica dell’attività\n motoria può essere effettuata in tutte le fasi del percorso.';
    const quote =
      "Una valutazione clinica dell'attivita motoria puo essere effettuata in tutte le fasi del percorso.";
    const result = findCitationPassages(quote, pdf);

    expect(result.terms.length).toBeGreaterThan(0);
    expect(result.terms[0]).toContain('valutazione, clinica');
    expect(result.matchedWords / result.totalWords).toBeGreaterThan(0.5);
  });

  it('reports partial coverage without marking content absent from the page', () => {
    const pdf =
      'Il rapporto spiega i metodi di analisi e descrive tutti i risultati disponibili.';
    const quote =
      pdf +
      ' Un paragrafo aggiuntivo afferma che la società è stata fondata nel secolo scorso.';
    const result = findCitationPassages(quote, pdf);

    expect(result.matchedWords).toBeLessThan(result.totalWords);
    expect(result.matchedWords).toBeGreaterThan(0);
    expect(result.terms.every((term) => pdf.includes(term))).toBe(true);
    expect(result.terms.join(' ')).not.toContain('fondata');
  });

  it('ignores unrelated citations instead of highlighting generic words', () => {
    expect(
      findCitationPassages(
        'Un passaggio completamente assente da questo documento e questa pagina.',
        'La pagina del server illustra le impostazioni di sicurezza del progetto.',
      ).terms,
    ).toEqual([]);
    expect(buildCitationSearchTerms(['il e per la'], 'il e per la')).toEqual(
      [],
    );
  });

  it('deduplicates repeated search text from the same passage', () => {
    const quote =
      'La terapia viene definita attraverso una valutazione di tutte le esigenze.';
    const terms = buildCitationSearchTerms([quote, quote], quote);
    expect(terms).toHaveLength(2); // independent citations, same search
    expect(terms[0]).toBe(terms[1]);
  });
});
