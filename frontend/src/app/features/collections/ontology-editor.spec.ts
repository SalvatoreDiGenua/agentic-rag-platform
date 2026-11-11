import { TestBed } from '@angular/core/testing';
import { OntologyEditor } from './ontology-editor';

describe('Ontology editor', () => {
  const evidence = {
    document_id: 'doc-A',
    page_id: 'page-A',
    quote: 'Battery stores energy.',
  };
  const schema = {
    domain_name: 'Energy',
    classes: [
      { id: 'Unused', label: 'Unused', evidence: [] },
      { id: 'Battery', label: 'Battery', evidence: [evidence] },
    ],
    relations: [],
  };

  async function create(editable = true) {
    TestBed.overrideComponent(OntologyEditor, { set: { template: '' } });
    const fixture = TestBed.createComponent(OntologyEditor);
    fixture.componentRef.setInput('schema', schema);
    fixture.componentRef.setInput('proposalId', 'proposal-1');
    fixture.componentRef.setInput('editable', editable);
    await fixture.whenStable();
    return { fixture, editor: fixture.componentInstance };
  }

  it('preserves evidence on the correct class when another row is removed', async () => {
    const { editor } = await create();
    const save = vi.fn();
    editor.save.subscribe(save);
    editor.remove(editor.form.controls.classes, 0);
    editor.form.controls.classes
      .at(0)
      .controls.label.setValue('Storage battery');
    editor.submit(true);
    expect(save).toHaveBeenCalledWith({
      approve: true,
      schema: {
        domain_name: 'Energy',
        domain_description: '',
        classes: [
          {
            id: 'Battery',
            label: 'Storage battery',
            description: '',
            parent_id: null,
            synonyms: [],
            evidence: [evidence],
          },
        ],
        relations: [],
      },
    });
  });

  it('rejects unsafe identifiers and empty class lists before emitting a save', async () => {
    const { editor } = await create();
    const save = vi.fn();
    editor.save.subscribe(save);
    editor.form.controls.classes
      .at(0)
      .controls.id.setValue('https://untrusted.invalid/class');
    editor.submit(false);
    expect(save).not.toHaveBeenCalled();
    editor.form.controls.classes.clear();
    editor.submit(false);
    expect(save).not.toHaveBeenCalled();
  });

  it('keeps approved versions read-only and preserves draft edits during request locks', async () => {
    const { fixture, editor } = await create();
    editor.form.controls.domain_name.setValue('Edited domain');
    editor.form.controls.domain_name.markAsDirty();
    fixture.componentRef.setInput('pending', true);
    await fixture.whenStable();
    expect(editor.form.disabled).toBe(true);
    expect(editor.form.controls.domain_name.value).toBe('Edited domain');
    fixture.componentRef.setInput('pending', false);
    fixture.componentRef.setInput('editable', false);
    await fixture.whenStable();
    const save = vi.fn();
    editor.save.subscribe(save);
    editor.submit(true);
    expect(save).not.toHaveBeenCalled();
    expect(editor.form.disabled).toBe(true);
  });
});
