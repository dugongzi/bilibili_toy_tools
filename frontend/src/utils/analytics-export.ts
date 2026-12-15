import {eventLabels, eventTimestamp, type AnalyticsEventPage} from './growth.ts'

export function analyticsCsv(rows: AnalyticsEventPage['items']) {
  const cell = (value: string | null) => {
    const text = value ?? ''
    const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text
    return `"${safe.replaceAll('"', '""')}"`
  }
  const headers = ['时间（北京时间）', '事件', '视频标题快照', 'BV号', '视频ID', '来源', '设备', '失败原因', '任务ID', '领取ID', '事件ID']
  return '\ufeff' + [headers, ...rows.map(row => [eventTimestamp(row.timestamp), eventLabels[row.event] ?? row.event,
    row.title, row.bvid, row.video_id, row.source, row.device, row.reason, row.task_id, row.claim_id, row.event_id])]
    .map(row => row.map(cell).join(',')).join('\r\n')
}
