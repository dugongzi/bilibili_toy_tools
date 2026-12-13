import { createRouter, createWebHistory } from 'vue-router'
import { currentUser, isLoggedIn, restoreSession } from '../utils/auth'
import LoginView from '../views/LoginView.vue'
import DashboardView from '../views/DashboardView.vue'
import AccountsView from '../views/AccountsView.vue'
import VideosView from '../views/VideosView.vue'
import UsersView from '../views/UsersView.vue'
import ModuleView from '../views/ModuleView.vue'
import RuntimeLogsView from '../views/RuntimeLogsView.vue'
import BenchmarkView from '../views/BenchmarkView.vue'
import CategoryManagementView from '../views/CategoryManagementView.vue'
import AnalyticsView from '../views/AnalyticsView.vue'
import RecommendationsView from '../views/RecommendationsView.vue'

export const modules = [
  { path: '/dashboard', title: '数据概览', icon: 'dashboard', group: '工作空间', description: '查看近期访问、视频与领取数据', component: DashboardView },
  { path: '/analytics', title: '领取统计', icon: 'dashboard', group: '工作空间', description: '查看事件汇总、每日明细与三连累计', component: AnalyticsView },
  { path: '/recommendations', title: '推荐方案', icon: 'settings', group: '工作空间', description: '配置多作者推荐规则与概率', component: RecommendationsView },
  { path: '/accounts', title: '账号管理', icon: 'site', group: '工作空间', description: '导入并管理 UP 主数据', component: AccountsView },
  { path: '/videos', title: '视频管理', icon: 'resource', group: '工作空间', description: '切换 UP 主，管理视频内容', component: VideosView },
  { path: '/categories', title: '分类管理', icon: 'content', group: '工作空间', description: '分别管理账号分类与视频分类', component: CategoryManagementView },
  { path: '/users', title: '用户管理', icon: 'content', group: '系统管理', description: '配置允许登录本站的用户账号', component: UsersView },
  { path: '/site-settings', title: '站点设置', icon: 'settings', group: '系统管理', description: '站点基础配置', component: ModuleView },
  { path: '/runtime-logs', title: '运行日志', icon: 'diagnostics', group: '系统管理', description: '查看当前进程运行日志', component: RuntimeLogsView },
] as const

export const benchmarkModules = [
  { path: '/benchmark/dashboard', title: '数据概览', icon: 'dashboard', group: '对标空间', description: '查看对标账号与视频表现', component: BenchmarkView },
  { path: '/benchmark/accounts', title: '对标账号', icon: 'site', group: '对标空间', description: '浏览关注的对标 UP 主', component: BenchmarkView },
  { path: '/benchmark/categories', title: '分类管理', icon: 'content', group: '对标空间', description: '管理共享账号分类与视频分类', component: CategoryManagementView },
  { path: '/benchmark/videos', title: '对标视频', icon: 'resource', group: '对标空间', description: '按 UP 主和关键词查看对标视频', component: BenchmarkView },
] as const

export const workspaces = [
  { id: 'work', title: '工作空间', dashboard: '/dashboard', modules },
  { id: 'benchmark', title: '对标空间', dashboard: '/benchmark/dashboard', modules: benchmarkModules },
] as const

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: LoginView },
    {
      path: '/', component: () => import('../layouts/AdminLayout.vue'), redirect: '/dashboard',
      children: workspaces.flatMap((workspace) => workspace.modules.map((item) => ({
        path: item.path.slice(1),
        component: item.component,
        meta: { title: item.title, description: item.description, icon: item.icon, workspace: workspace.id },
      }))),
    },
    { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
  ],
})

router.beforeEach(async (to) => {
  try { await restoreSession() } catch { /* 服务暂不可用时可在登录页重试。 */ }
  if (to.path !== '/login' && !isLoggedIn()) return '/login'
  if (['/users', '/runtime-logs'].includes(to.path) && !currentUser.value.is_admin) return '/dashboard'
  if (to.path === '/login' && isLoggedIn()) return '/dashboard'
})

router.afterEach((to) => {
  document.title = `${to.meta.title ?? '登录'} · BiliToy Tools`
})

export default router
