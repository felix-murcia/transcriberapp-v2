import '../styles/speakers.css'

const MODO_OPTIONS = [
  { value: 'resumen', label: 'Resumen' },
  { value: 'tecnico', label: 'Técnico' },
  { value: 'refinamiento', label: 'Refinamiento' },
  { value: 'ejecutivo', label: 'Ejecutivo' },
  { value: 'bullet', label: 'Bullet' },
  { value: 'comparative', label: 'Comparativo' },
  { value: 'product_manager', label: 'Product Manager' },
  { value: 'project_manager', label: 'Project Manager' },
  { value: 'quality_assurance', label: 'Quality Assurance' },
  { value: 'tareas', label: 'Tareas (JSON/CSV)' },
  { value: 'segunda_lectura', label: 'Segunda lectura (huecos)' },
  { value: 'entrevista', label: 'Entrevista de trabajo' },
]

interface FormConfigProps {
  disabled?: boolean
  email?: string
  setEmail?: (email: string) => void
  modo?: string
  setModo?: (modo: string) => void
  identifySpeakers?: boolean
  setIdentifySpeakers?: (value: boolean) => void
  /** No transcription yet: the first analysis is always the summary, other modes come afterwards */
  firstPassOnly?: boolean
  /** A mode is being generated right now */
  modeBusy?: boolean
}

export default function FormConfig({
  disabled = false,
  email = '',
  setEmail,
  modo = 'resumen',
  setModo,
  identifySpeakers = false,
  setIdentifySpeakers,
  firstPassOnly = false,
  modeBusy = false,
}: FormConfigProps) {
  const localEmail = email || ''
  const localModo = modo || 'resumen'

  return (
    <section className={`card ${disabled ? 'disabled' : ''}`} aria-labelledby="formTitle">
      <h2 id="formTitle" className="visually-hidden">Configuración</h2>
      <div className="form-row-horizontal">
        <div className="form-group">
          <label htmlFor="email">Correo electrónico:</label>
          <input
            type="email"
            id="email"
            className="form-control"
            placeholder="ej: usuario@correo.com"
            value={localEmail}
            onChange={(e) => setEmail?.(e.target.value)}
            disabled={disabled}
            aria-required="true"
          />
        </div>
        <div className="form-group">
          <label htmlFor="modo">Modo de procesamiento:</label>
          <select
            id="modo"
            className="form-control"
            value={firstPassOnly ? 'resumen' : localModo}
            onChange={(e) => setModo?.(e.target.value)}
            disabled={disabled || firstPassOnly || modeBusy}
            aria-label="Selecciona el modo de procesamiento"
            aria-describedby={firstPassOnly || modeBusy ? 'modoHint' : undefined}
          >
            {MODO_OPTIONS.map(opt => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
          {!disabled && (firstPassOnly || modeBusy) && (
            <small id="modoHint" className="form-hint">
              {modeBusy
                ? 'Espera a que termine el análisis en curso para elegir otro modo.'
                : 'Primero se transcribe y se hace el resumen; al terminar podrás elegir cualquier otro modo.'}
            </small>
          )}
        </div>
      </div>
      <label className="speakers-option" htmlFor="identifySpeakers">
        <input
          type="checkbox"
          id="identifySpeakers"
          checked={identifySpeakers}
          onChange={(e) => setIdentifySpeakers?.(e.target.checked)}
          disabled={disabled}
        />
        <span>
          Identificar hablantes
          <small>Etiqueta quién dice qué (útil en reuniones con varias personas). Añade unos 15 min por hora de audio. Márcalo antes de subir o grabar el audio.</small>
        </span>
      </label>
    </section>
  )
}
