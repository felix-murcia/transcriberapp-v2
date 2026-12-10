import { useRef, useState } from 'react'
import Icon from './Icon'
import '../styles/transcript-import.css'

interface TranscriptImportProps {
  disabled?: boolean
  onImported: (text: string, filename: string, speakers: string[]) => void
}

const MAX_BYTES = 5 * 1024 * 1024

export default function TranscriptImport({ disabled = false, onImported }: TranscriptImportProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [message, setMessage] = useState('')
  const [isError, setIsError] = useState(false)

  const fail = (text: string) => {
    setIsError(true)
    setMessage(text)
  }

  const handleFile = async (file: File) => {
    setMessage('')
    if (file.size > MAX_BYTES) return fail('El archivo es demasiado grande (máximo 5 MB).')
    try {
      const content = await file.text()
      const res = await fetch('/api/parse-transcript', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filename: file.name, content }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) return fail(data.detail || 'No se pudo leer la transcripción.')
      setIsError(false)
      setMessage(`${file.name} importado${data.speakers.length ? ` · ${data.speakers.length} hablantes` : ''}`)
      onImported(data.text, file.name, data.speakers)
    } catch {
      fail('No se pudo leer el archivo.')
    }
  }

  return (
    <section className={`card ${disabled ? 'disabled' : ''}`} aria-labelledby="importTitle">
      <h2 className="section-title" id="importTitle">Importar transcripción</h2>
      <p className="import-hint">
        ¿Ya tienes la transcripción de Teams, Zoom o Meet? Súbela (.vtt, .srt o .txt) y te ahorras transcribir el audio; además conserva los nombres reales de cada persona.
      </p>
      <input
        ref={inputRef}
        type="file"
        accept=".vtt,.srt,.txt,text/vtt,text/plain"
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) handleFile(file)
          e.target.value = ''
        }}
      />
      <button className="btn btn-upload" disabled={disabled} onClick={() => inputRef.current?.click()}>
        <Icon name="upload" /> Importar transcripción
      </button>
      {message && <p className={`import-status${isError ? ' import-error' : ''}`} role="status">{message}</p>}
    </section>
  )
}
