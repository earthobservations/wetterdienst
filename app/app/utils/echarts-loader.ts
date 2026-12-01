import { BarChart, CustomChart, LineChart, ScatterChart } from 'echarts/charts'
import { DataZoomInsideComponent, GridComponent, LegendComponent } from 'echarts/components'
import * as echarts from 'echarts/core'
import { SVGRenderer } from 'echarts/renderers'

/**
 * Apache ECharts as the charts need it, and no more: the core, the line, bar, scatter and custom series, the grid, the
 * inside zoom (a pinch and Ctrl with the wheel) and the legend (the Query page's chart of a result, GH-4554), drawn as SVG. No tooltip or axis pointer: the readout of the chart
 * is the component's own (a real element a pointer can move onto, which Escape closes). Imported when a chart is first
 * drawn (`import('~/utils/echarts-loader')`), so that the page, the map's day rows and every route that draws no chart
 * load none of it; a test replaces this module with a recorder.
 */
let registered = false

export function loadEcharts(): typeof echarts {
  if (!registered) {
    echarts.use([LineChart, BarChart, ScatterChart, CustomChart, GridComponent, DataZoomInsideComponent, LegendComponent, SVGRenderer])
    registered = true
  }
  return echarts
}
