import { TestBed } from '@angular/core/testing';
import { Component } from '@angular/core';
import { provideRouter, Router } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { pendingChangesGuard } from './pending-changes-guard';
import { routes } from '../../../app.routes';

@Component({ template: 'Editor' })
class ProtectedEditor {
  leave = false;
  async confirmPendingChanges() {
    return this.leave;
  }
}

describe('pendingChangesGuard', () => {
  it('waits for the editor decision before leaving the route', async () => {
    for (const decision of [true, false]) {
      const component = { confirmPendingChanges: async () => decision };
      const result = TestBed.runInInjectionContext(() =>
        pendingChangesGuard(component, {} as never, {} as never, {} as never),
      );
      expect(await result).toBe(decision);
    }
  });

  it('protects a switch to another collection even when Angular reuses the route component', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([
          {
            path: 'collections/:collection_id',
            component: ProtectedEditor,
            canDeactivate: [pendingChangesGuard],
          },
        ]),
      ],
    });
    const harness = await RouterTestingHarness.create('/collections/A');
    const editor = harness.routeDebugElement!
      .componentInstance as ProtectedEditor;
    await harness.navigateByUrl('/collections/B');
    expect(TestBed.inject(Router).url).toBe('/collections/A');
    editor.leave = true;
    await harness.navigateByUrl('/collections/B');
    expect(TestBed.inject(Router).url).toBe('/collections/B');
    const collectionRoute = routes
      .find((route) => route.path === 'shell')
      ?.children?.find((route) => route.path === 'collections');
    expect(await collectionRoute?.loadChildren?.()).toContainEqual(
      expect.objectContaining({
        path: ':collection_id',
        canDeactivate: expect.arrayContaining([pendingChangesGuard]),
      }),
    );
  });
});
