import { fetchJson, postJson, request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult, CrossModuleResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const result: PageResult = await fetchJson(`/api/${key}?${query}`)
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  return await postJson(`/api/${key}`, { values })
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  return await postJson(`/api/${key}/${id}/actions`, { action })
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await fetch(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  return await fetchJson('/api/overview')
}

/** 跨模块关联查询：查询 target 模块中引用 source 模块中 sourceId 的记录 */
export async function crossModuleQuery(
  sourceModule: string,
  sourceId: number,
  targetModule: string,
  linkField?: string,
): Promise<CrossModuleResult> {
  const params = new URLSearchParams()
  if (linkField) params.set('link_field', linkField)
  const query = params.toString()
  return await fetchJson(`/api/cross/${sourceModule}/${sourceId}/${targetModule}${query ? '?' + query : ''}`)
}

/** 查看模块的跨模块引用关系 */
export async function moduleReferences(module: string): Promise<{
  module: string
  entity: string
  references_out: Record<string, string>
  referenced_by: { module: string; via_field: string }[]
}> {
  return await fetchJson(`/api/refs/${module}`)
}

/** 全程链路追踪：从任意模块的记录出发，获取完整上下游链路 */
export async function traceEntryChain(
  module: string,
  entryId: number,
): Promise<{
  entry: { module: string; id: number; data: Record<string, unknown> }
  upstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  downstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  upstream_count: number
  downstream_count: number
}> {
  return await fetchJson(`/api/trace/${module}/${entryId}`)
}

/** 全链路完整性校验：检查所有三条业务链路的跨模块引用是否都有效 */
export type ChainCheckReport = {
  [variety: string]:
    | { entries: number; errors: string[]; status: string }
    | { total_chains: number; total_errors: number; all_valid: boolean }
  _summary: { total_chains: number; total_errors: number; all_valid: boolean }
}
export async function checkChains(): Promise<ChainCheckReport> {
  return await fetchJson('/api/chains/check')
}

// ---------------------------------------------------------------- 随货溯源文件（盖章联）
export type AccompanyBox = {
  箱号: string
  车封编号?: string
  溯源码号: string
  检测报告编号: string
  关联仓储批次?: string
  箱状态?: string
  备注?: string
}

/** 签发盖章联：逐箱写入实际车封、装箱标签（溯源码）与采信检测报告 */
export async function issueAccompanyDoc(
  docNo: string,
  boxes: AccompanyBox[],
): Promise<ActionResult> {
  return await postJson(`/api/accompany_doc/by-no/${encodeURIComponent(docNo)}/issue`, { boxes })
}

/** 补印更正：更正指定箱采信的检测报告，旧版快照保留 */
export async function reprintAccompanyDoc(
  docNo: string,
  boxNo: string,
  newReportNo: string,
  reason: string,
): Promise<ActionResult> {
  return await postJson(`/api/accompany_doc/by-no/${encodeURIComponent(docNo)}/reprint`, {
    箱号: boxNo,
    新检测报告编号: newReportNo,
    原因: reason,
  })
}

/** 装车签领：司机持纸联重新提交，逐箱核对车封、标签与报告覆盖 */
export async function signAccompanyDoc(
  docNo: string,
  boxes: Record<string, string>[],
): Promise<ActionResult> {
  return await postJson(`/api/accompany_doc/by-no/${encodeURIComponent(docNo)}/sign`, { boxes })
}

/** 出库发运核销：把验证过的箱、码及关联样品写入车封回执 */
export async function writeOffAccompanyDoc(docNo: string): Promise<ActionResult> {
  return await postJson(`/api/accompany_doc/by-no/${encodeURIComponent(docNo)}/write-off`, {})
}

/** 旧联在手而新标已贴：判断原联能否核验本箱，还是需取盖章续联 */
export async function verifyAccompanyBox(
  docNo: string,
  boxNo: string,
): Promise<Record<string, unknown>> {
  const params = new URLSearchParams({ doc_no: docNo, box_no: boxNo })
  return await fetchJson(`/api/accompany_doc/verify?${params.toString()}`)
}

/** 以原随车编号取回初次签发时的样品与标签快照 */
export async function loadAccompanySnapshot(docNo: string): Promise<Record<string, unknown>> {
  return await fetchJson(`/api/accompany_doc/by-no/${encodeURIComponent(docNo)}/snapshot`)
}

/** 车队按指定车辆（车封）导出随货证明 CSV */
export async function exportVehicleCertificate(seal: string): Promise<void> {
  const response = await request(`/api/accompany_doc/export-vehicle?seal=${encodeURIComponent(seal)}`)
  if (!response.ok) throw new Error('随货证明导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `accompany_${seal}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}