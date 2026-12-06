<template>
  <div class="order-detail">
    <button data-testid="approve-btn" @click="approve">审批</button>
    <span data-testid="order-state">{{ state }}</span>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import axios from 'axios'

const state = ref('PENDING')

async function approve() {
  const id = 'order-1'
  await axios.post('/orders/' + id + '/approve')
  await axios.get(`/orders/${id}`)
}
</script>
