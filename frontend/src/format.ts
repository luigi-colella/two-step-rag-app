const sizeFormat = new Intl.NumberFormat('en', { maximumFractionDigits: 1 })
const dateTimeFormat = new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeStyle: 'short' })

/** A file size in B, KB or MB (powers of 1,024). */
export function formatSize(bytes: number): string {
  if (bytes < 1024) {
    return `${String(bytes)} B`
  }
  if (bytes < 1024 * 1024) {
    return `${sizeFormat.format(bytes / 1024)} KB`
  }
  return `${sizeFormat.format(bytes / (1024 * 1024))} MB`
}

/** A date and time in the user's time zone, such as "Dec 6, 2026, 9:41 AM". */
export function formatDateTime(isoDateTime: string): string {
  return dateTimeFormat.format(new Date(isoDateTime))
}

/** The message of an error, for the user. */
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
