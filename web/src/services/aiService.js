import { http } from './api';

const post = (endpoint, body) =>
  http(endpoint, { method: 'POST', body: JSON.stringify(body) });

export const sendChatMessage = ({ criancaId, mensagem, sessionId }) =>
  post('/api/ai/chat', { criancaId, mensagem, sessionId: sessionId || null });

export const listSessions = (criancaId) => http(`/api/ai/sessions/crianca/${criancaId}`);

export const getSessionMessages = (sessionId) => http(`/api/ai/sessions/${sessionId}/messages`);

export const generateReport = ({ criancaId, tipo }) => post('/api/ai/reports', { criancaId, tipo });

export const listReports = (criancaId) => http(`/api/ai/reports/crianca/${criancaId}`);
