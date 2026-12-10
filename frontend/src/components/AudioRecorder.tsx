import { useRef, useState } from 'react'
import Icon from './Icon'
import { canCaptureMeeting, NoSharedAudioError, startMeetingCapture } from '../lib/meetingCapture'

async function fingerprint(text: string): Promise<string> {
  if (!crypto.subtle) return text.replace(/[^A-Za-z0-9_-]/g, '_').slice(0, 60)
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return [...new Uint8Array(digest)].slice(0, 16).map(b => b.toString(16).padStart(2, '0')).join('')
}

const CHUNK_SIZE = 1024 * 1024 * 5 // 5MB (server accepts up to MAX_CHUNK_MB, 8 by default)

interface AudioRecorderProps {
  disabled?: boolean
  onAudioAvailable?: (available: boolean, blob?: Blob) => void
  onJobStarted?: (jobId: string) => void
  statusText: string
  setStatusText: (text: string) => void
  identifySpeakers?: boolean
}

export default function AudioRecorder({ disabled = false, onAudioAvailable, onJobStarted, statusText, setStatusText, identifySpeakers = false }: AudioRecorderProps) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const audioChunksRef = useRef<BlobPart[]>([])

  const [audioBlob, setAudioBlob] = useState<Blob | null>(null)
  const [audioUrl, setAudioUrl] = useState<string>('')
  const [uploadProgress, setUploadProgress] = useState<number>(-1)
  const [isRecording, setIsRecording] = useState(false)
  const [isUploading, setIsUploading] = useState(false)
  const uploadIdRef = useRef<string>('')
  // Cancelar aborta las peticiones en vuelo y detiene el bucle de subida.
  const abortRef = useRef<AbortController | null>(null)

  // ── Recording ────────────────────────────────────────────────────────────

  const showMeetingCapture = canCaptureMeeting()

  const startRecording = async (source: 'mic' | 'meeting' = 'mic') => {
    let releaseSource = () => {}
    try {
      let stream: MediaStream
      let withoutMic = false
      if (source === 'meeting') {
        const capture = await startMeetingCapture(stopRecording)
        stream = capture.stream
        withoutMic = capture.withoutMic
        releaseSource = capture.stop
      } else {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true })
        releaseSource = () => stream.getTracks().forEach(t => t.stop())
      }

      const mimeTypes = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']
      const mimeType = mimeTypes.find(t => MediaRecorder.isTypeSupported(t)) || 'audio/webm'

      const recorder = new MediaRecorder(stream, { mimeType })
      mediaRecorderRef.current = recorder
      audioChunksRef.current = []

      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) audioChunksRef.current.push(e.data)
      }

      recorder.onstop = () => {
        releaseSource()
        const blob = new Blob(audioChunksRef.current, { type: mimeType })
        const url = URL.createObjectURL(blob)
        setAudioBlob(blob)
        setAudioUrl(url)
        setStatusText('Grabación lista.')
        setIsRecording(false)
        onAudioAvailable?.(true, blob)
      }

      recorder.start(1000)
      setIsRecording(true)
      setStatusText(
        source === 'meeting'
          ? withoutMic
            ? 'Grabando la reunión (sin tu micrófono: solo se oye a los demás)…'
            : 'Grabando la reunión y tu micrófono…'
          : 'Grabando…'
      )
    } catch (err) {
      releaseSource()
      if (err instanceof NoSharedAudioError) {
        alert('No se compartió el audio. Elige la pestaña de la reunión y activa «Compartir también el audio de la pestaña».')
      } else if (err instanceof DOMException && err.name === 'NotAllowedError' && source === 'meeting') {
        setStatusText('Grabación de reunión cancelada.')
      } else {
        alert(source === 'meeting' ? 'No se pudo capturar la reunión.' : 'No se pudo acceder al micrófono. Verifica los permisos.')
      }
    }
  }

  const stopRecording = () => {
    if (mediaRecorderRef.current?.state === 'recording') {
      mediaRecorderRef.current.stop()
    }
  }

  // ── File upload (chunked) ────────────────────────────────────────────────

  const uploadChunks = async (file: Blob, filename: string) => {
    const totalChunks = Math.ceil(file.size / CHUNK_SIZE)
    const ext = (file instanceof File ? file.name.split('.').pop() : null) || 'webm'
    // Same file → same id, so an interrupted upload can resume where it stopped.
    const sessionId = file instanceof File
      ? `f-${await fingerprint(`${file.name}|${file.size}|${file.lastModified}`)}`
      : `r-${Date.now()}-${Math.random().toString(36).slice(2)}`
    uploadIdRef.current = sessionId
    const controller = new AbortController()
    abortRef.current = controller
    const { signal } = controller

    setIsUploading(true)
    setUploadProgress(0)
    setStatusText(`Subiendo (0/${totalChunks} partes)…`)

    try {
      const MAX_CONCURRENCY = 4
      const MAX_RETRIES = 3
      let completedChunks = 0

      // Skip the chunks the server already has from a previous attempt
      const received = new Set<number>()
      try {
        const st = await fetch(`/api/upload-status/${sessionId}`, { signal })
        if (st.ok) (await st.json()).received.forEach((i: number) => received.add(i))
      } catch { /* no resume info: upload everything */ }
      // The last chunk may have been cut mid-write: always re-send it.
      received.delete(totalChunks - 1)
      completedChunks = [...received].filter(i => i < totalChunks).length

      // Helper function to upload a single chunk with retries
      const uploadSingleChunk = async (i: number, retries = 0): Promise<void> => {
        const start = i * CHUNK_SIZE
        const chunkBlob = file.slice(start, Math.min(start + CHUNK_SIZE, file.size))

        const fd = new FormData()
        fd.append('chunk', new File([chunkBlob], `chunk_${i}`, { type: file.type }))
        fd.append('chunkIndex', String(i))
        fd.append('totalChunks', String(totalChunks))
        fd.append('uploadId', sessionId)
        fd.append('nombre', filename)
        fd.append('modo', 'resumen')
        fd.append('extension', ext)
        if (identifySpeakers) fd.append('identifySpeakers', 'true')

        try {
          const res = await fetch('/api/upload-chunk', { method: 'POST', body: fd, signal })
          if (!res.ok) throw new Error(`Status ${res.status}`)

          // Increment completed and update UI
          completedChunks++
          const progress = Math.round((completedChunks / totalChunks) * 100)
          setUploadProgress(progress)
          setStatusText(`Subiendo (${completedChunks}/${totalChunks} partes)…`)
        } catch (err: any) {
          if (signal.aborted) throw err
          if (retries < MAX_RETRIES) {
            console.warn(`Retry ${retries + 1} for chunk ${i} due to: ${err.message}`)
            // Exponential backoff buffer
            await new Promise(resolve => setTimeout(resolve, 1000 * Math.pow(2, retries)))
            return uploadSingleChunk(i, retries + 1)
          }
          throw new Error(`Error en chunk ${i + 1} tras ${MAX_RETRIES} intentos`)
        }
      }

      // Concurrency Queue
      let currentChunkIndex = 0
      const workers = Array(MAX_CONCURRENCY).fill(null).map(async () => {
        while (currentChunkIndex < totalChunks && !signal.aborted) {
          const idx = currentChunkIndex++
          if (received.has(idx)) continue
          await uploadSingleChunk(idx)
        }
      })

      // Wait for all chunks to finish uploading
      await Promise.all(workers)
      if (signal.aborted) return

      setStatusText('Finalizando subida…')
      const completeForm = new FormData()
      completeForm.append('uploadId', sessionId)

      const completeRes = await fetch('/api/upload-complete', { method: 'POST', body: completeForm, signal })
      const completeData = await completeRes.json()

      if (completeData.job_id) {
        setStatusText('Procesando en el servidor…')
        onJobStarted?.(completeData.job_id)
      } else {
        throw new Error(completeData.error || 'Error al completar la subida')
      }
    } catch (error: any) {
      // Cancelada por el usuario: handleCancelUpload ya limpió la interfaz y avisó al servidor.
      if (signal.aborted) return
      // Staged chunks are kept: selecting the same file again resumes instead of starting over.
      // Se libera el audio para reactivar «Cargar archivo» y poder reanudar.
      setAudioUrl(prev => {
        if (prev) URL.revokeObjectURL(prev)
        return ''
      })
      setAudioBlob(null)
      onAudioAvailable?.(false)
      setStatusText(`Error: ${error.message}. Vuelve a seleccionar el archivo para reanudar.`)
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null
        setIsUploading(false)
        setUploadProgress(-1)
        uploadIdRef.current = ''
      }
    }
  }

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    e.target.value = ''

    // Show local preview immediately
    const url = URL.createObjectURL(file)
    setAudioBlob(file)
    setAudioUrl(url)
    onAudioAvailable?.(true, file)

    if (file.size > CHUNK_SIZE) {
      // Large files go through chunked upload → job polling
      const nombre = file.name.replace(/\.[^/.]+$/, '')
      await uploadChunks(file, nombre)
    } else {
      setStatusText(`Archivo cargado: ${file.name}`)
    }
  }

  const handleDelete = () => {
    if (audioUrl) URL.revokeObjectURL(audioUrl)
    setAudioBlob(null)
    setAudioUrl('')
    setStatusText('Grabación eliminada.')
    onAudioAvailable?.(false)
  }

  const handleCancelUpload = async () => {
    const uploadId = uploadIdRef.current
    // Primero se detiene la transferencia; si no, el bucle seguiría subiendo y acabaría procesando el audio.
    abortRef.current?.abort()
    abortRef.current = null
    uploadIdRef.current = ''
    setIsUploading(false)
    setUploadProgress(-1)
    // Se libera el audio para poder elegir otro archivo o reanudar este.
    setAudioUrl(prev => {
      if (prev) URL.revokeObjectURL(prev)
      return ''
    })
    setAudioBlob(null)
    onAudioAvailable?.(false)
    setStatusText('Subida cancelada.')
    if (uploadId) {
      const fd = new FormData()
      fd.append('uploadId', uploadId)
      await fetch('/api/upload-cancel', { method: 'POST', body: fd }).catch(() => { })
    }
  }

  return (
    <section className={`card recorder-section ${disabled ? 'disabled' : ''}`} aria-labelledby="recorderTitle">
      <h2 id="recorderTitle" className="section-title">Grabación de audio</h2>

      <div className="button-group">
        <button
          type="button"
          className="btn btn-record"
          onClick={() => startRecording('mic')}
          disabled={disabled || isRecording || isUploading || !!audioBlob}
        >
          <Icon name="mic" />
          Grabar
        </button>
        {showMeetingCapture && (
          <button
            type="button"
            className="btn btn-meeting"
            onClick={() => startRecording('meeting')}
            disabled={disabled || isRecording || isUploading || !!audioBlob}
            title="Graba el audio de la pestaña de Teams, Zoom o Meet junto con tu micrófono. Al compartir, elige la pestaña de la reunión y activa «Compartir audio»."
          >
            <Icon name="monitor" />
            Grabar reunión
          </button>
        )}
        <button
          type="button"
          className="btn btn-stop"
          onClick={stopRecording}
          disabled={disabled || !isRecording}
        >
          <Icon name="stop" />
          Detener
        </button>
        <button
          type="button"
          className="btn btn-upload"
          onClick={() => fileInputRef.current?.click()}
          disabled={disabled || isRecording || isUploading || !!audioBlob}
        >
          <Icon name="upload" />
          Cargar archivo
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept="audio/*"
          onChange={handleFileUpload}
          style={{ display: 'none' }}
        />
        {isUploading && (
          <button type="button" className="btn btn-cancel" onClick={handleCancelUpload}>
            <Icon name="x" />
            Cancelar
          </button>
        )}
        {audioBlob && !isRecording && !isUploading && (
          <>
            <button type="button" className="btn btn-download" onClick={() => {
              const a = document.createElement('a')
              a.href = audioUrl
              a.download = 'grabacion.webm'
              a.click()
            }} disabled={disabled}>
              <Icon name="download" />
              Descargar
            </button>
            <button type="button" className="btn btn-delete" onClick={handleDelete} disabled={disabled}>
              <Icon name="trash" />
              Eliminar
            </button>
          </>
        )}
      </div>

      {uploadProgress >= 0 && (
        <div className="upload-progress">
          <div className="progress-bar">
            <div className="progress-fill" style={{ width: `${uploadProgress}%` }} />
          </div>
          <span className="progress-text">{uploadProgress}%</span>
        </div>
      )}

      {audioUrl && !isRecording && (
        <audio controls src={audioUrl} className="audio-preview" />
      )}

      {statusText && (
        <p className={`status-message${statusText.startsWith('Error') ? ' status-error' : ''}`} role="status">{statusText}</p>
      )}
    </section>
  )
}
