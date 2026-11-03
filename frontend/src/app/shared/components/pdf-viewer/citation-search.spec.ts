import { buildCitationSearchTerms } from './citation-search';

describe('PDF citation passage matching', () => {
  it('selects a short passage from the actual PDF page instead of the whole chunk', () => {
    const pdf = 'Capitolo primo. La terapia riabilitativa consente un recupero progressivo della mobilità dei pazienti nel tempo.';
    const quote = 'LA TERAPIA RIABILITATIVA consente un recupero progressivo della mobilità dei pazienti nel tempo. '
      + 'Questo è un chunk molto lungo con altri paragrafi non presenti sul PDF.';
    const terms = buildCitationSearchTerms([quote], pdf);

    expect(terms).toHaveLength(1);
    expect(terms[0].length).toBeLessThan(quote.length);
    expect(terms[0]).toContain('terapia riabilitativa');
    expect(pdf).toContain(terms[0]);
  });

  it('finds the passage despite line breaks, accents and punctuation', () => {
    const pdf = 'Una valutazione, clinica dell’attività\n motoria può essere effettuata in tutte le fasi del percorso.';
    const quote = 'Una valutazione clinica dell\'attivita motoria puo essere effettuata in tutte le fasi del percorso.';
    const terms = buildCitationSearchTerms([quote], pdf);
    expect(terms).toHaveLength(1);
    expect(terms[0]).toContain('valutazione, clinica');
  });

  it('highlights multiple citations on the same page and deduplicates identical passages', () => {
    const pdf = 'Il primo capitolo descrive le funzionalità principali del sistema. '
      + 'Il secondo capitolo documenta la procedura di recupero dei documenti.';
    const q1 = 'Il primo capitolo descrive le funzionalità principali del sistema.';
    const q2 = 'Il secondo capitolo documenta la procedura di recupero dei documenti.';
    const result = buildCitationSearchTerms([q1, q2, q1], pdf);
    expect(result).toHaveLength(2);
    expect(result[0]).toContain('primo capitolo');
    expect(result[1]).toContain('secondo capitolo');
  });

  it('does not invent a highlight if the quote is absent from that page', () => {
    expect(
      buildCitationSearchTerms(
        ['Un passaggio completamente assente da questo documento e questa pagina.'],
        'Questa pagina tratta esclusivamente la configurazione del server.',
      ),
    ).toEqual([]);
  });

  it('does not highlight generic words taken from unrelated text', () => {
    expect(buildCitationSearchTerms(['il e per la'], 'il e per la')).toEqual([]);
  });
});
