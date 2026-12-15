<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { EChartsOption } from 'echarts'
import AnalyticsChart from '../components/AnalyticsChart.vue'
import { RouterLink } from 'vue-router'
import { request } from '../utils/api'
import { analyticsTrend, eventTimestamp, type Analytics, type AnalyticsEventPage } from '../utils/growth'
import { creators, videos, loading, loadError, refreshWorkData } from '../utils/demo'

onMounted(() => { void refreshWorkData(); void loadAnalytics() })
const format = new Intl.NumberFormat('zh-CN').format
const analytics = ref<Analytics | null>(null)
const analyticsError = ref('')
const recentClaims = ref<AnalyticsEventPage | null>(null)
const claimsError = ref('')
async function loadClaims() {
  claimsError.value = ''
  try { recentClaims.value = await request<AnalyticsEventPage>('/work/analytics/events?days=7&event=claim_success&limit=5') }
  catch { claimsError.value = '最近领取明细加载失败。' }
}
async function loadAnalytics() {
  void loadClaims()
  analyticsError.value = ''
  try { analytics.value = await request<Analytics>('/work/analytics?days=7') }
  catch { analyticsError.value = '增长统计暂不可用。' }
}
const growthTrend = computed(() => analytics.value ? analyticsTrend(analytics.value, 7) : [])
const growthOption = computed<EChartsOption>(() => ({
  color: ['#007ca9', '#28a6b8'],
  tooltip: { trigger: 'axis', confine: true, borderColor: '#e7eaf0', textStyle: { color: '#39465a', fontSize: 12 }, extraCssText: 'border-radius:10px;box-shadow:0 8px 30px #18243b12;' },
  legend: { data: ['访问次数', '领取次数'], bottom: 0, icon: 'roundRect', itemWidth: 14, itemHeight: 4, textStyle: { color: '#7b8597', fontSize: 11 } },
  grid: { left: 10, right: 14, top: 24, bottom: 40, containLabel: true },
  xAxis: { type: 'category', data: growthTrend.value.map(row => row.date.slice(5)), boundaryGap: false, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: '#8992a3', fontSize: 11 } },
  yAxis: { type: 'value', minInterval: 1, axisLabel: { color: '#8992a3', fontSize: 11 }, splitLine: { lineStyle: { color: '#edf0f4', type: 'dashed' } } },
  series: [
    { name: '访问次数', type: 'line', smooth: .25, showSymbol: false, lineStyle: { width: 2.5 }, data: growthTrend.value.map(row => row.views), areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: '#007ca926' }, { offset: 1, color: '#007ca900' }] } } },
    { name: '领取次数', type: 'line', smooth: .25, showSymbol: false, lineStyle: { width: 2.5 }, data: growthTrend.value.map(row => row.claims) },
  ],
}))

const metrics = computed(() => [
  { label: 'UP 主数量', value: creators.value.length, unit: '位' },
  { label: '视频数量', value: videos.value.length, unit: '条' },
  { label: '累计播放', value: videos.value.reduce((sum, video) => sum + video.views, 0), unit: '次' },
  { label: '已配置任务', value: videos.value.reduce((sum, video) => sum + video.tasks.length, 0), unit: '个' },
])

const recentVideos = computed(() => {
  const names = new Map(creators.value.map(creator => [creator.uid, creator.name]))
  return [...videos.value]
    .sort((a, b) => Date.parse(b.publishedAt) - Date.parse(a.publishedAt) || a.id.localeCompare(b.id))
    .slice(0, 5)
    .map(video => ({ ...video, creator: names.get(video.uid) ?? video.uid }))
})

const ranking = computed(() => {
  const totals = new Map(creators.value.map(creator => [creator.uid, {
    ...creator,
    views: 0,
  }]))

  for (const video of videos.value) {
    const creator = totals.get(video.uid)
    if (!creator) continue
    creator.views += video.views
  }

  return [...totals.values()].sort((a, b) => b.views - a.views || a.uid.localeCompare(b.uid))
})

const shortcuts = [
  { title: 'UP 主管理', path: '/accounts' },
  { title: '视频管理', path: '/videos' },
  { title: '用户管理', path: '/users' },
  { title: '站点设置', path: '/site-settings' },
]
</script>

<template>
  <div class="dashboard">
    <header>
      <h1>数据概览</h1>
      <button :disabled="loading" @click="refreshWorkData(); loadAnalytics()">刷新数据</button>
      <span v-if="loading" role="status">正在加载…</span>
      <p v-if="loadError" role="alert">{{ loadError }}</p>
    </header>

    <section class="metrics" aria-label="核心指标">
      <article v-for="metric in metrics" :key="metric.label" class="card">
        <div class="metric-label">{{ metric.label }}</div>
        <strong>{{ loading || loadError ? '—' : format(metric.value) }}</strong>
        <small>{{ metric.unit }}</small>
      </article>
    </section>

    <div class="panels">
      <section class="card growth-card">
        <header>
          <div><span class="growth-eyebrow">资源领取表现</span><h2>近 7 天领取表现</h2></div>
          <RouterLink class="analytics-link" to="/analytics">查看领取统计 →</RouterLink>
        </header>
        <p v-if="analyticsError" role="status">{{ analyticsError }} <button @click="loadAnalytics">重试</button></p>
        <template v-else-if="analytics">
          <div class="growth-metrics">
            <div><span>领取成功</span><strong>{{ format(analytics.totals.claim_success.count) }}</strong><small>已发放的领取结果 · 次</small></div>
            <div><span>领取人数</span><strong>{{ analytics.identity_available ? format(analytics.totals.claim_success.visitors) : '—' }}</strong><small>按匿名访客去重 · 位</small></div>
            <div><span>入口访问</span><strong>{{ format(analytics.totals.page_view.count) }}</strong><small>进入资源页 · 次</small></div>
          </div>
          <AnalyticsChart v-if="growthTrend.some(row => row.views || row.claims)" :option="growthOption" :height="280" label="近七日每日访问次数与领取次数趋势图" />
          <div v-else class="growth-empty"><strong>近 7 日暂无访问或领取</strong><p>资源开始产生访问后，趋势将在这里展示。</p></div>
          <p class="growth-note">北京时间 · 每日事件次数，包含重复访问和操作</p>
          <div class="claims-heading"><h3>最近领取</h3><RouterLink :to="{path: '/analytics', query: {view: 'records'}}">查看全部记录 →</RouterLink></div>
          <p v-if="claimsError" role="status">{{ claimsError }} <button @click="loadClaims">重试</button></p>
          <ul v-else-if="recentClaims?.items.length" class="recent-claims"><li v-for="row in recentClaims.items" :key="row.event_id"><time :datetime="row.timestamp">{{ eventTimestamp(row.timestamp).slice(0, 23) }}</time><RouterLink :to="{path: '/analytics', query: {view: 'records', video: row.video_id}}"><strong>{{ row.title }}</strong><small>{{ row.bvid }}</small></RouterLink></li></ul>
          <p v-else-if="recentClaims" class="growth-note">近 7 天暂无领取记录。</p>
          <p class="growth-note">北京时间 · 点击视频可查看该视频的领取记录。</p>
        </template>
        <p v-else role="status">正在加载增长统计…</p>
      </section>

      <nav class="card" aria-label="快捷入口">
        <h2>快捷入口</h2>
        <RouterLink
          v-for="item in shortcuts"
          :key="item.path"
          :to="item.path"
          class="shortcut"
        >
          {{ item.title }}
          <span aria-hidden="true">→</span>
        </RouterLink>
      </nav>

      <section class="card">
        <header>
          <h2>最近视频</h2>
          <RouterLink to="/videos">查看全部 →</RouterLink>
        </header>
        <p v-if="!loading && !loadError && !recentVideos.length">暂无视频，请先导入视频或同步 UP 主。</p>
        <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th>视频标题</th>
                <th>UP 主</th>
                <th>播放</th>
                <th>领取记录</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="video in recentVideos" :key="video.id">
                <td>
                  <div class="video-title" :title="video.title">{{ video.title }}</div>
                  <time :datetime="video.publishedAt">{{ video.publishedAt }}</time>
                </td>
                <td>{{ video.creator }}</td>
                <td>{{ format(video.views) }}</td>
                <td><RouterLink :to="{path: '/analytics', query: {view: 'records', video: video.id}}">查看记录</RouterLink></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="card">
        <header>
          <h2>UP 主排行</h2>
          <small>按当前视频累计播放量</small>
        </header>
        <ol>
          <li v-for="(creator, index) in ranking" :key="creator.uid">
            <span class="rank">{{ index + 1 }}</span>
            <span class="avatar" :style="{ backgroundColor: creator.color }" aria-hidden="true">
              {{ creator.initials }}
            </span>
            <div>
              <strong>{{ creator.name }}</strong>
              <small>播放 {{ format(creator.views) }}</small>
            </div>
            <div class="total">
              <strong>{{ format(creator.views) }}</strong>
              <small>播放</small>
            </div>
          </li>
        </ol>
      </section>
    </div>
  </div>
</template>

<style scoped>
.claims-heading {display:flex; align-items:center; justify-content:space-between; gap:12px; border-top:1px solid #e8edf2; margin-top:22px; padding-top:18px;} .claims-heading h3 {font-size:14px; margin:0;} .claims-heading a {font-size:12px; color:#087f97;}
.recent-claims {list-style:none; padding:0; margin:12px 0; display:grid; font-size:12px;}
.recent-claims li {display:grid; grid-template-columns:180px minmax(0,1fr); gap:16px; overflow-wrap:anywhere; padding:12px 0; border-bottom:1px solid #edf1f5;} .recent-claims a {color:#344257; line-height:1.6;} .recent-claims strong {font-weight:500;} .recent-claims small {display:block; margin-top:3px; color:#7b8597;} @media(max-width:650px) {.recent-claims li {grid-template-columns:1fr; gap:5px;}}
.recent-claims time { color: #7b8597; }
.dashboard {
  --accent-color: #8bd9f1;
  --blue: #73bfe7;
  --line: #eceef3;
  --gap: 20px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--gap);
  max-width: 1560px;
  margin: 0 auto;
  color: #383d4b;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

header,
.shortcut {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

h1,
h2 {
  margin: 0;
  font-weight: 600;
}

h1 {
  font-size: 24px;
}

h2 {
  font-size: 15px;
}

a {
  color: #53aac6;
  text-decoration: none;
}

a:hover {
  text-decoration: underline;
}

.badge {
  padding: 6px 12px;
  border-radius: 20px;
  background: #f0fbff;
  color: #4a9bb5;
  font-size: 12px;
}

.metrics,
.panels {
  display: grid;
  gap: var(--gap);
}

.metrics {
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.panels {
  grid-template-columns: minmax(0, 1.9fr) minmax(290px, 1fr);
  align-items: start;
}

.card {
  min-width: 0;
  padding: 18px;
  background: white;
  border: 1px solid var(--line);
  border-radius: 12px;
}

.metric-label,
.legend {
  display: flex;
  align-items: center;
  color: #697183;
}

.metric-label {
  margin-bottom: 10px;
}

.metric-label::before,
.legend span::before {
  content: '';
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 7px;
  border-radius: 50%;
  background: var(--accent-color);
}

.metrics article:nth-child(even) .metric-label::before,
.legend span:last-child::before,
.bar.claims {
  background: var(--blue);
}

.metrics strong {
  margin-right: 6px;
  font-size: 29px;
  font-weight: 600;
}

small,
time {
  color: #737b8c;
  font-size: 11px;
}

.legend {
  gap: 16px;
  font-size: 12px;
}

.growth-card { min-width: 0; padding: 24px; border-color: #e7eaf0; }
.growth-eyebrow { display: block; color: #8992a3; font-size: 10px; margin-bottom: 5px; }
.analytics-link { border: 1px solid #d8ecf2; border-radius: 6px; padding: 7px 10px; font-size: 11px; background: #f8fdff; }
.growth-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); margin: 22px 0 8px; padding-block: 18px; border-block: 1px solid #edf0f4; }
.growth-metrics > div { display: grid; gap: 7px; padding-inline: 18px; min-width: 0; }
.growth-metrics > div:first-child { padding-left: 0; }
.growth-metrics > div + div { border-left: 1px solid #edf0f4; }
.growth-metrics span { color: #7b8597; font-size: 11px; }
.growth-metrics strong { color: #293345; font-size: 26px; font-weight: 650; line-height: 1.2; overflow-wrap: anywhere; letter-spacing: -.7px; }
.growth-metrics > div > small { font-size: 10px; }
.growth-note { border-top: 1px solid #edf0f4; padding-top: 12px; margin-bottom: 0; color: #8992a3; font-size: 10px; }
.growth-empty { min-height: 280px; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; color: #7b8597; font-size: 12px; }
.growth-empty p { font-size: 11px; }
@media (max-width: 1200px) { .growth-card { padding: 20px; } .growth-metrics > div { padding-inline: 12px; } .growth-metrics strong { font-size: 23px; } }
@media (max-width: 900px) { .growth-metrics { margin-top: 18px; } }
@media (max-width: 640px) { .growth-card { padding: 16px; } .growth-metrics strong { font-size: 22px; } .growth-metrics > div { padding-inline: 9px; } .growth-metrics > div > small { font-size: 9px; } .analytics-link { padding: 6px 8px; } }

.chart {
  display: flex;
  gap: 10px;
  height: 180px;
  margin: 28px 0 24px;
  color: #70798b;
  font-size: 11px;
}

.axis {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  margin: -7px 0;
  line-height: 14px;
  text-align: right;
}

.plot {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  flex: 1;
  border-block: 1px solid var(--line);
  background: linear-gradient(var(--line), var(--line)) center / 100% 1px no-repeat;
}

.day {
  position: relative;
  display: flex;
  justify-content: center;
  align-items: flex-end;
  gap: 6%;
}

.day:hover {
  background: #f7f8fb;
}

.bar {
  width: 26%;
  max-width: 24px;
  background: var(--accent-color);
  border-radius: 5px 5px 0 0;
}

.day span {
  position: absolute;
  top: calc(100% + 9px);
  white-space: nowrap;
}

.shortcut {
  margin-top: 14px;
  padding: 12px 16px;
  border-radius: 8px;
  color: #50586a;
  background: #f5fdff;
}

.shortcut:nth-of-type(even) {
  background: #eff8fe;
}

.table-scroll {
  overflow-x: auto;
  margin-top: 18px;
}

table {
  border-collapse: collapse;
  width: 100%;
  white-space: nowrap;
  text-align: left;
  font-size: 12px;
}

th,
td {
  padding: 10px;
}

th {
  font-weight: 500;
  color: #697183;
  background: #f7f9fc;
}

th:nth-last-child(-n + 2),
td:nth-last-child(-n + 2),
.total {
  text-align: right;
}

.video-title {
  max-width: clamp(150px, 22vw, 380px);
  overflow: hidden;
  text-overflow: ellipsis;
}

time,
li small {
  display: block;
  margin-top: 5px;
}

ol {
  margin: 16px 0 0;
  padding: 0;
  list-style: none;
}

li {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 20px 0;
}

li + li,
tbody tr + tr {
  border-top: 1px solid var(--line);
}

.rank {
  color: #747d8f;
}

.avatar {
  flex: none;
  width: 36px;
  line-height: 36px;
  text-align: center;
  border-radius: 50%;
}

.total {
  margin-left: auto;
  color: #53aac6;
  font-size: 16px;
}

@media (max-width: 1000px) {
  .dashboard {
    --gap: 14px;
  }

  .panels {
    grid-template-columns: minmax(0, 1fr);
  }

  .metrics,
  nav {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  nav {
    display: grid;
    column-gap: 12px;
  }

  nav h2 {
    grid-column: 1 / -1;
  }
}

@media (max-width: 520px) {
  .dashboard {
    --gap: 10px;
  }

  .card {
    padding: 14px;
  }

  .metrics strong {
    font-size: 24px;
  }

  .chart {
    gap: 4px;
    font-size: 10px;
  }

  .shortcut {
    padding: 10px 8px;
    font-size: 12px;
  }

  li {
    gap: 8px;
  }
}
</style>
