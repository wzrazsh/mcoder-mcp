import { api } from '../api/mockApi.js'

export async function renderDashboard(root){
  const wrap = document.createElement('div')
  wrap.className='grid cols-3'
  root.appendChild(wrap)
  const health = panel('健康/就绪');wrap.appendChild(health.el)
  const metrics = panel('指标');wrap.appendChild(metrics.el)
  const consistency = panel('一致性');wrap.appendChild(consistency.el)
  const peers = panel('AI开发工具');wrap.appendChild(peers.el)
  const tasks = panel('待办任务');wrap.appendChild(tasks.el)
  const actions = panel('快捷操作');wrap.appendChild(actions.el)
  health.body.innerHTML = '<div class="kpi"><div>健康</div><div class="status">加载中</div></div>'
  metrics.body.innerHTML = '<div class="list"><div class="kpi"><div>Files</div><div>-</div></div><div class="kpi"><div>Events</div><div>-</div></div><div class="kpi"><div>Locks</div><div>-</div></div><div class="kpi"><div>Wait(s)</div><div>-</div></div></div>'
  consistency.body.innerHTML = '<div class="kpi"><div>Channel</div><div>-</div></div>'
  peers.body.innerHTML = '<div class="list"></div>'
  tasks.body.innerHTML = '<div class="list"></div>'
  const btns = document.createElement('div');btns.className='controls';actions.body.appendChild(btns)
  const btnCheck = button('触发一致性检查', async ()=>{btnCheck.disabled=true;btnCheck.textContent='执行中';const job=await api.triggerConsistency();const st=await api.jobStatus(job.job_id);btnCheck.textContent= st.status==='completed'?'已完成':'执行中';});btns.appendChild(btnCheck)
  const btnCleanup = button('清理过期锁', async ()=>{btnCleanup.disabled=true;const r=await api.cleanupLocks();btnCleanup.textContent='已清理'});btns.appendChild(btnCleanup)
  const btnNewTask = button('创建任务', ()=>{location.hash='#/tasks'});btns.appendChild(btnNewTask)
  try {
    const [h,r,m,cr,ps,ts]=await Promise.all([api.health(),api.ready(),api.metrics(),api.channelReport(),api.peers(),api.tasksSummary()])
    health.body.innerHTML = `<div class="list"><div class="kpi"><div>健康</div><div class="status ${h.status==='ok'?'ok':'bad'}">${h.status}</div></div><div class="kpi"><div>就绪</div><div class="status ${r.status==='ok'?'ok':'warn'}">${r.status}</div></div><div class="badge">${new Date(h.ts*1000).toLocaleString()}</div></div>`
    metrics.body.innerHTML = `<div class="list"><div class="kpi"><div>Files</div><div>${m.files}</div></div><div class="kpi"><div>Events</div><div>${m.events}</div></div><div class="kpi"><div>Locks</div><div>${m.locks}</div></div><div class="kpi"><div>Wait(s)</div><div>${m.lock_wait_seconds}</div></div></div>`
    consistency.body.innerHTML = `<div class="list"><div class="kpi"><div>Channel</div><div class="status ${cr.status==='ok'?'ok':'warn'}">${cr.status}</div></div><div>问题数：${cr.issues}</div><div><a href="#/approvals">查看详情</a></div></div>`
    const peersList = ps.map(p=>`<div class="row"><div class="badge">${p.id}</div><div>${new Date(p.last_beat*1000).toLocaleTimeString()}</div></div>`).join('')
    peers.body.innerHTML = `<div class="list">${peersList||'<div class="muted">无在线协作者</div>'}</div>`
    tasks.body.innerHTML = `<div class="list"><div>等待：${ts.waiting}</div><div>完成：${ts.completed}</div><div><a href="#/tasks">前往任务</a></div></div>`
  } catch(e){
    health.body.innerHTML = `<div class="error">加载失败</div>`
  }
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div')
  el.appendChild(h3);el.appendChild(body)
  return {el,body}
}

function button(text,fn){
  const b=document.createElement('button');b.className='btn';b.textContent=text;b.onclick=fn;return b
}
