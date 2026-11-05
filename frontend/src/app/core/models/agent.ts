import { AgentType } from '../../api/model/agentType';

export const AGENT_LABELS: Record<AgentType, string> = {
  [AgentType.Langchain]: 'LangChain',
  [AgentType.Langgraph]: 'LangGraph',
};
