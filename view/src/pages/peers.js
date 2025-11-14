import { api } from '../api/mockApi.js'

export async function renderPeers(root){
  const p=panel('在线协作者');root.appendChild(p.el)
  const data=await api.peers()
  const table=document.createElement('table');table.className='table'
  table.innerHTML='<thead><tr><th>ID</th><th>角色</th><th>最近心跳</th></tr></thead><tbody></tbody>'
  p.body.appendChild(table)
  const tbody=table.querySelector('tbody')
  tbody.innerHTML=data.map(x=>`<tr><td>${x.id}</td><td>${x.role||'-'}</td><td>${new Date(x.last_beat*1000).toLocaleString()}</td></tr>`).join('')
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div');el.appendChild(h3);el.appendChild(body)
  return {el,body}
}
