import { api } from '../api/mockApi.js'

export async function renderSettings(root){
  const wrap=document.createElement('div');wrap.className='grid';root.appendChild(wrap)
  const status=panel('状态');wrap.appendChild(status.el)
  const conf=panel('配置');wrap.appendChild(conf.el)
  const [h,r,m,c]=await Promise.all([api.health(),api.ready(),api.metrics(),api.config()])
  status.body.innerHTML=`<div class="list"><div class="row"><div>健康</div><div class="badge">${h.status}</div></div><div class="row"><div>就绪</div><div class="badge">${r.status}</div></div><div class="row"><div>事件</div><div>${m.events}</div></div></div>`
  const table=document.createElement('table');table.className='table';table.innerHTML='<thead><tr><th>键</th><th>值</th></tr></thead><tbody></tbody>'
  conf.body.appendChild(table)
  const tbody=table.querySelector('tbody')
  Object.entries(c).forEach(([k,v])=>{const tr=document.createElement('tr');tr.innerHTML=`<td>${k}</td><td>${String(v)}</td>`;tbody.appendChild(tr)})
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div');el.appendChild(h3);el.appendChild(body)
  return {el,body}
}
