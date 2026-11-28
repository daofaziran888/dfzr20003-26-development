<template>
  <aside class="hour-ledger" data-testid="hour-ledger">
    <div class="panel-head">
      <h3>传习工时台账 · 传承人「{{ ledger.artisan.姓名 }}」</h3>
      <button class="link" type="button" @click="$emit('close')">收起</button>
    </div>

    <p class="ledger-tip">
      同一段实际授课（同一份签到）只能用于一项复审；下表可核对每次复审采用了哪份签到，以及另一项还缺多少工时。
    </p>

    <section class="ledger-section">
      <h4>认定复审</h4>
      <table class="data-table">
        <thead>
          <tr>
            <th>复审类型</th>
            <th>状态</th>
            <th>应核/已抵扣/缺口（小时）</th>
            <th>核定范围</th>
            <th>采用签到</th>
            <th>回执</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="review in ledger.reviews" :key="review.复审ID" :data-status="review.状态">
            <td>{{ review.复审类型 }}</td>
            <td>{{ review.状态 }}</td>
            <td>{{ review.应核工时 }} / {{ review.已抵扣工时 }} / <strong>{{ review.缺口工时 }}</strong></td>
            <td>{{ review.核定范围[0] }} 至 {{ review.核定范围[1] }}</td>
            <td>{{ review.采用签到.length ? review.采用签到.join('、') : '—' }}</td>
            <td>{{ review.确认回执 ?? '—' }}</td>
            <td class="row-actions">
              <button
                v-if="review.状态 !== '已归档'"
                class="link"
                type="button"
                :data-testid="`archive-${review.复审ID}`"
                :disabled="review.缺口工时 > 0"
                :title="review.缺口工时 > 0 ? '工时未核足，不能归档' : ''"
                @click="onArchive(review.复审ID)"
              >
                归档
              </button>
              <button
                v-else
                class="link"
                type="button"
                :data-testid="`reopen-${review.复审ID}`"
                @click="onReopen(review.复审ID)"
              >
                重新打开
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="ledger-section">
      <h4>师傅工时认定凭证（按签到）</h4>
      <table class="data-table">
        <thead>
          <tr>
            <th>凭证编号</th>
            <th>签到编号</th>
            <th>授课日期</th>
            <th>实际/有效工时</th>
            <th>签到状态</th>
            <th>已用于</th>
            <th>其他复审缺口</th>
            <th>抵扣操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="voucher in ledger.vouchers" :key="voucher.凭证ID">
            <td>{{ voucher.凭证编号 }}</td>
            <td>{{ voucher.签到编号 }}</td>
            <td>{{ voucher.授课日期 }}</td>
            <td>{{ voucher.实际工时 }} / {{ voucher.有效工时 }}</td>
            <td :data-status="voucher.签到状态">{{ voucher.签到状态 }}</td>
            <td>{{ voucher.用于复审 ?? '未使用' }}</td>
            <td>
              <span v-for="gap in voucher.其他复审缺口" :key="gap.复审ID" class="gap-chip">
                {{ gap.复审类型 }} 缺 {{ gap.缺口工时 }}h
              </span>
            </td>
            <td class="row-actions">
              <template v-if="voucher.签到状态 === '有效'">
                <button
                  v-for="review in openReviews"
                  :key="review.复审ID"
                  class="link"
                  type="button"
                  :data-testid="`apply-${voucher.凭证ID}-${review.复审ID}`"
                  @click="onApply(review.复审ID, voucher.凭证ID)"
                >
                  抵{{ review.复审类型 }}
                </button>
              </template>
              <button
                v-else
                class="link danger"
                type="button"
                disabled
                title="签到已撤回，凭证失效"
              >
                已撤回
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <section v-if="archivedSnapshots.length" class="ledger-section">
      <h4>归档查回（历史工时依据 / 得分 / 原签字）</h4>
      <div v-for="item in archivedSnapshots" :key="String(item.原签字)" class="snapshot-card" data-testid="archive-snapshot">
        <p><strong>{{ item.复审类型 }}</strong> · 归档日期 {{ item.归档日期 }}</p>
        <p>评估周期：{{ item.评估周期 }} ｜ 评分结果：{{ item.评分结果 }}</p>
        <p>工时依据：{{ item.已抵扣工时 }} 小时，采用签到 {{ (item.采用签到 as string[]).join('、') }}</p>
        <p>原签字：<em>{{ item.原签字 }}</em></p>
      </div>
    </section>

    <footer class="page-foot">
      <span v-if="message" :class="messageError ? 'error-text' : 'cross-ref-info'">{{ message }}</span>
    </footer>
  </aside>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

import {
  applyHourVoucher,
  archiveHourReview,
  reopenHourReview,
  type HourLedger,
} from '@/api/backend-service'

const props = defineProps<{ ledger: HourLedger }>()
const emit = defineEmits<{ (e: 'changed'): void; (e: 'close'): void }>()

const message = ref('')
const messageError = ref(false)

const openReviews = computed(() => props.ledger.reviews.filter((r) => r.状态 !== '已归档'))
const archivedSnapshots = computed(() =>
  props.ledger.reviews
    .filter((r) => r.归档快照)
    .map((r) => r.归档快照 as Record<string, unknown>),
)

async function run(action: () => Promise<{ ok: boolean; message: string }>) {
  message.value = ''
  try {
    const result = await action()
    message.value = result.message
    messageError.value = !result.ok
    emit('changed')
  } catch (error) {
    message.value = error instanceof Error ? error.message : '工时操作失败'
    messageError.value = true
  }
}

function onApply(reviewId: number, voucherId: number) {
  void run(() => applyHourVoucher(reviewId, voucherId))
}

function onArchive(reviewId: number) {
  void run(() => archiveHourReview(reviewId))
}

function onReopen(reviewId: number) {
  void run(() => reopenHourReview(reviewId))
}
</script>

<style scoped>
.hour-ledger {
  margin-top: 16px;
  padding: 16px;
  border: 1px solid var(--border-color, #d9dde3);
  border-radius: 10px;
  background: #fbfcfe;
}
.ledger-tip {
  margin: 8px 0 12px;
  color: #5b6470;
  font-size: 13px;
}
.ledger-section {
  margin-bottom: 18px;
}
.ledger-section h4 {
  margin: 0 0 8px;
}
.gap-chip {
  display: inline-block;
  margin: 2px 4px 2px 0;
  padding: 1px 8px;
  border-radius: 999px;
  background: #fff3e0;
  color: #b25b00;
  font-size: 12px;
}
.snapshot-card {
  padding: 10px 12px;
  margin-bottom: 8px;
  border-left: 3px solid #2f6fed;
  background: #fff;
  border-radius: 6px;
}
.snapshot-card p {
  margin: 4px 0;
  font-size: 13px;
}
.link.danger {
  color: #c0392b;
}
</style>
