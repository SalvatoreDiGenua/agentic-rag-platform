import { Component, effect, input, output, inject } from '@angular/core';
import {
  FormArray,
  FormBuilder,
  ReactiveFormsModule,
  Validators,
  AbstractControl,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { TranslocoPipe } from '@jsverse/transloco';
import { OntologySchema, OntologyRelation } from '../../api';

@Component({
  selector: 'app-ontology-editor',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    TranslocoPipe,
  ],
  templateUrl: './ontology-editor.html',
})
export class OntologyEditor {
  readonly schema = input.required<OntologySchema>();
  readonly proposalId = input.required<string>();
  private initializedId = '';
  readonly editable = input(false);
  readonly pending = input(false);
  readonly save = output<{ schema: OntologySchema; approve: boolean }>();
  private readonly fb = inject(FormBuilder).nonNullable;
  readonly form = this.fb.group(
    {
      domain_name: ['', Validators.required],
      domain_description: [''],
      classes: this.fb.array<ReturnType<OntologyEditor['classForm']>>(
        [],
        Validators.required,
      ),
      relations: this.fb.array<ReturnType<OntologyEditor['relationForm']>>([]),
    },
    { validators: validateReferences },
  );

  validationIssues(): ValidationIssue[] {
    return this.form.errors?.['ontologyIssues'] ?? [];
  }

  fieldIssue(path: string): string | undefined {
    return this.validationIssues().find((issue) => issue.path === path)?.code;
  }

  constructor() {
    effect(() => {
      const schema = this.schema();
      const id = this.proposalId();
      const editable = this.editable();
      const pending = this.pending();
      if (this.initializedId !== id || !this.form.dirty || !editable) {
        this.initializedId = id;
        this.form.controls.domain_name.setValue(schema.domain_name);
        this.form.controls.domain_description.setValue(
          schema.domain_description ?? '',
        );
        this.form.controls.classes.clear();
        this.form.controls.relations.clear();
        for (const value of schema.classes)
          this.form.controls.classes.push(this.classForm(value));
        for (const value of schema.relations ?? [])
          this.form.controls.relations.push(this.relationForm(value));
        this.form.markAsPristine();
      }
      if (editable && !pending) this.form.enable();
      else this.form.disable();
    });
  }

  classForm(
    value: OntologySchema['classes'][number] = {
      id: '',
      label: '',
      description: '',
      synonyms: [],
      evidence: [],
    },
  ) {
    return this.fb.group({
      id: [
        value.id,
        [Validators.required, Validators.pattern(/^[A-Za-z][A-Za-z0-9_]*$/)],
      ],
      label: [value.label, Validators.required],
      description: [value.description ?? ''],
      parent_id: [value.parent_id ?? ''],
      synonyms: [(value.synonyms ?? []).join(', ')],
      evidence: this.fb.control(value.evidence ?? []),
    });
  }

  relationForm(
    value: OntologyRelation = {
      id: '',
      label: '',
      description: '',
      domain: '',
      range: '',
      synonyms: [],
      evidence: [],
    },
  ) {
    return this.fb.group({
      id: [
        value.id,
        [Validators.required, Validators.pattern(/^[A-Za-z][A-Za-z0-9_]*$/)],
      ],
      label: [value.label, Validators.required],
      description: [value.description ?? ''],
      domain: [value.domain, Validators.required],
      range: [value.range, Validators.required],
      synonyms: [(value.synonyms ?? []).join(', ')],
      evidence: this.fb.control(value.evidence ?? []),
    });
  }

  addClass(): void {
    this.form.controls.classes.push(this.classForm());
    this.form.markAsDirty();
  }
  addRelation(): void {
    this.form.controls.relations.push(this.relationForm());
    this.form.markAsDirty();
  }
  remove(array: FormArray, index: number): void {
    array.removeAt(index);
    this.form.markAsDirty();
  }

  draft(): OntologySchema | undefined {
    if (this.form.invalid || this.pending() || !this.editable()) {
      this.form.markAllAsTouched();
      return undefined;
    }
    const value = this.form.getRawValue();
    return {
      domain_name: value.domain_name,
      domain_description: value.domain_description,
      classes: value.classes.map((item) => ({
        ...item,
        parent_id: item.parent_id || null,
        synonyms: splitKeywords(item.synonyms),
      })),
      relations: value.relations.map((item) => ({
        ...item,
        synonyms: splitKeywords(item.synonyms),
      })),
    };
  }

  submit(approve: boolean): void {
    const schema = this.draft();
    if (schema) this.save.emit({ approve, schema });
  }
}

interface ValidationIssue {
  path: string;
  code: string;
}

function validateReferences(control: AbstractControl) {
  const value = control.getRawValue() as {
    classes: { id: string; parent_id: string }[];
    relations: { id: string; domain: string; range: string }[];
  };
  const issues: ValidationIssue[] = [];
  const ids = new Set(value.classes.map((item) => item.id));
  for (const group of ['classes', 'relations'] as const) {
    const seen = new Set<string>();
    value[group].forEach((item, index) => {
      if (item.id && seen.has(item.id))
        issues.push({
          path: `${group}.${index}.id`,
          code: 'duplicateIdentifier',
        });
      seen.add(item.id);
    });
  }
  value.classes.forEach((item, index) => {
    if (item.parent_id && !ids.has(item.parent_id))
      issues.push({
        path: `classes.${index}.parent_id`,
        code: 'unknownReference',
      });
    const visited = new Set([item.id]);
    let parent = item.parent_id;
    while (parent && ids.has(parent)) {
      if (visited.has(parent)) {
        issues.push({
          path: `classes.${index}.parent_id`,
          code: 'parentCycle',
        });
        break;
      }
      visited.add(parent);
      parent =
        value.classes.find((candidate) => candidate.id === parent)?.parent_id ??
        '';
    }
  });
  value.relations.forEach((item, index) => {
    for (const field of ['domain', 'range'] as const) {
      if (item[field] && !ids.has(item[field]))
        issues.push({
          path: `relations.${index}.${field}`,
          code: 'unknownReference',
        });
    }
  });
  return issues.length ? { ontologyIssues: issues } : null;
}

export function splitKeywords(value: string): string[] {
  return [
    ...new Set(
      value
        .split(',')
        .map((part) => part.trim())
        .filter(Boolean),
    ),
  ];
}
