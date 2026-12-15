export function eventPayload(event, visitor, eventId, device, recommendation = {}) {
  const payload = {event, visitor_id: visitor, event_id: eventId, device}
  for (const key of ['scheme_id', 'placement', 'recommendation_token', 'task_id', 'claim_id', 'reason', 'channel']) {
    if (recommendation[key] != null) payload[key] = recommendation[key]
  }
  return payload
}

export function recommendationMetadata(batch, placement, videoId) {
  if (!batch?.scheme_id || !batch.recommendation_token || !batch.items.some(item => item.video_id === videoId)) return undefined
  return {scheme_id: batch.scheme_id, placement, recommendation_token: batch.recommendation_token}
}

export function recommendationExpired(batch, now = Date.now()) {
  const expires = Date.parse(batch?.expires_at)
  return !Number.isFinite(expires) || expires <= now
}

export function clickedRecommendation(context, videoId) {
  if (!context || context.video_id !== videoId || !context.recommendation_click_id) return {}
  return Object.fromEntries(['recommendation_token', 'scheme_id', 'placement', 'recommendation_click_id'].map(key => [key, context[key]]))
}

export function claimIdentity(profile, isAuthor) {
  return isAuthor || !profile?.toyOpenId ? {is_author: isAuthor} : {is_author: false, toy_open_id: profile.toyOpenId}
}

export function recommendationItems(items, resources, exclude) {
  const seen = new Set([exclude])
  return items.filter(item => {
    if (seen.has(item.video_id)) return false
    seen.add(item.video_id)
    return true
  }).map(item => resources.find(resource => resource.id === item.video_id) || (
    (item.same_creator === false && item.toy_url && /^[A-Za-z0-9_-]{16}$/.test(item.entry || '')) ||
    (item.same_creator === true && Array.isArray(item.categories))
      ? {...item, id: item.video_id} : undefined
  )).filter(Boolean)
}

export function visitorId(storage, uuid, sessionStorage) {
  const key = 'bilibili_resource_visitor_id'
  let id
  for (const candidate of [storage, sessionStorage]) {
    try {
      const saved = candidate?.getItem(key)
      if (typeof saved === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(saved)) {
        id = saved
        break
      }
    } catch { /* 尝试后备存储 */ }
  }
  id ||= uuid()
  for (const candidate of [storage, sessionStorage]) {
    try { candidate?.setItem(key, id) } catch { /* 不阻断浏览和领取 */ }
  }
  return id
}
