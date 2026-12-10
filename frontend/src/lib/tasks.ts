export interface Task {
  titulo: string
  descripcion: string
  responsable: string
  prioridad: string
  estimacion: string
  criterios_aceptacion: string[]
  dependencias: string[]
  cita: string
}

const asText = (v: unknown) => (typeof v === 'string' ? v : v == null ? '' : String(v))
const asList = (v: unknown) => (Array.isArray(v) ? v.map(asText) : [])

/** Parses the model's answer for the «tareas» mode; null if it is not a JSON array of tasks. */
export function parseTasks(raw: string): Task[] | null {
  const body = raw.trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '')
  try {
    const data = JSON.parse(body)
    if (!Array.isArray(data)) return null
    return data.filter(t => t && typeof t === 'object').map(t => ({
      titulo: asText(t.titulo), descripcion: asText(t.descripcion), responsable: asText(t.responsable),
      prioridad: asText(t.prioridad), estimacion: asText(t.estimacion),
      criterios_aceptacion: asList(t.criterios_aceptacion), dependencias: asList(t.dependencias), cita: asText(t.cita),
    }))
  } catch {
    return null
  }
}

const csvCell = (v: string) => `"${v.replace(/"/g, '""')}"`

export function tasksToCsv(tasks: Task[]): string {
  const head = ['titulo', 'descripcion', 'responsable', 'prioridad', 'estimacion', 'criterios_aceptacion', 'dependencias', 'cita']
  const rows = tasks.map(t => [
    t.titulo, t.descripcion, t.responsable, t.prioridad, t.estimacion,
    t.criterios_aceptacion.join(' | '), t.dependencias.join(' | '), t.cita,
  ].map(csvCell).join(','))
  return '﻿' + [head.join(','), ...rows].join('\n')  // BOM so Excel reads UTF-8
}

export function downloadText(filename: string, text: string, mime: string) {
  const url = URL.createObjectURL(new Blob([text], { type: `${mime};charset=utf-8` }))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
