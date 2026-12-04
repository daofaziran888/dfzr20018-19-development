<template>
  <section class="page" data-module="accompany_doc">
    <header class="page-head">
      <div>
        <h2>随货溯源文件（盖章联）</h2>
        <p class="page-desc">
          随货签发检测文件，车队按指定车辆导出随货证明；签领时凭文件核对车封、装箱标签与对应样品，
          出库核销后把验证过的箱、码及关联样品写入车封回执。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记盖章联
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportList">
          导出盖章联清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">盖章联总数</span>
        <strong class="stat-value">{{ rows.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待签领（已签发）</span>
        <strong class="stat-value">{{ countByStatus('已签发') }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已核销</span>
        <strong class="stat-value">{{ countByStatus('已核销') }}</strong>
      </article>
    </div>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>随车编号</span>
        <input v-model="filters['随车编号']" data-testid="filter-随车编号" placeholder="按随车编号检索" />
      </label>
      <label class="filter-item">
        <span>车封编号</span>
        <input v-model="filters['车封编号']" data-testid="filter-车封编号" placeholder="按车封检索" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th v-for="column in meta.fields" :key="column">{{ column }}</th>
            <th>当前状态</th>
            <th>装箱 / 操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
            <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
            <td>{{ row.status }}</td>
            <td class="row-actions">
              <button class="link" type="button" @click="openDetail(row)">装箱清单</button>
              <button class="link" type="button" @click="openIssue(row)" :disabled="row.status !== '草稿'">
                签发
              </button>
              <button class="link" type="button" @click="openSign(row)" :disabled="row.status !== '已签发'">
                装车签领
              </button>
              <button class="link" type="button" @click="openReprint(row)" :disabled="!['已签发','已签领'].includes(String(row.status))">
                补印更正
              </button>
              <button class="link" type="button" @click="onWriteOff(row)" :disabled="row.status !== '已签领'">
                出库核销
              </button>
              <button class="link" type="button" @click="onExportVehicle(row)">按车导出</button>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td :colspan="meta.fields.length + 2" class="empty-state">暂无盖章联数据，可先登记盖章联</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 登记草稿 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记盖章联（草稿）</h3>
        <label v-for="field in createFieldList" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="requiredCreate.includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 签发：逐箱写车封、标签、报告 -->
    <div v-if="issueTarget" class="modal-backdrop" data-testid="issue-modal">
      <form class="modal" @submit.prevent="submitIssue">
        <h3>签发盖章联 {{ issueTarget.随车编号 }}</h3>
        <p class="page-desc">逐箱填写实际车封（默认本联车封 {{ issueTarget.车封编号 }}）、装箱溯源码与采信检测报告。</p>
        <div v-for="(box, idx) in issueBoxes" :key="idx" class="box-editor">
          <input v-model="box.箱号" placeholder="箱号，如 BOX-201" />
          <input v-model="box.溯源码号" placeholder="溯源码号（标签）" />
          <input v-model="box.检测报告编号" placeholder="检测报告编号（样品）" />
          <button class="btn ghost" type="button" @click="issueBoxes.splice(idx, 1)">删除</button>
        </div>
        <button class="btn" type="button" @click="issueBoxes.push({ 箱号: '', 溯源码号: '', 检测报告编号: '' })">
          增加一箱
        </button>
        <div class="page-actions">
          <button class="btn" type="button" @click="issueTarget = null">取消</button>
          <button class="btn primary" data-testid="submit-issue" type="submit" :disabled="busy">确认签发</button>
        </div>
      </form>
    </div>

    <!-- 签领：司机纸联重新提交 -->
    <div v-if="signTarget" class="modal-backdrop" data-testid="sign-modal">
      <form class="modal" @submit.prevent="submitSign">
        <h3>装车签领 {{ signTarget.随车编号 }}</h3>
        <p class="page-desc">司机持纸联清点：逐箱核对车封、标签与报告；旧联报告与当前版本不符的箱将被拒收。</p>
        <div v-for="(box, idx) in signBoxes" :key="idx" class="box-editor">
          <input v-model="box.箱号" placeholder="箱号" />
          <input v-model="box.车封编号" :placeholder="`车封（本车 ${signTarget.车封编号}）`" />
          <input v-model="box.溯源码号" placeholder="纸联溯源码号" />
          <input v-model="box.检测报告编号" placeholder="纸联检测报告编号" />
          <button class="btn ghost" type="button" @click="signBoxes.splice(idx, 1)">删除</button>
        </div>
        <button class="btn" type="button" @click="fillSignFromDoc">按当前盖章联填充</button>
        <div class="page-actions">
          <button class="btn" type="button" @click="signTarget = null">取消</button>
          <button class="btn primary" data-testid="submit-sign" type="submit" :disabled="busy">提交签领</button>
        </div>
      </form>
    </div>

    <!-- 补印更正 -->
    <div v-if="reprintTarget" class="modal-backdrop" data-testid="reprint-modal">
      <form class="modal" @submit.prevent="submitReprint">
        <h3>补印更正 {{ reprintTarget.随车编号 }}</h3>
        <label class="create-field"><span>箱号</span>
          <select v-model="reprintForm.箱号" data-testid="reprint-box">
            <option value="" disabled>选择浸湿/补印的箱</option>
            <option v-for="box in boxList(reprintTarget)" :key="box.箱号" :value="box.箱号">
              {{ box.箱号 }}（现采信 {{ box.检测报告编号 }}）
            </option>
          </select>
        </label>
        <label class="create-field"><span>新检测报告编号</span>
          <input v-model="reprintForm.新检测报告编号" data-testid="reprint-report" placeholder="须为实际覆盖该箱的复检报告" />
        </label>
        <label class="create-field"><span>更正原因</span>
          <input v-model="reprintForm.原因" data-testid="reprint-reason" placeholder="如：西侧第一箱标签浸湿补印" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="reprintTarget = null">取消</button>
          <button class="btn primary" data-testid="submit-reprint" type="submit" :disabled="busy">确认补印</button>
        </div>
      </form>
    </div>

    <!-- 详情 / 回执 / 旧联核验 -->
    <div v-if="detailTarget" class="modal-backdrop" data-testid="detail-modal">
      <div class="modal modal-wide">
        <h3>盖章联 {{ detailTarget.随车编号 }}（{{ detailTarget.status }} · {{ detailTarget.当前版本 }}）</h3>
        <table class="data-table">
          <thead>
            <tr><th>箱号</th><th>车封编号</th><th>溯源码号（标签）</th><th>检测报告（样品）</th><th>仓储批次</th><th>箱状态</th></tr>
          </thead>
          <tbody>
            <tr v-for="box in boxList(detailTarget)" :key="box.箱号">
              <td>{{ box.箱号 }}</td>
              <td>{{ box.车封编号 }}</td>
              <td>{{ box.溯源码号 }}</td>
              <td>{{ box.检测报告编号 }}</td>
              <td>{{ box.关联仓储批次 ?? '—' }}</td>
              <td>{{ box.箱状态 ?? '待装车' }}</td>
            </tr>
          </tbody>
        </table>

        <h4>旧联核验（旧联在手、新标已贴）</h4>
        <div class="verify-row">
          <input v-model="verifyBoxNo" placeholder="输入箱号" data-testid="verify-box-no" />
          <button class="btn" type="button" @click="onVerify">能否凭原联核验</button>
        </div>
        <pre v-if="verifyResult" class="verify-result" data-testid="verify-result">{{ verifyResult }}</pre>

        <template v-if="detailTarget.车封回执">
          <h4>车封回执（出库核销）</h4>
          <pre class="verify-result">{{ JSON.stringify(detailTarget.车封回执, null, 2) }}</pre>
        </template>

        <h4>版本历史（原随车编号可取回初次签发快照）</h4>
        <ul class="history-list">
          <li v-for="(h, i) in historyList(detailTarget)" :key="i">
            <strong>{{ h.版本 }} · {{ h.类型 }}</strong>（{{ h.日期 }}）{{ h.说明 }}
            <template v-if="h.箱号"> — 箱 {{ h.箱号 }}：{{ h.原检测报告编号 }} → {{ h.新检测报告编号 }}</template>
          </li>
        </ul>
        <div class="page-actions">
          <button class="btn" type="button" @click="detailTarget = null">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ rows.length }} 份盖章联</span>
      <span v-if="message" :class="messageOk ? 'ok-text' : 'error-text'" data-testid="message">{{ message }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  exportVehicleCertificate,
  issueAccompanyDoc,
  listEntries,
  loadAccompanySnapshot,
  reprintAccompanyDoc,
  signAccompanyDoc,
  verifyAccompanyBox,
  writeOffAccompanyDoc,
  type AccompanyBox,
} from '@/api/backend-service'
import { moduleMeta } from '@/data/modules'
import type { EntryRow } from '@/data/types'

const meta = moduleMeta('accompany_doc')
const rows = ref<EntryRow[]>([])
const filters = ref<Record<string, string>>({})
const message = ref('')
const messageOk = ref(true)
const busy = ref(false)

const createFieldList = ['随车编号', '关联发运单', '关联仓储批次', '指定车辆', '车封编号', '签发日期', '备注说明']
const requiredCreate = ['随车编号', '关联发运单', '指定车辆', '车封编号', '签发日期']
const showCreate = ref(false)
const createValues = ref<Record<string, string>>({})

const issueTarget = ref<EntryRow | null>(null)
const issueBoxes = ref<AccompanyBox[]>([])
const signTarget = ref<EntryRow | null>(null)
const signBoxes = ref<Record<string, string>[]>([])
const reprintTarget = ref<EntryRow | null>(null)
const reprintForm = ref({ 箱号: '', 新检测报告编号: '', 原因: '' })
const detailTarget = ref<EntryRow | null>(null)
const verifyBoxNo = ref('')
const verifyResult = ref('')

type HistoryEntry = {
  版本: string
  类型: string
  日期: string
  说明?: string
  箱号?: string
  原检测报告编号?: string
  新检测报告编号?: string
}

function boxList(row: EntryRow): AccompanyBox[] {
  return ((row.装箱清单 as unknown) as AccompanyBox[]) || []
}
function historyList(row: EntryRow): HistoryEntry[] {
  return ((row.版本历史 as unknown) as HistoryEntry[]) || []
}
function countByStatus(status: string): number {
  return rows.value.filter((row) => String(row.status) === status).length
}
function flash(text: string, ok = true) {
  message.value = text
  messageOk.value = ok
}
function resetFilters() {
  filters.value = {}
  void reload()
}

async function reload() {
  const payload = await listEntries('accompany_doc', filters.value)
  rows.value = payload.items
  if (detailTarget.value) {
    const latest = rows.value.find((r) => r.id === detailTarget.value?.id)
    if (latest) detailTarget.value = latest
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(createFieldList.map((f) => [f, '']))
  showCreate.value = true
}
async function submitCreate() {
  busy.value = true
  try {
    const result = await createEntry('accompany_doc', createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    flash(result.message)
    await reload()
  } catch (error) {
    flash(error instanceof Error ? error.message : '登记失败', false)
  } finally {
    busy.value = false
  }
}

async function exportList() {
  try {
    await downloadEntries('accompany_doc', filters.value)
  } catch (error) {
    flash(error instanceof Error ? error.message : '导出失败', false)
  }
}

function openIssue(row: EntryRow) {
  issueTarget.value = row
  issueBoxes.value = boxList(row).length
    ? boxList(row).map((b) => ({ 箱号: b.箱号, 溯源码号: b.溯源码号, 检测报告编号: b.检测报告编号 }))
    : [{ 箱号: '', 溯源码号: '', 检测报告编号: '' }]
}
async function submitIssue() {
  if (!issueTarget.value) return
  busy.value = true
  try {
    const result = await issueAccompanyDoc(String(issueTarget.value.随车编号), issueBoxes.value)
    if (!result.ok) throw new Error(result.message)
    issueTarget.value = null
    flash(result.message)
    await reload()
  } catch (error) {
    flash(error instanceof Error ? error.message : '签发失败', false)
  } finally {
    busy.value = false
  }
}

function openSign(row: EntryRow) {
  signTarget.value = row
  signBoxes.value = boxList(row).map((b) => ({
    箱号: b.箱号,
    车封编号: String(b.车封编号 ?? row.车封编号 ?? ''),
    溯源码号: b.溯源码号,
    检测报告编号: b.检测报告编号,
  }))
}
function fillSignFromDoc() {
  if (!signTarget.value) return
  openSign(signTarget.value)
}
async function submitSign() {
  if (!signTarget.value) return
  busy.value = true
  try {
    const result = await signAccompanyDoc(String(signTarget.value.随车编号), signBoxes.value)
    if (!result.ok) throw new Error(result.message)
    signTarget.value = null
    flash(result.message)
    await reload()
  } catch (error) {
    flash(error instanceof Error ? error.message : '签领失败', false)
  } finally {
    busy.value = false
  }
}

function openReprint(row: EntryRow) {
  reprintTarget.value = row
  reprintForm.value = { 箱号: '', 新检测报告编号: '', 原因: '' }
}
async function submitReprint() {
  if (!reprintTarget.value) return
  busy.value = true
  try {
    const result = await reprintAccompanyDoc(
      String(reprintTarget.value.随车编号),
      reprintForm.value.箱号,
      reprintForm.value.新检测报告编号,
      reprintForm.value.原因,
    )
    if (!result.ok) throw new Error(result.message)
    reprintTarget.value = null
    flash(result.message)
    await reload()
  } catch (error) {
    flash(error instanceof Error ? error.message : '补印失败', false)
  } finally {
    busy.value = false
  }
}

async function onWriteOff(row: EntryRow) {
  try {
    const result = await writeOffAccompanyDoc(String(row.随车编号))
    if (!result.ok) throw new Error(result.message)
    flash(result.message)
    await reload()
  } catch (error) {
    flash(error instanceof Error ? error.message : '核销失败', false)
  }
}

async function onExportVehicle(row: EntryRow) {
  try {
    await exportVehicleCertificate(String(row.车封编号))
    flash(`已按车封 ${row.车封编号} 导出随货证明（仅本车箱）`)
  } catch (error) {
    flash(error instanceof Error ? error.message : '导出失败', false)
  }
}

async function openDetail(row: EntryRow) {
  detailTarget.value = row
  verifyBoxNo.value = ''
  verifyResult.value = ''
  try {
    const snapshot = await loadAccompanySnapshot(String(row.随车编号))
    verifyResult.value = JSON.stringify(snapshot.初次签发 ?? {}, null, 2)
  } catch {
    verifyResult.value = ''
  }
}
async function onVerify() {
  if (!detailTarget.value || !verifyBoxNo.value) return
  try {
    const result = await verifyAccompanyBox(String(detailTarget.value.随车编号), verifyBoxNo.value)
    verifyResult.value = JSON.stringify(result, null, 2)
  } catch (error) {
    verifyResult.value = error instanceof Error ? error.message : '核验失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.box-editor { display: flex; gap: 8px; margin-bottom: 8px; flex-wrap: wrap; }
.box-editor input { flex: 1; min-width: 120px; }
.modal-wide { width: min(880px, 100%); }
.verify-row { display: flex; gap: 8px; margin: 8px 0; }
.verify-result { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 10px; font-size: 12px; max-height: 240px; overflow: auto; }
.history-list { padding-left: 18px; font-size: 13px; line-height: 1.8; }
.ok-text { color: #15803d; }
.row-actions .link:disabled { color: var(--muted); cursor: not-allowed; opacity: .6; }
</style>
