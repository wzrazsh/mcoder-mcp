import { api } from '../api/mockApi.js'

export async function renderLogs(root){
  const wrap=document.createElement('div');wrap.className='grid';root.appendChild(wrap)
  const audit=panel('审计');wrap.appendChild(audit.el)
  const app=panel('应用日志');wrap.appendChild(app.el)
  const al=await api.auditLog()
  const table=document.createElement('table');table.className='table'
  table.innerHTML='<thead><tr><th>时间</th><th>类型</th><th>资源</th><th>摘要</th></tr></thead><tbody></tbody>'
  audit.body.appendChild(table)
  const tbody=table.querySelector('tbody')
  tbody.innerHTML=al.items.map(x=>`<tr><td>${new Date(x.time).toLocaleString()}</td><td>${x.type}</td><td>${x.resource}</td><td>${x.summary}</td></tr>`).join('')
  const pre=document.createElement('div');pre.className='code';pre.textContent='[info] service started\n[info] listening on /mcp'
  app.body.appendChild(pre)
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div');el.appendChild(h3);el.appendChild(body)
  return {el,body}
}
