import { useEffect, useRef, useState } from 'react'
import Header from '../components/Header'
import SessionSetup from '../components/SessionSetup'
import FormConfig from '../components/FormConfig'
import AudioRecorder from '../components/AudioRecorder'
import ResultsPanel from '../components/ResultsPanel'
import ChatPanel from '../components/ChatPanel'
import HistoryPanel from '../components/HistoryPanel'
import TranscriptImport from '../components/TranscriptImport'
import { AppProvider, useAppContext } from '../context/AppContext'
import Icon from '../components/Icon'
import { useHideOnScroll } from '../hooks/useHideOnScroll'

interface ProcessingResult {
  transcription: string
  summaries: Record<string, string>
  mode: string
  jobId: string
}

function MainAppContent() {
  useHideOnScroll()
  const { sessionName, setSessionName, setSessionInputValue } = useAppContext()

  const [showChat, setShowChat] = useState(false)
  const [showHistory, setShowHistory] = useState(false)
  const [hasAudio, setHasAudio] = useState(false)
  const [isProcessing, setIsProcessing] = useState(false)
  const [results, setResults] = useState<ProcessingResult | null>(null)
  const [email, setEmail] = useState('')
  const [modo, setModo] = useState('resumen')
  const [identifySpeakers, setIdentifySpeakers] = useState(false)
  const handleSetModo = (m: string) => { setModo(m); setStatusText('') }
  const [audioBlob, setAudioBlob] = useState<Blob | null>(null)
  const [statusText, setStatusText] = useState('')
  const [processedModes, setProcessedModes] = useState<Set<string>>(new Set())
  // transcription text available from history (no audio needed to re-summarize)
  const [historyTranscription, setHistoryTranscription] = useState<string | null>(null)
  // Transcription already obtained for the audio now loaded: other modes reuse it instead of uploading the audio again
  const [audioTranscription, setAudioTranscription] = useState<string | null>(null)

  const [activeMode, setActiveMode] = useState<string | null>(null)
  // failed job whose transcription is stored on the server: only the summary needs to be retried
  const [retryJobId, setRetryJobId] = useState<string | null>(null)
  // 'summary': la transcripción ya está guardada; 'audio': hay que volver a procesar el audio guardado
  const [retryKind, setRetryKind] = useState<'summary' | 'audio'>('summary')
  const pollingRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const isSessionActive = sessionName.length >= 5
  const modoAlreadyProcessed = processedModes.has(modo)
  const hasContent = hasAudio || historyTranscription !== null
  const canProcess = isSessionActive && hasContent && !isProcessing && !modoAlreadyProcessed

  // ── Polling ──────────────────────────────────────────────────────────────

  const pollJobStatus = (jobId: string) => {
    if (pollingRef.current) clearTimeout(pollingRef.current)

    const check = async () => {
      try {
        const res = await fetch(`/api/status/${jobId}`)
        if (res.status === 404) {  // the job no longer exists (deleted or cancelled): stop asking
          setIsProcessing(false)
          setStatusText('Error: el trabajo ya no existe')
          return
        }
        const data = await res.json()

        if (data.status === 'completed') {
          const resultMode = data.mode || modo
          if (data.transcription) setAudioTranscription(data.transcription)
          setResults(prev => {
            const prevSummaries = prev?.summaries || {}
            const newSummaries = { ...prevSummaries, [resultMode]: data.summary || '' }
            return {
              transcription: data.transcription || prev?.transcription || '',
              summaries: newSummaries,
              mode: resultMode,
              jobId,
            }
          })
          setIsProcessing(false)
          setStatusText('')
          setActiveMode(resultMode)
          setProcessedModes(prev => new Set(prev).add(resultMode))
          saveToDb({ transcription: data.transcription || '', summaries: { [resultMode]: data.summary || '' }, mode: resultMode, jobId }, jobId)
        } else if (data.status === 'failed') {
          setIsProcessing(false)
          setStatusText(`Error: ${data.error || 'El procesamiento falló'}`)
          setRetryJobId(jobId)
          setRetryKind(data.transcription ? 'summary' : 'audio')
        } else {
          const stageText = STAGE_TEXT[data.stage as string]
          if (stageText) setStatusText(stageText)
          pollingRef.current = setTimeout(check, 3000)
        }
      } catch {
        pollingRef.current = setTimeout(check, 5000)
      }
    }

    check()
  }

  const handleRetrySummary = async () => {
    if (!retryJobId) return
    const jobId = retryJobId
    setRetryJobId(null)
    setIsProcessing(true)
    setStatusText(
      retryKind === 'summary'
        ? 'Reintentando el resumen con la transcripción guardada…'
        : 'Reintentando con el audio guardado en el servidor…',
    )
    try {
      const res = await fetch(retryKind === 'summary' ? `/api/retry-summary/${jobId}` : `/api/retry-audio/${jobId}`, { method: 'POST' })
      const data = await res.json().catch(() => ({}))
      if (res.ok && data.job_id) {
        pollJobStatus(jobId)
      } else {
        setIsProcessing(false)
        setRetryJobId(jobId)
        setStatusText(`Error: ${data.error || data.detail || 'No se pudo reintentar el trabajo.'}`)
      }
    } catch (err: any) {
      setIsProcessing(false)
      setRetryJobId(jobId)
      setStatusText(`Error de red: ${err.message}`)
    }
  }

  const saveToDb = async (result: ProcessingResult, jobId: string) => {
    try {
      const summary = result.summaries[result.mode] || ''
      await fetch('/api/transcriptions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          job_id: jobId,
          audio_filename: sessionName,
          mode: result.mode,
          transcription_text: result.transcription,
          summary_output: summary,
          email: email || null,
        }),
      })
    } catch {
      // Non-critical
    }
  }

  // ── Process ──────────────────────────────────────────────────────────────

  const handleProcess = async () => {
    if (!canProcess) return

    setIsProcessing(true)

    // Re-summarize from existing transcription text (loaded from history)
    const knownText = audioTranscription ?? (!hasAudio ? historyTranscription : null)
    if (knownText !== null) {
      setStatusText('Generando resumen…')
      try {
        const res = await fetch('/api/process-text', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            text: knownText,
            mode: modo,
            filename: sessionName,
            email: email || null,
            job_id: results?.jobId,
          }),
        })
        const data = await res.json()
        const summary = data.markdown || data.summary || ''
        if ((data.success || data.status === true) && summary) {
          const resultMode = data.mode || modo
          setResults(prev => {
            const prevSummaries = prev?.summaries || {}
            return {
              transcription: knownText,
              summaries: { ...prevSummaries, [resultMode]: summary },
              mode: resultMode,
              jobId: data.job_id,
            }
          })
          setIsProcessing(false)
          setStatusText('')
          setActiveMode(resultMode)
          setProcessedModes(prev => new Set(prev).add(resultMode))
          saveToDb({ transcription: knownText, summaries: { [resultMode]: summary }, mode: resultMode, jobId: data.job_id }, data.job_id)
        } else {
          setIsProcessing(false)
          setStatusText(`Error: ${data.error || 'No se pudo generar el resumen. Inténtalo de nuevo.'}`)
        }
      } catch (err: any) {
        setIsProcessing(false)
        setStatusText(`Error de red: ${err.message}`)
      }
      return
    }

    // Normal audio processing
    if (!audioBlob) return
    setStatusText('Enviando audio…')

    try {
      const fd = new FormData()
      fd.append('file', audioBlob, 'audio.webm')
      fd.append('mode', modo)
      if (identifySpeakers) fd.append('identifySpeakers', 'true')
      if (email) fd.append('email', email)

      const res = await fetch('/api/process-audio', { method: 'POST', body: fd })
      const data = await res.json().catch(() => ({}))

      if (res.ok && data.job_id) {
        // The server processes in background; the same polling used for chunked uploads follows the job.
        setStatusText('Procesando en el servidor…')
        pollJobStatus(data.job_id)
      } else {
        setIsProcessing(false)
        setStatusText(`Error: ${data.error || data.detail || 'No se pudo enviar el audio. Inténtalo de nuevo.'}`)
      }
    } catch (err: any) {
      setIsProcessing(false)
      setStatusText(`Error de red: ${err.message}`)
    }
  }

  // ── Callbacks ─────────────────────────────────────────────────────────────

  const handleAudioAvailable = (available: boolean, blob?: Blob) => {
    setHasAudio(available)
    setAudioBlob(blob ?? null)
    setAudioTranscription(null)  // any other audio (or none) invalidates the transcription of the previous one
    if (available) {
      setProcessedModes(new Set())
      setHistoryTranscription(null)
    }
  }

  // An imported transcript takes the same path as one loaded from history: no audio, straight to the summary
  const handleTranscriptImported = (text: string, _filename: string, speakers: string[]) => {
    setHasAudio(false)
    setAudioBlob(null)
    setAudioTranscription(null)
    setProcessedModes(new Set())
    setHistoryTranscription(text)
    setStatusText(speakers.length ? `Transcripción importada con ${speakers.length} hablantes` : 'Transcripción importada')
  }

  const handleJobStarted = (jobId: string) => {
    setIsProcessing(true)
    setStatusText('Procesando en el servidor…')
    pollJobStatus(jobId)
  }

  const handleLoadHistory = (item: ProcessingResult & { audioFilename: string }) => {
    setResults(item)
    setActiveMode(null)
    setProcessedModes(new Set(Object.keys(item.summaries || {})))
    setHistoryTranscription(item.transcription)
    setAudioTranscription(null)
    setHasAudio(false)
    setAudioBlob(null)
    setStatusText('')
    setSessionInputValue(item.audioFilename)
    setSessionName(item.audioFilename)
    setShowHistory(false)
  }

  // Vuelve al estado inicial para crear un trabajo nuevo; el trabajo abierto sigue en el historial.
  const handleNewJob = () => {
    if (pollingRef.current) clearTimeout(pollingRef.current)
    setResults(null)
    setActiveMode(null)
    setHasAudio(false)
    setAudioBlob(null)
    setHistoryTranscription(null)
    setProcessedModes(new Set())
    setRetryJobId(null)
    setRetryKind('summary')
    setStatusText('')
    setSessionInputValue('')
    setSessionName('')
    setShowChat(false)
    setShowHistory(false)
  }

  const processTitle = modoAlreadyProcessed
    ? 'Este modo ya fue procesado para este audio'
    : canProcess
      ? 'Enviar y procesar'
      : 'Requiere sesión activa y audio o transcripción cargada'

  const panelOpen = showChat || showHistory
  const closePanels = () => { setShowChat(false); setShowHistory(false) }

  // Escape también cierra el panel abierto
  useEffect(() => {
    if (!panelOpen) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') closePanels() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [panelOpen])

  return (
    <div className="app-container">
      <Header
        jobId={results?.jobId}
        onNewJob={results && !isProcessing ? handleNewJob : undefined}
        onProcess={handleProcess}
        canProcess={canProcess}
        isProcessing={isProcessing}
        processTitle={processTitle}
      />
      <main className="main-content">
        <SessionSetup />
        <FormConfig
          disabled={!isSessionActive}
          email={email}
          setEmail={setEmail}
          modo={modo}
          setModo={handleSetModo}
          identifySpeakers={identifySpeakers}
          setIdentifySpeakers={setIdentifySpeakers}
          firstPassOnly={!results && audioTranscription === null && historyTranscription === null}
          modeBusy={isProcessing}
        />
        {!results && (
          <AudioRecorder
            disabled={!isSessionActive}
            onAudioAvailable={handleAudioAvailable}
            onJobStarted={handleJobStarted}
            statusText={statusText}
            setStatusText={setStatusText}
            identifySpeakers={identifySpeakers}
          />
        )}
        {!results && <TranscriptImport disabled={!isSessionActive} onImported={handleTranscriptImported} />}
        <div className="process-section">
          {results && statusText && (
            <p className={`status-message${statusText.startsWith('Error') ? ' status-error' : ''}`} role="status">{statusText}</p>
          )}
          {retryJobId && !isProcessing && (
            <button
              className="btn btn-primary"
              onClick={handleRetrySummary}
              title={
                retryKind === 'summary'
                  ? 'Vuelve a generar solo el resumen; la transcripción ya está guardada y no se repite'
                  : 'Vuelve a procesar el audio que ya está en el servidor, sin subirlo de nuevo'
              }
            >
              <Icon name="refresh" />
              {retryKind === 'summary' ? 'Reintentar resumen' : 'Reintentar con el audio guardado'}
            </button>
          )}
        </div>
      </main>

      <ResultsPanel results={results} activeMode={activeMode} />

      {panelOpen && <div className="panel-backdrop" onClick={closePanels} aria-hidden="true" />}

      <ChatPanel
        isOpen={showChat}
        onClose={() => setShowChat(false)}
        transcription={results?.transcription ?? ''}
        summaries={results?.summaries ?? {}}
        jobId={results?.jobId ?? ''}
      />

      <HistoryPanel
        isOpen={showHistory}
        onClose={() => setShowHistory(false)}
        onLoad={handleLoadHistory}
      />

      <button
        className="floating-btn chat-toggle"
        onClick={() => setShowChat(!showChat)}
        disabled={!results}
        title={results ? 'Chat con IA' : 'Requiere una transcripción activa'}
        aria-label="Chat con IA"
      >
        <Icon name="chat" size={22} />
      </button>
      <button
        className="floating-btn history-toggle"
        onClick={() => setShowHistory(!showHistory)}
        title="Historial"
        aria-label="Historial"
        aria-expanded={showHistory}
      >
        <Icon name="menu" size={22} />
      </button>
    </div>
  )
}

const STAGE_TEXT: Record<string, string> = {
  transcribing: 'Transcribiendo el audio…',
  identifying_speakers: 'Identificando a los hablantes… (en audios largos puede tardar varios minutos)',
  summarizing: 'Generando el resumen con IA…',
}

export default function MainApp() {
  return (
    <AppProvider>
      <MainAppContent />
    </AppProvider>
  )
}
