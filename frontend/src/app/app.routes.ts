import { Routes } from '@angular/router';
import { authGuard } from './core/auth/auth.guard';
import { pendingChangesGuard } from './features/collections/pending-changes-guard';

export const routes: Routes = [
  {
    path: 'login',
    loadComponent: () => import('./features/login/login').then((m) => m.Login),
    title: 'Accesso | Agentic RAG',
  },
  {
    path: 'shell',
    loadComponent: () => import('./features/shell/shell').then((m) => m.Shell),
    canActivate: [authGuard],
    children: [
      {
        path: '',
        pathMatch: 'full',
        redirectTo: 'chat',
      },
      {
        path: 'chat',
        loadComponent: () => import('./features/chat/chat').then((m) => m.Chat),
        title: 'Chat | Agentic RAG',
        canActivate: [authGuard],
      },
      {
        path: 'collections',
        loadComponent: () =>
          import('./features/collections/collections').then(
            (m) => m.Collections,
          ),
        title: 'Raccolte | Agentic RAG',
      },
      {
        path: 'collections/:collection_id',
        canDeactivate: [pendingChangesGuard],
        loadComponent: () =>
          import('./features/collections/collections').then(
            (m) => m.Collections,
          ),
        title: 'Raccolta | Agentic RAG',
      },
      {
        path: 'documents',
        loadComponent: () =>
          import('./features/documents/documents').then((m) => m.Documents),
        title: 'Documenti | Agentic RAG',
        canActivate: [authGuard],
      },
    ],
  },
  {
    path: '',
    pathMatch: 'full',
    redirectTo: 'shell',
  },
  {
    path: '**',
    redirectTo: 'shell',
  },
];
