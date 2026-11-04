export interface ChatCitation {
  document_id: string;
  filename: string;
  page_number: number;
  text_quote: string;
  bounding_regions: { page_number: number; rects_in: number[][] }[];
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  time: string;
  status: 'complete' | 'streaming' | 'queued' | 'error';
  citations?: ChatCitation[];
  verificationStatus?: string;
}

export interface ChatHistoryItem {
  id: string;
  title: string;
  preview: string;
  createdAt: string;
}

export type ChatStreamEvent =
  | { type: 'content'; delta: string }
  | { type: 'citations'; references: ChatCitation[] }
  | { type: 'done'; conversation_id: string; verification_status: string }
  | { type: 'error'; message: string };
