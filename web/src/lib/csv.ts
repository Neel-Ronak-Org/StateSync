/**
 * RFC 4180 CSV export with formula injection guard.
 */

function formatCsvValue(val: unknown): string {
  if (val === null || val === undefined) return ''
  if (typeof val === 'number' || typeof val === 'boolean') {
    return String(val)
  }
  let str = String(val)
  // CSV formula-injection guard: strings starting with =, +, -, @ get a leading apostrophe.
  if (/^[=+\-@]/.test(str)) {
    str = `'${str}`
  }
  // RFC 4180: quote if string contains quote, comma, or newline.
  if (str.includes('"') || str.includes(',') || str.includes('\n') || str.includes('\r')) {
    return `"${str.replace(/"/g, '""')}"`
  }
  return str
}

export function downloadCsv(columns: string[], rows: Record<string, unknown>[], filename: string): void {
  const lines = [columns, ...rows.map((row) => columns.map((col) => row[col]))]
  const csv = lines.map((line) => line.map(formatCsvValue).join(',')).join('\n')
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }))
  downloadUrl(url, `${filename}.csv`)
  URL.revokeObjectURL(url)
}

/** Save what a URL holds as a file. */
export function downloadUrl(url: string, filename: string): void {
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
}
