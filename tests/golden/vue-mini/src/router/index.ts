import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/orders', name: 'OrderList', component: () => import('@/views/OrderList.vue') },
  { path: '/orders/:id', name: 'OrderDetail', component: () => import('@/views/OrderDetail.vue') },
]

export default createRouter({ history: createWebHistory(), routes })
