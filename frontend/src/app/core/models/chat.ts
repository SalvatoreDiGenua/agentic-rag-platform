import type { AgentToolStep } from '../../api/model/agentToolStep';
import type { AgentType } from '../../api/model/agentType';

export interface ChatCitation {
  document_id: string;
  filename: string;
  page_number: number;
  text_quote: string;
  bounding_regions: { page_number: number; rects_in: number[][] }[];
}

export interface ChatMessage {
  id: string;
  persistedId?: string;
  role: 'user' | 'assistant';
  content: string;
  time: string;
  status: 'complete' | 'streaming' | 'queued' | 'error';
  citations?: ChatCitation[];
  toolActivity?: AgentToolStep[];
  verificationStatus?: string;
  agentType?: AgentType;
}

export interface ChatHistoryItem {
  collectionId?: string;
  id: string;
  title: string;
  preview: string;
  createdAt: string;
}

export type ChatStreamEvent =
  | { type: 'content'; delta: string }
  | { type: 'citations'; references: ChatCitation[] }
  | { type: 'tool_activity'; step: AgentToolStep }
  | {
      type: 'done';
      conversation_id: string;
      verification_status: string;
      agent_type?: AgentType;
      user_message_id?: string;
      assistant_message_id?: string;
      assistant_created_at?: string;
    }
  | { type: 'error'; message: string };
