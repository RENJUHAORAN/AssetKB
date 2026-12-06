<template>
  <div class="order-list">
    <h1 data-testid="page-title">订单列表</h1>
    <button data-testid="refresh-btn" aria-label="刷新" @click="refresh">刷新</button>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import axios from 'axios'

const orders = ref([])

async function refresh() {
  const res = await axios.get('/orders')
  orders.value = res.data.items
}
</script>
