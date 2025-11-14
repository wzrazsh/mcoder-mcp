import { api } from '../api/mockApi.js'

export async function renderSoftLocks(root){
  const p=panel('软锁列表');root.appendChild(p.el)
  const data=await api.softLocks()
  const table=document.createElement('table');table.className='table';
  table.innerHTML='<thead><tr><th>资源</th><th>持有者</th><th>原因</th><th>过期</th><th>操作</th></tr></thead><tbody></tbody>'
  p.body.appendChild(table)
  const tbody=table.querySelector('tbody')
  tbody.innerHTML=data.items.map(x=>`<tr data-res="${encodeURIComponent(x.resource)}"><td>${x.resource}</td><td>${x.owner}</td><td>${x.reason}</td><td>${new Date(x.expires_at).toLocaleString()}</td><td><button class="btn act-renew">续约</button> <button class="btn danger act-release">释放</button></td></tr>`).join('')
  Array.from(tbody.querySelectorAll('.act-renew')).forEach(btn=>btn.onclick=async (e)=>{const tr=e.target.closest('tr');const res=decodeURIComponent(tr.dataset.res);const ttl=prompt('TTL 秒', '600');if(!ttl)return;await import('../api/mockApi.js').then(m=>m.api.renewLock({resource:res,ttl:Number(ttl)}))})
  Array.from(tbody.querySelectorAll('.act-release')).forEach(btn=>btn.onclick=async (e)=>{const tr=e.target.closest('tr');const res=decodeURIComponent(tr.dataset.res);await import('../api/mockApi.js').then(m=>m.api.releaseLock({resource:res}))})
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div');el.appendChild(h3);el.appendChild(body)
  return {el,body}
}
