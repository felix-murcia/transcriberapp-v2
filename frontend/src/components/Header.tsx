import { useAppContext } from '../context/AppContext'
import Icon from './Icon'

interface HeaderProps {
  jobId?: string | null
  onNewJob?: () => void
  onProcess: () => void
  canProcess: boolean
  isProcessing: boolean
  processTitle: string
}

export default function Header({ jobId, onNewJob, onProcess, canProcess, isProcessing, processTitle }: HeaderProps) {
  const { sessionName } = useAppContext()
  const isActive = sessionName.length >= 5

  return (
    <header className="app-header">
      <h1 className="app-title">
        <span className="app-name">
          <span className="app-logo"><Icon name="mic" size={18} /></span>
          TranscriberApp
        </span>
      </h1>
      <span
        className={`session-status ${isActive ? 'session-active' : ''}`}
        title={isActive ? `Sesión activa: ${sessionName}` : 'Introduce un nombre de sesión de al menos 5 caracteres'}
      >
        {isActive ? sessionName : 'Falta nombre de sesión'}
      </span>
      {jobId && (
        <p className="header-job-id" title={jobId}>
          <span className="job-id-label">Job ID:</span>{' '}
          {/* One span per section: on a narrow screen the ones that do not fit wrap out of sight (see mobile.css) */}
          <code className="job-id-value">
            {jobId.split('-').map((part, i, all) => <span key={i}>{i < all.length - 1 ? `${part}-` : part}</span>)}
          </code>
        </p>
      )}
      <button type="button" className="btn btn-primary header-process" onClick={onProcess} disabled={!canProcess} title={processTitle}>
        {isProcessing ? (
          <><Icon name="loader" spin size={16} /> Procesando…</>
        ) : (
          <><Icon name="send" size={16} /> Enviar y procesar</>
        )}
      </button>
      {onNewJob && (
        <button type="button" className="logout-btn" onClick={onNewJob} title="Descartar el trabajo abierto y empezar uno nuevo">
          <Icon name="plus" size={16} />
          Nuevo trabajo
        </button>
      )}
    </header>
  )
}
