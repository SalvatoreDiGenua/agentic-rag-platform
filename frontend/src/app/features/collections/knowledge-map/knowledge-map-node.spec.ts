import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { TranslocoTestingModule } from '@jsverse/transloco';
import english from '../../../../../public/i18n/en.json';
import { KnowledgeMapNode } from './knowledge-map-node';
import {
  KNOWLEDGE_MAP_SCALE,
  KNOWLEDGE_MAP_SELECT,
} from './knowledge-map-selection';

describe('Knowledge-map overview interaction', () => {
  it('keeps full labels but enables selection only at a sufficient physical target size', async () => {
    const scale = signal(0.1);
    const choose = vi.fn();
    TestBed.configureTestingModule({
      imports: [
        KnowledgeMapNode,
        TranslocoTestingModule.forRoot({
          langs: { en: english },
          translocoConfig: { defaultLang: 'en', availableLangs: ['en'] },
          preloadLangs: true,
        }),
      ],
      providers: [
        { provide: KNOWLEDGE_MAP_SCALE, useValue: scale },
        { provide: KNOWLEDGE_MAP_SELECT, useValue: choose },
      ],
    });
    const fixture = TestBed.createComponent(KnowledgeMapNode);
    fixture.componentRef.setInput('node', {
      id: 'class-model',
      position: { x: 0, y: 0 },
      data: {
        record: {
          id: 'class-model',
          label: 'General-purpose AI model',
          kind: 'class',
          description: '',
          class_ids: [],
          document_ids: [],
          evidence: [],
        },
      },
    });
    await fixture.whenStable();
    const button = fixture.nativeElement.querySelector(
      'button',
    ) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.textContent).toContain('General-purpose AI model');
    button.click();
    expect(choose).not.toHaveBeenCalled();

    scale.set(0.3);
    await fixture.whenStable();
    expect(button.disabled).toBe(false);
    button.click();
    expect(choose).toHaveBeenCalledWith({ type: 'node', id: 'class-model' });
    fixture.destroy();
  });
});
