import { api } from '../api/mockApi.js'

export async function renderEvents(root){
  const p=panel('事件时间线');root.appendChild(p.el)
  const data=await api.events()
  const table=document.createElement('table');table.className='table'
  table.innerHTML='<thead><tr><th>时间</th><th>类型</th><th>资源</th><th>摘要</th></tr></thead><tbody></tbody>'
  p.body.appendChild(table)
  const tbody=table.querySelector('tbody')
  tbody.innerHTML=data.items.map(x=>`<tr><td>${new Date(x.time).toLocaleString()}</td><td>${x.type}</td><td>${x.resource}</td><td>${x.summary}</td></tr>`).join('')
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div');el.appendChild(h3);el.appendChild(body)
  return {el,body}
}
