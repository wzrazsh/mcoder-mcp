import { api } from '../api/mockApi.js'

export async function renderApprovals(root){
  const wrap=document.createElement('div');wrap.className='grid';root.appendChild(wrap)
  const listp=panel('待办');wrap.appendChild(listp.el)
  const detailp=panel('评审面板');wrap.appendChild(detailp.el)
  const reportp=panel('一致性报告');wrap.appendChild(reportp.el)
  const approvals=await api.approvals()
  const table=document.createElement('table');table.className='table';table.innerHTML='<thead><tr><th>ID</th><th>主题</th><th>状态</th><th>更新时间</th></tr></thead><tbody></tbody>'
  listp.body.appendChild(table)
  const tbody=table.querySelector('tbody')
  tbody.innerHTML=approvals.items.map(a=>`<tr data-id="${a.id}"><td>${a.id}</td><td>${a.subject}</td><td><span class="badge">${a.status}</span></td><td>${new Date(a.updated_at).toLocaleString()}</td></tr>`).join('')
  Array.from(tbody.querySelectorAll('tr')).forEach(tr=>tr.onclick=()=>show(tr.dataset.id))
  async function show(id){
    const a=approvals.items.find(x=>x.id==id)
    detailp.body.innerHTML=`<div class="list"><div class="row"><div class="badge">${a.status}</div><h2 style="margin:0 0 8px 8px;font-size:16px">${a.subject}</h2></div><div>${a.description||''}</div><div class="controls"><button class="btn primary" id="approve">通过</button><button class="btn danger" id="reject">拒绝</button><button class="btn" id="revalidate">重新校验</button></div><div class="code" id="out">待操作</div></div>`
    detailp.body.querySelector('#approve').onclick=()=>decision('approve')
    detailp.body.querySelector('#reject').onclick=()=>decision('reject')
    detailp.body.querySelector('#revalidate').onclick=async ()=>{const out=detailp.body.querySelector('#out');out.textContent='校验中';const r=await import('../api/mockApi.js').then(m=>m.api.revalidate(a.id));out.textContent=JSON.stringify(r,null,2)}
    async function decision(dec){const out=detailp.body.querySelector('#out');out.textContent='提交中';const r=await import('../api/mockApi.js').then(m=>m.api.publishDecision({id:a.id,decision:dec,notes:''}));out.textContent=JSON.stringify(r,null,2)}
  }
  const cr=await api.channelReport()
  reportp.body.innerHTML=`<div class="list"><div class="row"><div>状态</div><div class="badge">${cr.status}</div></div><div>问题：${cr.issues}</div><div><button class="btn" id="trigger">触发检查</button></div></div>`
  reportp.body.querySelector('#trigger').onclick=async ()=>{const b=reportp.body.querySelector('#trigger');b.disabled=true;b.textContent='执行中';const job=await api.triggerConsistency();const st=await api.jobStatus(job.job_id);b.textContent= st.status==='completed'?'已完成':'执行中'}
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div');el.appendChild(h3);el.appendChild(body)
  return {el,body}
}
