import { api } from '../api/mockApi.js'

export async function renderTasks(root){
  const wrap=document.createElement('div');wrap.className='grid';root.appendChild(wrap)
  const filters=panel('筛选');wrap.appendChild(filters.el)
  const listp=panel('任务列表');wrap.appendChild(listp.el)
  const detailp=panel('任务详情');wrap.appendChild(detailp.el)
  const statusSel=document.createElement('select');['all','waiting','completed'].forEach(s=>{const o=document.createElement('option');o.value=s;o.textContent=s;statusSel.appendChild(o)})
  const query=document.createElement('input');query.className='input';query.placeholder='搜索标题'
  const btnNew=document.createElement('button');btnNew.className='btn primary';btnNew.textContent='新建任务'
  const fc=document.createElement('div');fc.className='controls';fc.appendChild(statusSel);fc.appendChild(query);fc.appendChild(btnNew);filters.body.appendChild(fc)
  const nf=document.createElement('div');nf.className='controls';
  const inTitle=document.createElement('input');inTitle.className='input';inTitle.placeholder='任务标题'
  const inDesc=document.createElement('input');inDesc.className='input';inDesc.placeholder='任务描述（可选）'
  const btnCreate=document.createElement('button');btnCreate.className='btn primary';btnCreate.textContent='添加'
  nf.appendChild(inTitle);nf.appendChild(inDesc);nf.appendChild(btnCreate);filters.body.appendChild(nf)
  const table=document.createElement('table');table.className='table';table.innerHTML='<thead><tr><th>ID</th><th>标题</th><th>状态</th><th>更新时间</th></tr></thead><tbody></tbody>'
  listp.body.appendChild(table)
  const tbody=table.querySelector('tbody')
  const tasks=await api.tasks()
  let cur=null
  function renderRows(){
    const kw=query.value.toLowerCase();const st=statusSel.value
    const filtered=tasks.items.filter(t=>(st==='all'||t.status===st)&&(t.title.toLowerCase().includes(kw)))
    tbody.innerHTML=filtered.map(t=>`<tr data-id="${t.id}"><td>${t.id}</td><td>${t.title}</td><td><span class="badge">${t.status}</span></td><td>${new Date(t.updated_at).toLocaleString()}</td></tr>`).join('')
    Array.from(tbody.querySelectorAll('tr')).forEach(tr=>tr.onclick=()=>showDetail(filtered.find(x=>x.id==tr.dataset.id)))
  }
  function showDetail(t){
    cur=t
    detailp.body.innerHTML=`<div class="list"><div class="row"><div class="badge">${t.status}</div><h2 style="margin:0 0 8px 8px;font-size:16px">${t.title}</h2></div><div>${t.description||''}</div><div class="controls"><button class="btn" id="btn-await">等待</button><button class="btn" id="btn-revalidate">重新校验</button><button class="btn danger" id="btn-cancel">取消</button></div><div class="code" id="out">准备就绪</div></div>`
    detailp.body.querySelector('#btn-await').onclick=async ()=>{const out=detailp.body.querySelector('#out');out.textContent='等待中';const r=await import('../api/mockApi.js').then(m=>m.api.awaitCompletion(t.id));out.textContent=JSON.stringify(r,null,2)}
    detailp.body.querySelector('#btn-revalidate').onclick=async ()=>{const out=detailp.body.querySelector('#out');out.textContent='校验中';const r=await import('../api/mockApi.js').then(m=>m.api.revalidate(t.id));out.textContent=JSON.stringify(r,null,2)}
    detailp.body.querySelector('#btn-cancel').onclick=async ()=>{const out=detailp.body.querySelector('#out');out.textContent='取消中';await import('../api/mockApi.js').then(m=>m.api.cancelTask(t.id));t.status='completed';renderRows();out.textContent='已取消'}
  }
  btnNew.onclick=()=>{inTitle.focus()}
  btnCreate.onclick=async ()=>{
    const title=(inTitle.value||'').trim()
    if(!title) return
    const description=(inDesc.value||'').trim()
    btnCreate.disabled=true
    try{
      const t=await import('../api/mockApi.js').then(m=>m.api.startTask({title,description}))
      tasks.items.unshift(t)
      inTitle.value='';inDesc.value=''
      renderRows();showDetail(t)
    }finally{btnCreate.disabled=false}
  }
  statusSel.onchange=renderRows;query.oninput=renderRows
  renderRows();if(tasks.items.length) showDetail(tasks.items[0])
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div');el.appendChild(h3);el.appendChild(body)
  return {el,body}
}
