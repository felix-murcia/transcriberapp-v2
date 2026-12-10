import '../styles/tasks.css'
import { parseTasks, tasksToCsv, downloadText, type Task } from '../lib/tasks'
import { useEffect, useRef, useState } from 'react'
import { marked } from 'marked'
import Icon from './Icon'

const MODE_LABELS: Record<string, string> = {
  default: 'Resumen',
  tecnico: 'Técnico',
  ejecutivo: 'Ejecutivo',
  refinamiento: 'Refinamiento',
  bullet: 'Bullet Points',
  comparative: 'Comparativo',
  product_manager: 'Product Manager',
  project_manager: 'Project Manager',
  quality_assurance: 'Quality Assurance',
  segunda_lectura: 'Segunda lectura',
  tareas: 'Tareas',
  entrevista: 'Entrevista',
}

function modeLabel(mode: string) {
  return MODE_LABELS[mode] || mode
}

export interface ResultsData {
  transcription: string
  summaries: Record<string, string>
  mode: string
  jobId: string
}

interface ResultsPanelProps {
  results?: ResultsData | null
  activeMode?: string | null
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)

  const handleCopy = async (e: React.MouseEvent) => {
    e.stopPropagation()
    await navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <button className="result-action-btn" title="Copiar texto" aria-label="Copiar texto" onClick={handleCopy}>
      <Icon name={copied ? 'check' : 'copy'} size={16} />
    </button>
  )
}

function PrintButton({ content }: { content: string }) {
  const handlePrint = (e: React.MouseEvent) => {
    e.stopPropagation()
    const win = window.open('', '_blank')
    if (!win) return
    win.document.write(`<!DOCTYPE html><html><head><meta charset="utf-8"><style>
      body { font-family: sans-serif; padding: 2rem; max-width: 800px; margin: auto; }
    </style></head><body>${content}</body></html>`)
    win.document.close()
    win.print()
  }

  return (
    <button className="result-action-btn" title="Imprimir" aria-label="Imprimir" onClick={handlePrint}>
      <Icon name="printer" size={16} />
    </button>
  )
}

function TasksView({ tasks }: { tasks: Task[] }) {
  if (tasks.length === 0) return <p className="history-empty">No se detectaron tareas.</p>
  return (
    <div className="tasks-view">
      <div className="tasks-export">
        <button type="button" onClick={() => downloadText('tareas.csv', tasksToCsv(tasks), 'text/csv')}>
          Descargar CSV
        </button>
        <button type="button" onClick={() => downloadText('tareas.json', JSON.stringify(tasks, null, 2), 'application/json')}>
          Descargar JSON
        </button>
      </div>
      <table className="tasks-table">
        <thead><tr><th>Tarea</th><th>Responsable</th><th>Prioridad</th><th>Estimación</th><th>Criterios de aceptación</th></tr></thead>
        <tbody>
          {tasks.map((t, i) => (
            <tr key={i}>
              <td><strong>{t.titulo}</strong><br /><small>{t.descripcion}</small></td>
              <td>{t.responsable}</td>
              <td>{t.prioridad}</td>
              <td>{t.estimacion}</td>
              <td>{t.criterios_aceptacion.length ? <ul>{t.criterios_aceptacion.map((c, j) => <li key={j}>{c}</li>)}</ul> : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function ResultsPanel({ results, activeMode = null }: ResultsPanelProps) {
  const activeRef = useRef<HTMLDetailsElement | null>(null)

  useEffect(() => {
    if (activeMode && activeRef.current) {
      setTimeout(() => activeRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50)
    }
  }, [activeMode])

  if (!results) return null

  // Todas las tarjetas se muestran colapsadas; activeMode solo decide a cuál se desplaza la vista.
  const keySuffix = activeMode ?? 'history'
  const summaryEntries = Object.entries(results.summaries)

  return (
    <section className="results-section">
      {results.transcription && (
        <details className="card">
          <summary className="section-title">Transcripción</summary>
          <div className="transcription-text">{results.transcription}</div>
        </details>
      )}

      {summaryEntries.map(([mode, summary]) => {
        const html = summary ? marked.parse(summary) as string : ''
        if (!html) return null
        const tasks = mode === 'tareas' ? parseTasks(summary) : null
        const isActive = mode === activeMode
        return (
          <details
            key={`${mode}-${keySuffix}`}
            ref={isActive ? activeRef : null}
            className="result-box"
          >
            <summary>
              Modo: {modeLabel(mode)}
              <span className="result-actions" onClick={e => e.stopPropagation()}>
                <CopyButton text={summary} />
                <PrintButton content={html} />
              </span>
            </summary>
            {tasks
              ? <TasksView tasks={tasks} />
              : <div className="markdown-body" dangerouslySetInnerHTML={{ __html: html }} />}
          </details>
        )
      })}

    </section>
  )
}
