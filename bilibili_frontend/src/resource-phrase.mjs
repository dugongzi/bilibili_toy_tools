export function hasResourcePhrase(text) {
  return [...text.matchAll(/(?<![A-Za-z0-9_-])BTT-([A-Za-z0-9_-]{24})(?![A-Za-z0-9_-])/g)].length === 1
}

export async function resolveResourcePhrase(text, request, signal, videoId = '') {
  if (!text.trim() || text.length > 4096 || !hasResourcePhrase(text)) {
    throw new Error('请粘贴一条完整的资源口令文案。')
  }
  const response = await request('/api/public/resource-phrases/resolve', {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Requested-With': 'BilibiliToyTools'},
    body: JSON.stringify(videoId ? {text, video_id: videoId} : {text}), signal,
  })
  if (!response.ok) {
    if (response.status === 409) throw new Error('口令与当前视频不匹配，请检查后重试。')
    if (response.status === 404) throw new Error('口令无效、已失效或作者入口已更新，请重新获取。')
    if (response.status === 422) throw new Error('口令格式不完整，请复制完整文案后重试。')
    throw new Error('暂时无法解析，请稍后点击重新解析。')
  }
  const data = await response.json()
  const target = new URL(data.url)
  if (!['http:', 'https:'].includes(target.protocol) || target.username || target.password
      || !/^[A-Za-z0-9_-]{16}$/.test(data.entry) || typeof data.title !== 'string') {
    throw new Error('解析结果无效，请联系作者。')
  }
  if (!data.video_id || (videoId && data.video_id !== videoId) || typeof data.unlock_token !== 'string' || !data.unlock_token) {
    throw new Error('口令验证结果无效，请重新输入。')
  }
  return {title: data.title, entry: data.entry, url: target.href, video_id: data.video_id, unlock_token: data.unlock_token}
}
