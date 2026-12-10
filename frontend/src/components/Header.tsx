import { useNavigate } from 'react-router-dom'
import { useAppContext } from '../context/AppContext'
import Icon from './Icon'

interface HeaderProps {
  jobId?: string | null
  onNewJob?: () => void
}

export default function Header({ jobId, onNewJob }: HeaderProps) {
  const { sessionName } = useAppContext()
  const navigate = useNavigate()
  const isActive = sessionName.length >= 5

  const handleLogout = async () => {
    await fetch('/api/auth/logout', { method: 'POST' }).catch(() => {})
    navigate('/login', { replace: true })
  }

  return (
    <header className="app-header">
      <h1 className="app-title">
        <span className="app-name">
          <span className="app-logo"><Icon name="mic" size={18} /></span>
          TranscriberApp
        </span>
        <span
          className={`session-status ${isActive ? 'session-active' : ''}`}
          title={isActive ? `Sesión activa: ${sessionName}` : 'Introduce un nombre de sesión de al menos 5 caracteres'}
        >
          {isActive ? sessionName : 'Falta nombre de sesión'}
        </span>
      </h1>
      {jobId && (
        <p className="header-job-id">
          Job ID: <code>{jobId}</code>
        </p>
      )}
      {onNewJob && (
        <button type="button" className="logout-btn" onClick={onNewJob} title="Descartar el trabajo abierto y empezar uno nuevo">
          <Icon name="plus" size={16} />
          Nuevo trabajo
        </button>
      )}
      <button type="button" className="logout-btn" onClick={handleLogout}>
        <Icon name="logout" size={16} />
        Cerrar sesión
      </button>
    </header>
  )
}
