import { useEffect, useRef, useState } from 'react'
import { marked } from 'marked'
import Icon from './Icon'

interface Message {
  role: 'user' | 'assistant'
  content: string
}

interface ChatPanelProps {
  isOpen: boolean
  onClose: () => void
  transcription: string
  summaries: Record<string, string>
  jobId: string
}

export default function ChatPanel({ isOpen, onClose, transcription, summaries, jobId }: ChatPanelProps) {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const [includeTranscription, setIncludeTranscription] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const loadedJobRef = useRef<string>('')

  // Load conversation history from DB when jobId changes
  useEffect(() => {
    if (!jobId || jobId === loadedJobRef.current) return
    loadedJobRef.current = jobId
    setMessages([])

    fetch(`/api/conversations/${jobId}`)
      .then(r => r.ok ? r.json() : [])
      .then((history: Message[]) => setMessages(history))
      .catch(() => {})
  }, [jobId])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const persistMessage = (role: 'user' | 'assistant', content: string) => {
    if (!jobId) return
    fetch('/api/conversations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: jobId, role, content }),
    }).catch(() => {})
  }

  // The field grows with its content (up to the CSS max-height, then it scrolls) and shrinks back when emptied
  useEffect(() => {
    const el = inputRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [input, isOpen])

  const handleSend = async () => {
    const msg = input.trim()
    if (!msg || isStreaming) return

    if (!transcription && Object.keys(summaries).length === 0) {
      alert('No hay transcripción disponible. Procesa un audio primero.')
      return
    }

    const userMsg: Message = { role: 'user', content: msg }
    const history = [...messages, userMsg]
    setMessages(history)
    setInput('')
    persistMessage('user', msg)

    setIsStreaming(true)
    const aiMsg: Message = { role: 'assistant', content: '' }
    setMessages([...history, aiMsg])

    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job_id: jobId, message: msg, history, include_transcription: includeTranscription }),
      })

      if (!res.body) throw new Error('No stream body')

      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let fullText = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        fullText += decoder.decode(value, { stream: true })
        setMessages(prev => {
          const updated = [...prev]
          updated[updated.length - 1] = { role: 'assistant', content: fullText }
          return updated
        })
      }

      persistMessage('assistant', fullText)
    } catch (err: any) {
      setMessages(prev => {
        const updated = [...prev]
        updated[updated.length - 1] = { role: 'assistant', content: `Error: ${err.message}` }
        return updated
      })
    } finally {
      setIsStreaming(false)
    }
  }

  const renderContent = (content: string) => {
    const html = marked.parse(content) as string
    return <div className="markdown-body" dangerouslySetInnerHTML={{ __html: html }} />
  }

  return (
    <div className={`chat-panel ${isOpen ? 'open' : ''}`}>
      <div className="chat-header">
        <span>Agente IA</span>
        <button className="btn-close" onClick={onClose} aria-label="Cerrar chat"><Icon name="x" /></button>
      </div>
      <div className="chat-messages">
        {messages.length === 0 && (
          <p className="chat-empty">
            {transcription
              ? 'Haz preguntas sobre la transcripción o cualquiera de los resúmenes generados.'
              : 'Procesa un audio para comenzar el chat.'}
          </p>
        )}
        {messages.map((msg, idx) => (
          <div key={idx} className={`msg-${msg.role}`}>
            {msg.role === 'assistant' ? renderContent(msg.content) : msg.content}
          </div>
        ))}
        <div ref={messagesEndRef} />
      </div>
      <label className="chat-context-option">
        <input
          type="checkbox"
          checked={includeTranscription}
          onChange={(e) => setIncludeTranscription(e.target.checked)}
        />
        Incluir la transcripción completa (más precisa, gasta más tokens)
      </label>
      <div className="chat-input-group">
        <textarea
          ref={inputRef}
          rows={1}
          className="chat-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              handleSend()
            }
          }}
          placeholder="Escribe un mensaje…"
          disabled={isStreaming}
        />
        <button className="btn btn-primary" onClick={handleSend} disabled={isStreaming || !input.trim()}>
          {isStreaming ? <Icon name="loader" spin /> : <Icon name="send" />}
          Enviar
        </button>
      </div>
    </div>
  )
}
