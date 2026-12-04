import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import AccompanyDocView from '@/views/AccompanyDocView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 随货溯源文件含箱级签发/补印/签领/核销，使用专用视图，需排在通用模块路由之前
    { path: '/accompany_doc', name: 'accompany_doc', component: AccompanyDocView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
