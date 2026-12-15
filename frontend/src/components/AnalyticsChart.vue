<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { EChartsOption } from 'echarts'
import type { BarChart as BarChartType, PieChart as PieChartType, LineChart as LineChartType } from 'echarts/charts'
import type { GridComponent as GridComponentType, LegendComponent as LegendComponentType, TooltipComponent as TooltipComponentType } from 'echarts/components'
import type { CanvasRenderer as CanvasRendererType } from 'echarts/renderers'

const props = withDefaults(defineProps<{ option: EChartsOption; height?: number; label: string }>(), { height: 280 })
const emit = defineEmits<{select: [index: number]}>()
type ChartModules = [typeof import('echarts/core'), { LineChart: typeof LineChartType; BarChart: typeof BarChartType; PieChart: typeof PieChartType }, { GridComponent: typeof GridComponentType; TooltipComponent: typeof TooltipComponentType; LegendComponent: typeof LegendComponentType }, { CanvasRenderer: typeof CanvasRendererType }]
const host = ref<HTMLElement | null>(null)
let chart: import('echarts/core').ECharts | undefined
let observer: ResizeObserver | undefined
let active = true

async function draw() {
  const [{ use, init }, { LineChart, BarChart, PieChart }, { GridComponent, TooltipComponent, LegendComponent }, { CanvasRenderer }] = await Promise.all([
    import('echarts/core'),
    Promise.all([import('echarts/charts').then(module => module.LineChart), import('echarts/charts').then(module => module.BarChart), import('echarts/charts').then(module => module.PieChart)]).then(([line, bar, pie]) => ({ LineChart: line, BarChart: bar, PieChart: pie })),
    Promise.all([import('echarts/components').then(module => module.GridComponent), import('echarts/components').then(module => module.TooltipComponent), import('echarts/components').then(module => module.LegendComponent)]).then(([grid, tooltip, legend]) => ({ GridComponent: grid, TooltipComponent: tooltip, LegendComponent: legend })),
    import('echarts/renderers').then(module => ({ CanvasRenderer: module.CanvasRenderer })),
  ]) as ChartModules
  if (!active || !host.value) return
  use([LineChart, BarChart, PieChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer])
  chart = init(host.value, undefined, { renderer: 'canvas' })
  chart.setOption(props.option)
  chart.on('click', params => {
    if (typeof params.dataIndex === 'number') emit('select', params.dataIndex)
  })
  observer = new ResizeObserver(() => {
    if (host.value?.clientWidth && host.value.clientHeight) chart?.resize()
  })
  observer.observe(host.value)
}

watch(() => props.option, option => chart?.setOption(option, { notMerge: true }), { deep: true })
onMounted(() => { void draw() })
onBeforeUnmount(() => {
  active = false
  observer?.disconnect()
  chart?.dispose()
  chart = undefined
})
</script>

<template>
  <div ref="host" class="chart" :style="{ height: `${height}px` }" role="img" :aria-label="label" />
</template>

<style scoped>
.chart { width: 100%; min-width: 0; }
</style>
