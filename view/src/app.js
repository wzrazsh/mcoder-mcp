import { renderDashboard } from './pages/dashboard.js'
import { renderDevTools } from './pages/dev-tools.js'
import { renderTasks } from './pages/tasks.js'
import { renderDocs } from './pages/docs.js'
import { renderFiles } from './pages/files.js'
import { renderApprovals } from './pages/approvals.js'
import { renderSoftLocks } from './pages/soft-locks.js'
import { renderPeers } from './pages/peers.js'
import { renderEvents } from './pages/events.js'
import { renderLogs } from './pages/logs.js'
import { renderSettings } from './pages/settings.js'

const routes = {
  '#/dashboard': renderDashboard,
  '#/tools': renderDevTools,
  '#/tasks': renderTasks,
  '#/docs': renderDocs,
  '#/files': renderFiles,
  '#/approvals': renderApprovals,
  '#/locks': renderSoftLocks,
  '#/peers': renderPeers,
  '#/events': renderEvents,
  '#/logs': renderLogs,
  '#/settings': renderSettings
}

function mount(hash){
  const app = document.getElementById('app')
  const render = routes[hash] || renderDashboard
  app.innerHTML = ''
  render(app)
  const links = document.querySelectorAll('.nav a')
  links.forEach(a=>{if(a.getAttribute('href')===hash)a.classList.add('active');else a.classList.remove('active')})
}

window.addEventListener('hashchange',()=>mount(location.hash))
if(!location.hash) location.hash = '#/dashboard'
mount(location.hash)
