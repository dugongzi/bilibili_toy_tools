import type {EChartsOption} from 'echarts'
import {eventLabels, type Analytics, type EventName} from './growth.ts'

export interface ChartValue {name: string; value: number; id?: string}
const colors = ['#168aa3', '#4cbaa8', '#6386cd', '#e6b45b', '#cd7f83', '#8c83be', '#76adcd']
export function usageChart(data: {totals: Partial<Analytics['totals']>; claim_cohort: Analytics['claim_cohort']}, stages: readonly EventName[]): EChartsOption {
  const option = horizontalChart(stages.map(event => ({name: eventLabels[event], value: data.totals[event]?.count ?? 0})), '已收到事件次数')
  return {
    ...option,
    grid: {left: 12, right: 45, top: 12, bottom: 55, containLabel: true},
    legend: {bottom: 0, data: ['已收到事件次数', '已关联领取记录数'], textStyle: {fontSize: 11}},
    series: [
      {name: '已收到事件次数', type: 'bar', barMaxWidth: 16, label: {show: true, position: 'right'}, data: stages.map(event => data.totals[event]?.count ?? 0)},
      {name: '已关联领取记录数', type: 'bar', barMaxWidth: 16, label: {show: true, position: 'right'}, data: stages.map(event => data.claim_cohort.stages[event] ?? 0)},
    ],
  }
}
export function distributionChart(values: ChartValue[]): EChartsOption {
  return {
    color: colors,
    tooltip: {trigger: 'item', confine: true, renderMode: 'richText'},
    legend: {type: 'scroll', bottom: 0, textStyle: {color: '#596d83'}},
    series: [{type: 'pie', radius: ['36%', '64%'], center: ['50%', '43%'],
      stillShowZeroSum: false, minShowLabelAngle: 5,
      label: {formatter: '{b}\n{d}%', fontSize: 12, color: '#506278', overflow: 'truncate', width: 115},
      itemStyle: {borderColor: '#fff', borderWidth: 3, borderRadius: 4},
      data: values.filter(row => row.value > 0).map(row => ({name: row.name, value: row.value}))}],
  }
}
export function horizontalChart(values: ChartValue[], seriesName: string): EChartsOption {
  return {
    color: colors,
    tooltip: {trigger: 'axis', confine: true, renderMode: 'richText', axisPointer: {type: 'shadow'}},
    grid: {left: 12, right: 45, top: 12, bottom: 24, containLabel: true},
    xAxis: {type: 'value', minInterval: 1, splitLine: {lineStyle: {color: '#edf1f5'}}, axisLabel: {color: '#76869a'}},
    yAxis: {type: 'category', inverse: true, data: values.map(row => row.name),
      axisLine: {show: false}, axisTick: {show: false},
      axisLabel: {width: 135, overflow: 'truncate', color: '#506278', fontSize: 12}},
    series: [{name: seriesName, type: 'bar', barMaxWidth: 24,
      label: {show: true, position: 'right', color: '#506278'},
      itemStyle: {borderRadius: [0, 4, 4, 0]},
      data: values.map(row => ({value: row.value, name: row.name, id: row.id}))}],
  }
}
export function timeChart(labels: string[], series: {name: string; values: number[]}[]): EChartsOption {
  return {
    color: colors,
    tooltip: {trigger: 'axis', confine: true, renderMode: 'richText'},
    legend: {type: 'scroll', bottom: 0},
    grid: {left: 12, right: 20, top: 20, bottom: 65, containLabel: true},
    xAxis: {type: 'category', data: labels, axisTick: {show: false}, axisLabel: {color: '#76869a', hideOverlap: true}},
    yAxis: {type: 'value', minInterval: 1, splitLine: {lineStyle: {color: '#edf1f5'}}},
    series: series.map(row => ({name: row.name, type: 'line', showSymbol: labels.length < 10,
      connectNulls: false, data: row.values, lineStyle: {width: 2.5}})),
  }
}
