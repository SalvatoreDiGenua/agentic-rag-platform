import { Routes } from '@angular/router';
import { Collections } from './collections';
import { pendingChangesGuard } from './ontology/pending-changes-guard';

export const collectionRoutes: Routes = [
  {
    path: '',
    pathMatch: 'full',
    component: Collections,
    title: 'Raccolte | Agentic RAG',
  },
  {
    path: ':collection_id',
    component: Collections,
    canDeactivate: [pendingChangesGuard],
    title: 'Raccolta | Agentic RAG',
  },
];
