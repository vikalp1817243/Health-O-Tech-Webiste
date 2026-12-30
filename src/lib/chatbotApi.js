const API_BASE = (import.meta.env.VITE_CHATBOT_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

async function handleJsonResponse(response) {
  let payload;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const detail = payload?.detail || payload?.message || `Request failed (${response.status})`;
    throw new Error(detail);
  }
  return payload;
}

export async function fetchChatbotHealth() {
  const response = await fetch(`${API_BASE}/api/health`, {
    method: 'GET',
  });
  return handleJsonResponse(response);
}

export async function sendChatMessage({ message, history = [], useFaq = true }) {
  const response = await fetch(`${API_BASE}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      history: history.slice(-6).map((item) => ({
        role: item.role,
        content: item.content,
      })),
      use_faq: useFaq,
    }),
  });
  return handleJsonResponse(response);
}

export async function streamChatMessage({ message, history = [], useFaq = true, signal, onEvent }) {
  const response = await fetch(`${API_BASE}/api/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal,
    body: JSON.stringify({
      message,
      history: history.slice(-4).map((item) => ({
        role: item.role,
        content: item.content,
      })),
      use_faq: useFaq,
    }),
  });

  if (!response.ok || !response.body) {
    throw new Error(`Stream request failed (${response.status})`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split('\n\n');
    buffer = frames.pop() || '';

    for (const frame of frames) {
      const line = frame.trim();
      if (!line.startsWith('data:')) continue;
      const jsonStr = line.slice(5).trim();
      if (!jsonStr) continue;
      try {
        const event = JSON.parse(jsonStr);
        if (onEvent) onEvent(event);
      } catch {
        // Ignore malformed SSE chunks
      }
    }
  }
}

export async function fetchChatbotFaqs() {
  const response = await fetch(`${API_BASE}/api/faq`, {
    method: 'GET',
  });
  return handleJsonResponse(response);
}

export async function fetchDocuments() {
  const response = await fetch(`${API_BASE}/api/documents`, {
    method: 'GET',
  });
  return handleJsonResponse(response);
}

export async function uploadDocument(file) {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch(`${API_BASE}/api/documents/upload`, {
    method: 'POST',
    body: formData,
  });
  return handleJsonResponse(response);
}

export async function deleteDocument(docId) {
  const response = await fetch(`${API_BASE}/api/documents/${encodeURIComponent(docId)}`, {
    method: 'DELETE',
  });
  return handleJsonResponse(response);
}

export async function rebuildKnowledgeBase() {
  const response = await fetch(`${API_BASE}/api/kb/rebuild`, {
    method: 'POST',
  });
  return handleJsonResponse(response);
}
