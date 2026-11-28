import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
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
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ── 传习工时核定 ────────────────────────────────────────────────

export type HourReview = {
  复审ID: number
  复审类型: string
  状态: string
  应核工时: number
  已抵扣工时: number
  缺口工时: number
  核定范围: [string, string]
  采用签到: string[]
  确认回执?: string
  归档快照?: Record<string, unknown> | null
  撤回待处理?: unknown[]
}

export type HourVoucherCard = {
  凭证ID: number
  凭证编号: string
  签到编号: string
  授课日期: string
  实际工时: number
  有效工时: number
  签到状态: string
  用于复审: string | null
  用于复审ID: number | null
  其他复审缺口: { 复审ID: number; 复审类型: string; 缺口工时: number }[]
}

export type HourLedger = {
  ok: boolean
  artisan: { id: number; 姓名: string }
  vouchers: HourVoucherCard[]
  reviews: HourReview[]
}

async function postHour(path: string, body: Record<string, unknown> = {}): Promise<{ ok: boolean; message: string; [k: string]: unknown }> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  const data = await response.json()
  if (!response.ok) {
    throw new Error(data.detail ?? '工时操作失败')
  }
  return data
}

export async function fetchHourLedger(artisanId: number): Promise<HourLedger> {
  const response = await request(`/api/hours/artisan/${artisanId}/ledger`)
  if (!response.ok) throw new Error('工时台账读取失败')
  return await response.json()
}

export function applyHourVoucher(reviewId: number, voucherId: number) {
  return postHour('/api/hours/apply', { review_id: reviewId, voucher_id: voucherId })
}

export function withdrawSignin(voucherId: number) {
  return postHour(`/api/hours/vouchers/${voucherId}/withdraw`)
}

export function archiveHourReview(reviewId: number) {
  return postHour(`/api/hours/reviews/${reviewId}/archive`)
}

export function reopenHourReview(reviewId: number) {
  return postHour(`/api/hours/reviews/${reviewId}/reopen`)
}

export function openHourReview(payload: {
  artisan_id: number
  kind: string
  required_hours: number
  range_start: string
  range_end: string
  evaluation_id?: number
  remark?: string
}) {
  return postHour('/api/hours/reviews', payload)
}

export function issueHourVoucher(payload: {
  artisan_id: number
  evaluation_id: number
  signin_no: string
  teaching_date: string
  actual_hours: number
  course_name?: string
  remark?: string
}) {
  return postHour('/api/hours/vouchers', payload)
}
