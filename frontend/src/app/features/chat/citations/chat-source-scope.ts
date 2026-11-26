export type ChatSourceScope =
  | { kind: 'collection'; id: string; name?: string }
  | { kind: 'independent' }
  | { kind: 'unknown' };
