export interface AutoSyncProgressDetails {
  profile?: string
  latest?: string
  history?: string
  latest_done?: number
  latest_total?: number | null
  existing_done?: number
  existing_total?: number | null
  history_limit?: number
}

export function syncSubtaskFraction(status: string | undefined, done: number, total: number | null | undefined, disabled = false): number {
  if (status === 'ok' || (status === 'skipped' && disabled)) return 1
  return total ? Math.max(0, Math.min(1, done / total)) : 0
}

export function syncAccountFraction(details: AutoSyncProgressDetails, historyLimit: number): number {
  const parts = [
    {status: details.profile, fraction: syncSubtaskFraction(details.profile, details.profile === 'ok' ? 1 : 0, 1)},
    {status: details.latest, fraction: syncSubtaskFraction(details.latest, details.latest_done ?? 0, details.latest_total)},
    {status: details.history, fraction: syncSubtaskFraction(details.history, details.existing_done ?? 0, details.existing_total,
      (details.history_limit ?? historyLimit) === 0)},
  ].filter(part => part.status !== 'not_requested')
  return parts.length ? parts.reduce((sum, part) => sum + part.fraction, 0) / parts.length : 0
}
