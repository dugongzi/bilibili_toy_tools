// Bounded, best-effort delivery. Replays retain the original event ID.
export function createAnalyticsQueue(send, storage, now = Date.now, wait = ms => new Promise(resolve => setTimeout(resolve, ms))) {
  const key = 'btt_analytics_queue_v1'
  let entries = []
  let running
  let dropped = 0
  try {
    const saved = JSON.parse(storage?.getItem(key) || '[]')
    if (Array.isArray(saved)) entries = saved.filter(item => item?.payload?.event_id && typeof item.path === 'string' && item.path.startsWith('/api/') && now() - item.created < 86400000).slice(-100)
  } catch { /* Storage availability must not affect resource access. */ }
  function persist() {
    try { storage?.setItem(key, JSON.stringify(entries)) } catch { /* In-memory delivery remains available. */ }
  }
  async function drain() {
    while (entries.length) {
      const item = entries[0]
      let retry = true
      try {
        const response = await send(item.path, item.payload)
        if (response.ok) retry = false
        else if (response.status >= 400 && response.status < 500 && ![408, 429].includes(response.status)) {
          retry = false
          dropped++
        }
      } catch { /* Retry network failures with the same event ID. */ }
      item.attempts = (item.attempts || 0) + 1
      if (!retry || item.attempts >= 5 || now() - item.created >= 86400000) {
        if (retry) dropped++
        entries = entries.filter(entry => entry !== item)
      }
      persist()
      if (retry && entries.includes(item)) await wait(Math.min(1000 * 2 ** item.attempts, 15000))
    }
  }
  function flush() {
    if (!running) running = drain().finally(() => { running = undefined })
    return running
  }
  return {
    push(path, payload) {
      if (!entries.some(item => item.payload.event_id === payload.event_id)) {
        if (entries.length >= 100) { entries.shift(); dropped++ }
        entries.push({path, payload, created: now(), attempts: 0})
        persist()
      }
      void flush()
      return Promise.resolve()
    },
    flush,
    status: () => ({pending: entries.length, dropped}),
  }
}
