import { BarChart, CustomChart, LineChart, ScatterChart } from 'echarts/charts'
import { DataZoomInsideComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import * as echarts from 'echarts/core'
import { CanvasRenderer, SVGRenderer } from 'echarts/renderers'

/**
 * Apache ECharts as the charts need it, and no more: the core, the line, bar, scatter and custom series, the grid, the
 * inside zoom (a pinch and Ctrl with the wheel), the legend and the tooltip with its axis pointer (the Query page's chart of a result,
 * GH-4554, GH-4664), drawn as SVG, or as canvas where the Query page's chart has many elements (neither needs `eval`). The live example of the documentation sets
 * one too, made the same way. The other charts set no tooltip: their readout is the component's own (a real element a pointer can move onto, which Escape closes), as the Query
 * page's tooltip is made to be (it can be entered, and Escape closes it). Imported when a chart is first
 * drawn (`import('~/utils/echarts-loader')`), so that the page, the map's day rows and every route that draws no chart
 * load none of it; a test replaces this module with a recorder.
 */
let registered = false

export function loadEcharts(): typeof echarts {
  if (!registered) {
    echarts.use([LineChart, BarChart, ScatterChart, CustomChart, GridComponent, DataZoomInsideComponent, LegendComponent, TooltipComponent, SVGRenderer, CanvasRenderer])
    registered = true
  }
  return echarts
}
