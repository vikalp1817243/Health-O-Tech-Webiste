import { useCallback, useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileText,
  FileUp,
  Paperclip,
  RefreshCw,
  Send,
  Sparkles,
  X,
} from 'lucide-react';
import {
  deleteDocument,
  fetchChatbotHealth,
  fetchDocuments,
  streamChatMessage,
  uploadDocument,
} from '../../lib/chatbotApi';

const DEFAULT_PROMPTS = [
  'What is Health-O-Tech?',
  'Who are the faculty coordinators?',
  "Tell me about Run Riot '26",
  "What happened at Hack4Health '24?",
  'How can I join the club?',
];

const WELCOME_MESSAGE = {
  id: 'welcome',
  role: 'assistant',
  content:
    "Hi! I'm the **Health-O-Tech AI Assistant**. Ask about club **FAQs, events, domains, faculty, projects**, or attach a **PDF / TXT / DOCX** right in the message bar!",
  mode: 'greeting',
  sources: [],
  followUps: DEFAULT_PROMPTS.slice(0, 4),
};

const MODE_META = {
  faq: { label: 'FAQ', bg: 'bg-[var(--accent-mint)]' },
  rag: { label: 'AI Answer', bg: 'bg-[var(--accent-sky)]' },
  rag_no_llm: { label: 'Sources', bg: 'bg-[var(--accent-amber)]' },
  fallback: { label: 'No Match', bg: 'bg-[var(--accent-rose)]' },
  greeting: { label: 'AI Assistant', bg: 'bg-[var(--accent-lavender)]' },
};

const SOURCE_TYPE_META = {
  faq: { label: 'FAQ', bg: 'bg-[var(--accent-mint)]' },
  website: { label: 'WEB', bg: 'bg-[var(--accent-sky)]' },
  pdf: { label: 'PDF', bg: 'bg-[var(--accent-rose)]' },
  docx: { label: 'DOCX', bg: 'bg-[var(--accent-lavender)]' },
  txt: { label: 'TXT', bg: 'bg-[var(--accent-amber)]' },
};

// Safe inline markdown formatter (bold, inline code, links) without dangerouslySetInnerHTML
function renderInline(text, keyPrefix) {
  const tokenRegex = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g;
  const parts = String(text).split(tokenRegex);

  return parts.map((part, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={key} className="font-bold text-[#141414]">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={key}
          className="px-1 py-0.5 rounded bg-[var(--bg)] border border-[#141414]/30 text-[11px] font-mono text-[#141414]"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    const linkMatch = part.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/);
    if (linkMatch) {
      return (
        <a
          key={key}
          href={linkMatch[2]}
          target="_blank"
          rel="noopener noreferrer"
          className="underline font-bold text-[#141414] hover:text-[var(--accent-sky)]"
        >
          {linkMatch[1]}
        </a>
      );
    }
    return <span key={key}>{part}</span>;
  });
}

function FormattedMessage({ text }) {
  const lines = String(text || '').split('\n');
  const blocks = [];
  let listItems = [];

  const flushList = (key) => {
    if (listItems.length > 0) {
      blocks.push(
        <ul key={`ul-${key}`} className="list-disc pl-4 space-y-1 my-1.5">
          {listItems.map((item, i) => (
            <li key={i} className="leading-relaxed">
              {renderInline(item, `li-${key}-${i}`)}
            </li>
          ))}
        </ul>
      );
      listItems = [];
    }
  };

  lines.forEach((rawLine, idx) => {
    const trimmed = rawLine.trim();
    if (!trimmed) {
      flushList(idx);
      return;
    }
    if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
      listItems.push(trimmed.slice(2));
      return;
    }
    flushList(idx);
    blocks.push(
      <p key={`p-${idx}`} className="leading-relaxed">
        {renderInline(trimmed, `p-${idx}`)}
      </p>
    );
  });

  flushList('end');
  return <div className="space-y-1.5 text-xs sm:text-[13px] font-sans-body text-[#141414]">{blocks}</div>;
}

function SourceList({ sources }) {
  const [expanded, setExpanded] = useState(false);
  if (!sources || sources.length === 0) return null;

  return (
    <div className="mt-2.5 pt-2 border-t border-[#141414]/15">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="w-full flex items-center justify-between text-[11px] font-sans-body font-bold text-[#141414] cursor-pointer hover:opacity-75"
      >
        <span className="inline-flex items-center gap-1.5">
          <FileText className="w-3.5 h-3.5" />
          Sources ({sources.length})
        </span>
        {expanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
      </button>

      {expanded && (
        <div className="mt-2 space-y-2">
          {sources.map((src, idx) => {
            const typeMeta = SOURCE_TYPE_META[src.source_type] || SOURCE_TYPE_META.website;
            const scorePct = Math.round((src.score || 0) * 100);
            return (
              <div
                key={`${src.source_name}-${src.page ?? 'na'}-${idx}`}
                className="p-2.5 rounded-xl bg-[var(--bg)] border border-[#141414] text-[11px] font-sans-body"
              >
                <div className="flex items-center justify-between gap-2 mb-1">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span
                      className={`shrink-0 px-1.5 py-0.5 rounded-full border border-[#141414] text-[9px] font-extrabold ${typeMeta.bg} text-[#141414]`}
                    >
                      {typeMeta.label}
                    </span>
                    <span className="font-bold text-[#141414] truncate">{src.title}</span>
                  </div>
                  <span className="shrink-0 font-bold tabular-nums text-[var(--text-muted)]">
                    {scorePct}%
                  </span>
                </div>
                {src.page && (
                  <p className="text-[10px] font-semibold text-[var(--text-muted)] mb-0.5">
                    Page {src.page}
                  </p>
                )}
                <p className="text-[10px] text-[var(--text-muted)] leading-snug line-clamp-3">
                  {src.snippet}
                </p>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

const STORAGE_KEY = 'hot_chatbot_history_v1';
const MAX_PERSISTED_MESSAGES = 40;

function loadPersistedMessages() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [WELCOME_MESSAGE];
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed) && parsed.length > 0) {
      return parsed.slice(-MAX_PERSISTED_MESSAGES).map((m) => ({ ...m, streaming: false }));
    }
  } catch {
    // Ignore storage errors (private mode / quota)
  }
  return [WELCOME_MESSAGE];
}

export default function ChatbotWidget() {
  const [isOpen, setIsOpen] = useState(false);
  const [messages, setMessages] = useState(() => loadPersistedMessages());
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);

  const [health, setHealth] = useState(null);
  const [backendOffline, setBackendOffline] = useState(false);

  const [documents, setDocuments] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [uploadToast, setUploadToast] = useState(null);

  const messagesEndRef = useRef(null);
  const fileInputRef = useRef(null);
  const inputRef = useRef(null);
  const abortControllerRef = useRef(null);
  const nextMsgIdRef = useRef(100);

  useEffect(() => {
    try {
      const toSave = messages
        .filter((m) => !m.streaming)
        .slice(-MAX_PERSISTED_MESSAGES);
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(toSave));
    } catch {
      // Ignore storage quota or private-mode errors
    }
  }, [messages]);

  const createMessageId = (prefix) => {
    nextMsgIdRef.current += 1;
    return `${prefix}-${nextMsgIdRef.current}`;
  };

  const refreshDocumentsAndHealth = useCallback(async () => {
    try {
      const [h, d] = await Promise.all([fetchChatbotHealth(), fetchDocuments()]);
      setHealth(h);
      setDocuments(d.documents || []);
      setBackendOffline(false);
    } catch {
      setBackendOffline(true);
    }
  }, []);

  useEffect(() => {
    if (!isOpen) return undefined;
    let cancelled = false;

    Promise.all([fetchChatbotHealth(), fetchDocuments()])
      .then(([h, d]) => {
        if (!cancelled) {
          setHealth(h);
          setDocuments(d.documents || []);
          setBackendOffline(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setHealth(null);
          setBackendOffline(true);
        }
      });

    const timer = setTimeout(() => inputRef.current?.focus(), 120);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const handleEsc = (e) => {
      if (e.key === 'Escape') setIsOpen(false);
    };
    window.addEventListener('keydown', handleEsc);
    return () => window.removeEventListener('keydown', handleEsc);
  }, [isOpen]);

  useEffect(() => {
    if (messages.length > 1 || sending) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, sending]);

  useEffect(() => {
    if (!uploadToast) return undefined;
    const timer = setTimeout(() => setUploadToast(null), 4000);
    return () => clearTimeout(timer);
  }, [uploadToast]);

  const handleSend = async (overrideText) => {
    const query = (overrideText ?? input).trim();
    if (!query || sending) return;

    const userMsg = {
      id: createMessageId('user'),
      role: 'user',
      content: query,
    };
    const botId = createMessageId('bot');

    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setSending(true);

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const historyForApi = messages
        .filter((m) => m.id !== 'welcome')
        .slice(-4)
        .map((m) => ({ role: m.role, content: m.content }));

      // StrictMode-safe pure updater
      const upsertBot = (updater) => {
        setMessages((prev) => {
          if (!prev.some((m) => m.id === botId)) {
            return [...prev, updater({ id: botId, role: 'assistant', content: '', sources: [], followUps: [] })];
          }
          return prev.map((m) => (m.id === botId ? updater(m) : m));
        });
      };

      await streamChatMessage({
        message: query,
        history: historyForApi,
        signal: controller.signal,
        onEvent: (event) => {
          if (event.type === 'meta') {
            setBackendOffline(false);
            upsertBot((msg) => ({
              ...msg,
              mode: event.mode,
              confidence: event.confidence,
              model: event.model,
              sources: event.sources || [],
              followUps: event.follow_up_suggestions || [],
              note: event.note,
              streaming: event.mode === 'rag',
            }));
          } else if (event.type === 'token') {
            upsertBot((msg) => ({
              ...msg,
              content: (msg.content || '') + (event.text || ''),
              streaming: true,
            }));
          } else if (event.type === 'done') {
            upsertBot((msg) => ({
              ...msg,
              mode: event.mode || msg.mode,
              content: event.answer || msg.content,
              latencyMs: event.latency_ms,
              note: event.note ?? msg.note,
              streaming: false,
            }));
          } else if (event.type === 'error') {
            upsertBot((msg) => ({
              ...msg,
              mode: 'fallback',
              content: event.detail || 'Something went wrong while generating an answer.',
              streaming: false,
            }));
          }
        },
      });
    } catch (err) {
      if (err?.name === 'AbortError') return;
      setBackendOffline(true);
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== botId),
        {
          id: createMessageId('err'),
          role: 'assistant',
          mode: 'fallback',
          content:
            'The assistant is temporarily unavailable right now. Please try again in a moment, or reach out to **healthotech@vitbhopal.ac.in** directly.',
          sources: [],
          followUps: [],
        },
      ]);
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
        setSending(false);
      }
    }
  };

  const handleFileUpload = async (file) => {
    if (!file || uploading) return;
    const lower = file.name.toLowerCase();
    if (!lower.endsWith('.pdf') && !lower.endsWith('.txt') && !lower.endsWith('.docx')) {
      setUploadToast({ type: 'error', text: 'Only PDF, TXT, and DOCX files are supported.' });
      return;
    }

    setUploading(true);
    setUploadToast(null);
    try {
      const res = await uploadDocument(file);
      const doc = res.document;
      setUploadToast({ type: 'success', text: `Attached ${doc.filename}` });
      setMessages((prev) => [
        ...prev,
        {
          id: createMessageId('upload'),
          role: 'assistant',
          mode: 'greeting',
          content: `Attached **${doc.filename}** (${doc.chunk_count} ${doc.chunk_count === 1 ? 'section' : 'sections'}). Ask me anything about it!`,
          sources: [],
          followUps: [`Summarize ${doc.filename}`, 'What are the key points in the uploaded document?'],
        },
      ]);
      await refreshDocumentsAndHealth();
      inputRef.current?.focus();
    } catch (err) {
      setUploadToast({ type: 'error', text: err.message || 'Upload failed.' });
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleDeleteDoc = async (docId, filename) => {
    setUploadToast(null);
    try {
      await deleteDocument(docId);
      setUploadToast({ type: 'success', text: `Removed ${filename}` });
      await refreshDocumentsAndHealth();
    } catch (err) {
      setUploadToast({ type: 'error', text: err.message || 'Could not remove file.' });
    }
  };

  const statusInfo = backendOffline
    ? { dot: 'bg-rose-500', label: 'Offline' }
    : health?.ollama_available && health?.ollama_model_installed
    ? { dot: 'bg-emerald-500', label: 'Online' }
    : health?.embedding_ready
    ? { dot: 'bg-amber-400', label: 'Ready' }
    : { dot: 'bg-sky-400', label: 'Connecting...' };

  const uploadedDocs = documents.filter((d) => !d.is_bundled);
  const lastMessage = messages[messages.length - 1];

  return (
    <>
      {/* Floating Chat Launcher (Bottom-Left so it never collides with ScrollToTop on right) */}
      <motion.button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        whileHover={{ scale: 1.05 }}
        whileTap={{ scale: 0.95 }}
        aria-label={isOpen ? 'Close Health-O-Tech AI Assistant' : 'Open Health-O-Tech AI Assistant'}
        aria-expanded={isOpen}
        className="fixed bottom-6 left-6 z-40 h-12 px-4 rounded-full bg-[var(--accent-lavender)] border-2 border-[#141414] text-[#141414] shadow-[4px_4px_0px_#141414] flex items-center gap-2 font-display font-extrabold text-xs sm:text-sm cursor-pointer nb-interactive"
      >
        {isOpen ? <X className="w-5 h-5" /> : <Bot className="w-5 h-5" />}
        <span className="hidden sm:inline">{isOpen ? 'Close AI' : 'Ask AI'}</span>
      </motion.button>

      {/* Floating Neo-Brutalist Chat Panel (supports drag-and-drop PDF/TXT/DOCX anywhere inside) */}
      <AnimatePresence>
        {isOpen && (
          <motion.section
            role="dialog"
            aria-label="Health-O-Tech AI Assistant"
            initial={{ opacity: 0, y: 18, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 18, scale: 0.96 }}
            transition={{ duration: 0.22, ease: [0.25, 1, 0.5, 1] }}
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget)) {
                setDragActive(false);
              }
            }}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              const file = e.dataTransfer.files?.[0];
              if (file) handleFileUpload(file);
            }}
            className="fixed bottom-20 left-3 sm:left-6 z-50 w-[calc(100vw-24px)] sm:w-[410px] h-[min(600px,calc(100vh-110px))] nb-card bg-white flex flex-col overflow-hidden"
          >
            {/* Header */}
            <header className="px-4 py-3 bg-[var(--accent-mint)] border-b-2 border-[#141414] flex items-center justify-between gap-2 shrink-0">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="w-9 h-9 nb-icon-circle bg-white flex items-center justify-center shrink-0">
                  <Sparkles className="w-4 h-4 text-[#141414]" />
                </div>
                <div className="min-w-0">
                  <h2 className="font-display font-extrabold text-sm text-[#141414] leading-tight truncate">
                    Health-O-Tech AI
                  </h2>
                  <div className="inline-flex items-center gap-1.5 mt-0.5 px-2 py-0.5 rounded-full bg-white/95 border border-[#141414] text-[10px] font-sans-body font-bold text-[#141414]">
                    <span className={`w-2 h-2 rounded-full border border-[#141414]/60 shrink-0 ${statusInfo.dot}`} />
                    <span className="truncate">{statusInfo.label}</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  onClick={() => {
                    if (abortControllerRef.current) {
                      abortControllerRef.current.abort();
                      abortControllerRef.current = null;
                    }
                    setSending(false);
                    setMessages([WELCOME_MESSAGE]);
                    try {
                      window.localStorage.removeItem(STORAGE_KEY);
                    } catch {
                      // Ignore storage errors
                    }
                  }}
                  title="Reset conversation"
                  aria-label="Reset conversation"
                  className="w-8 h-8 rounded-full bg-white border-2 border-[#141414] shadow-[2px_2px_0px_#141414] flex items-center justify-center nb-interactive-sm cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5 text-[#141414]" />
                </button>
                <button
                  type="button"
                  onClick={() => setIsOpen(false)}
                  aria-label="Close chat"
                  className="w-8 h-8 rounded-full bg-white border-2 border-[#141414] shadow-[2px_2px_0px_#141414] flex items-center justify-center nb-interactive-sm cursor-pointer"
                >
                  <X className="w-4 h-4 text-[#141414]" />
                </button>
              </div>
            </header>

            {/* Message Feed */}
            <div className="relative flex-1 overflow-y-auto px-3.5 py-3.5 space-y-3 bg-[var(--bg)]">
              {/* Drag-and-Drop Overlay */}
              {dragActive && (
                <div className="absolute inset-2 z-20 rounded-2xl bg-[var(--accent-mint)]/90 border-2 border-dashed border-[#141414] flex flex-col items-center justify-center text-center p-4 pointer-events-none">
                  <div className="w-12 h-12 mb-2 nb-icon-circle bg-white flex items-center justify-center">
                    <FileUp className="w-6 h-6 text-[#141414]" />
                  </div>
                  <p className="font-display font-extrabold text-sm text-[#141414]">
                    Drop PDF, TXT, or DOCX here
                  </p>
                  <p className="font-sans-body text-xs font-semibold text-[#141414]/80 mt-0.5">
                    It will be added right to your chat
                  </p>
                </div>
              )}

              {messages.map((msg) => {
                const isUser = msg.role === 'user';
                const meta = MODE_META[msg.mode] || MODE_META.rag;

                return (
                  <div
                    key={msg.id}
                    className={`flex flex-col ${isUser ? 'items-end' : 'items-start'}`}
                  >
                    {!isUser && (
                      <div className="flex items-center gap-1.5 mb-1 px-1">
                        <span
                          className={`text-[9px] font-sans-body font-extrabold uppercase tracking-wider px-2 py-0.5 rounded-full border border-[#141414] ${meta.bg} text-[#141414]`}
                        >
                          {meta.label}
                        </span>
                        {typeof msg.confidence === 'number' && msg.confidence > 0 && msg.mode !== 'greeting' && (
                          <span className="text-[9px] font-sans-body font-bold text-[var(--text-muted)] tabular-nums">
                            {Math.round(msg.confidence * 100)}% match
                          </span>
                        )}
                      </div>
                    )}

                    <div
                      className={`max-w-[90%] rounded-2xl border-2 border-[#141414] px-3.5 py-2.5 shadow-[2px_2px_0px_#141414] ${
                        isUser
                          ? 'bg-[var(--accent-lavender)] text-[#141414]'
                          : 'bg-white text-[#141414]'
                      }`}
                    >
                      {isUser ? (
                        <p className="text-xs sm:text-[13px] font-sans-body font-semibold leading-relaxed whitespace-pre-wrap">
                          {msg.content}
                        </p>
                      ) : (
                        <>
                          {msg.content ? (
                            <FormattedMessage text={msg.content} />
                          ) : (
                            <div className="flex items-center gap-1.5 py-0.5">
                              <span className="w-2 h-2 rounded-full bg-[var(--accent-mint)] border border-[#141414] animate-bounce" />
                              <span
                                className="w-2 h-2 rounded-full bg-[var(--accent-sky)] border border-[#141414] animate-bounce"
                                style={{ animationDelay: '0.12s' }}
                              />
                              <span
                                className="w-2 h-2 rounded-full bg-[var(--accent-lavender)] border border-[#141414] animate-bounce"
                                style={{ animationDelay: '0.24s' }}
                              />
                              <span className="text-[11px] font-sans-body font-bold text-[var(--text-muted)] ml-1">
                                Drafting answer...
                              </span>
                            </div>
                          )}
                          {msg.note && msg.mode === 'rag_no_llm' && (
                            <p className="mt-2 text-[10px] font-sans-body font-semibold text-[#141414] bg-[var(--accent-amber)]/45 border border-[#141414] rounded-lg px-2 py-1">
                              {msg.note}
                            </p>
                          )}
                          <SourceList sources={msg.sources} />
                        </>
                      )}
                    </div>
                  </div>
                );
              })}

              {/* Quick Suggestions */}
              {!sending && lastMessage?.role === 'assistant' && lastMessage.followUps?.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {lastMessage.followUps.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => handleSend(prompt)}
                      className="text-[11px] font-sans-body font-bold px-2.5 py-1 rounded-full bg-white border border-[#141414] shadow-[1px_1px_0px_#141414] text-[#141414] hover:bg-[var(--accent-mint)] transition-colors cursor-pointer text-left"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              )}

              {/* Thinking Indicator (only before meta/sources arrive) */}
              {sending && !messages.some((m) => m.streaming) && (
                <div className="flex items-start">
                  <div className="rounded-2xl border-2 border-[#141414] bg-white px-3.5 py-2.5 shadow-[2px_2px_0px_#141414] flex items-center gap-1.5">
                    <span className="w-2 h-2 rounded-full bg-[var(--accent-mint)] border border-[#141414] animate-bounce" />
                    <span
                      className="w-2 h-2 rounded-full bg-[var(--accent-sky)] border border-[#141414] animate-bounce"
                      style={{ animationDelay: '0.12s' }}
                    />
                    <span
                      className="w-2 h-2 rounded-full bg-[var(--accent-lavender)] border border-[#141414] animate-bounce"
                      style={{ animationDelay: '0.24s' }}
                    />
                    <span className="text-[11px] font-sans-body font-bold text-[var(--text-muted)] ml-1">
                      Searching...
                    </span>
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>

            {/* Bottom Composer with Built-In File Upload Chips & Paperclip Button */}
            <div className="bg-white border-t-2 border-[#141414] shrink-0">
              {/* Inline Uploaded Document Chips (only shown when user has uploaded files) */}
              {uploadedDocs.length > 0 && (
                <div className="px-3 pt-2 pb-0.5 flex items-center gap-1.5 overflow-x-auto">
                  {uploadedDocs.map((doc) => {
                    const typeMeta = SOURCE_TYPE_META[doc.file_type] || SOURCE_TYPE_META.txt;
                    return (
                      <div
                        key={doc.doc_id}
                        className="inline-flex items-center gap-1.5 pl-1.5 pr-1 py-0.5 rounded-full bg-[var(--bg)] border border-[#141414] text-[10px] font-sans-body font-bold text-[#141414] shrink-0 max-w-[200px]"
                        title={`${doc.filename} (${doc.chunk_count} sections)`}
                      >
                        <span
                          className={`px-1.5 py-0.5 rounded-full border border-[#141414] text-[8px] font-extrabold ${typeMeta.bg}`}
                        >
                          {typeMeta.label}
                        </span>
                        <span className="truncate">{doc.filename}</span>
                        <button
                          type="button"
                          onClick={() => handleDeleteDoc(doc.doc_id, doc.filename)}
                          aria-label={`Remove ${doc.filename}`}
                          className="w-4 h-4 rounded-full hover:bg-[var(--accent-rose)] flex items-center justify-center cursor-pointer shrink-0"
                        >
                          <X className="w-2.5 h-2.5" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}

              {/* Subtle Upload Status Toast */}
              {uploadToast && (
                <div className="px-3 pt-2">
                  <div
                    className={`px-2.5 py-1 rounded-full border border-[#141414] inline-flex items-center gap-1.5 text-[10px] font-sans-body font-bold text-[#141414] ${
                      uploadToast.type === 'success'
                        ? 'bg-[var(--accent-mint)]/55'
                        : 'bg-[var(--accent-rose)]/55'
                    }`}
                  >
                    {uploadToast.type === 'success' ? (
                      <CheckCircle2 className="w-3 h-3 shrink-0" />
                    ) : (
                      <AlertCircle className="w-3 h-3 shrink-0" />
                    )}
                    <span className="truncate">{uploadToast.text}</span>
                  </div>
                </div>
              )}

              {/* Message / Search Bar with Built-In Paperclip Upload */}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  handleSend();
                }}
                className="p-3 flex items-center gap-2"
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.txt,.docx"
                  onChange={(e) => handleFileUpload(e.target.files?.[0])}
                  className="hidden"
                />
                <button
                  type="button"
                  disabled={uploading}
                  onClick={() => fileInputRef.current?.click()}
                  title="Attach PDF, TXT, or DOCX"
                  aria-label="Attach PDF, TXT, or DOCX document"
                  className="w-10 h-10 shrink-0 rounded-full bg-[var(--bg)] border-2 border-[#141414] shadow-[2px_2px_0px_#141414] flex items-center justify-center text-[#141414] hover:bg-[var(--accent-sky)] nb-interactive-sm cursor-pointer disabled:opacity-50"
                >
                  {uploading ? (
                    <RefreshCw className="w-4 h-4 animate-spin" />
                  ) : (
                    <Paperclip className="w-4 h-4" />
                  )}
                </button>
                <textarea
                  ref={inputRef}
                  rows={1}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      handleSend();
                    }
                  }}
                  placeholder={uploading ? 'Uploading document...' : 'Ask or drop a PDF, TXT, DOCX...'}
                  aria-label="Chat message"
                  className="flex-1 resize-none max-h-24 px-3.5 py-2.5 nb-input text-xs sm:text-sm font-sans-body leading-snug"
                />
                <button
                  type="submit"
                  disabled={sending || !input.trim()}
                  aria-label="Send message"
                  className="w-10 h-10 shrink-0 rounded-full bg-[var(--accent-mint)] border-2 border-[#141414] shadow-[2px_2px_0px_#141414] flex items-center justify-center text-[#141414] nb-interactive-sm cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
                >
                  <Send className="w-4 h-4" />
                </button>
              </form>
            </div>
          </motion.section>
        )}
      </AnimatePresence>
    </>
  );
}
