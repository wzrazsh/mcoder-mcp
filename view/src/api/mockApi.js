const delay = (ms)=>new Promise(r=>setTimeout(r,ms))
let config = { apiMode:'mock', realApiBase:'' }
try { /* non-blocking */ }
finally {}
async function loadConfig(){
  if(loadConfig._done) return config
  try{
    const res = await fetch('/app-config.json');
    if(res.ok){ config = await res.json() }
  }catch(_){/* ignore */}
  loadConfig._done = true; return config
}

async function getJson(path){
  await delay(60)
  const cfg = await loadConfig()
  const url = cfg.apiMode==='real' ? (cfg.realApiBase + path) : path
  const res = await fetch(url)
  if(!res.ok) throw new Error('HTTP '+res.status)
  return res.json()
}

async function postJson(path, body){
  await delay(60)
  const cfg = await loadConfig()
  const url = cfg.apiMode==='real' ? (cfg.realApiBase + path) : path
  if(cfg.apiMode==='real'){
    const res = await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})})
    if(!res.ok) throw new Error('HTTP '+res.status)
    return res.json()
  }
  return {ok:true}
}

export const api = {
  // 健康/指标
  async health(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/healthz') : getJson('/mock/healthz.json')
  },
  async ready(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/readyz') : getJson('/mock/readyz.json')
  },
  async metrics(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/metrics') : getJson('/mock/metrics.json')
  },
  async channelReport(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/channel-report') : getJson('/mock/channelReport.json')
  },
  async peers(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/peers') : getJson('/mock/peers.json')
  },

  // 任务
  async tasksSummary(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/tasks/summary') : getJson('/mock/tasksSummary.json')
  },
  async tasks(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/tasks') : getJson('/mock/tasks.json')
  },

  // 工具清单（若后端无端点，保持 mock）
  async tools(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/tools') : getJson('/mock/tools.json')
  },

  // 文档/文件
  async docsIndex(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/docs/index') : getJson('/mock/docsIndex.json')
  },
  async docContent(path){
    const cfg = await loadConfig();
    const url = cfg.apiMode==='real' ? (cfg.realApiBase + '/docs/' + encodeURIComponent(path)) : '/mock/docs/'+path
    const r = await fetch(url); return r.text()
  },
  async filesIndex(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/files/index') : getJson('/mock/files.json')
  },
  async fileChunks(path){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/files/chunks?path='+encodeURIComponent(path)) : getJson('/mock/fileChunks.json')
  },

  // 审批/一致性/软锁/事件/审计
  async approvals(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/approvals/pending') : getJson('/mock/approvals.json')
  },
  async softLocks(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/soft-locks') : getJson('/mock/softLocks.json')
  },
  async events(cursor){
    const cfg = await loadConfig();
    const path = cursor? `/events/recent?cursor=${encodeURIComponent(cursor)}`:'/events/recent'
    return cfg.apiMode==='real' ? getJson(path) : getJson('/mock/events.json')
  },
  async auditLog(cursor){
    const cfg = await loadConfig();
    const path = cursor? `/audit-log?cursor=${encodeURIComponent(cursor)}`:'/audit-log'
    return cfg.apiMode==='real' ? getJson(path) : getJson('/mock/auditLog.json')
  },

  // 配置
  async config(){
    const cfg = await loadConfig();
    return cfg.apiMode==='real' ? getJson('/config') : getJson('/mock/config.json')
  },
  async triggerConsistency(){
    const cfg = await loadConfig();
    if(cfg.apiMode==='real'){
      return postJson('/trigger_consistency',{})
    }
    return {job_id:'job-1'}
  },
  async jobStatus(job_id){
    const cfg = await loadConfig();
    if(cfg.apiMode==='real'){
      return getJson('/jobs/'+encodeURIComponent(job_id||''))
    }
    return {status:'completed'}
  },

  async startTask(payload){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/tasks/start',payload)
    return {id:'T'+Date.now(),status:'waiting',title:payload.title,description:payload.description||'',updated_at:new Date().toISOString()}
  },
  async awaitCompletion(task_id){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/tasks/await_completion',{task_id})
    return {completed:false}
  },
  async getTaskStatus(task_id){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return getJson('/tasks/'+encodeURIComponent(task_id))
    return {id:task_id,status:'waiting'}
  },
  async revalidate(task_id){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/tasks/revalidate',{task_id})
    return {ok:true,checks:[{name:'health',status:'ok'}]}
  },
  async cancelTask(task_id){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/tasks/cancel',{task_id})
    return {ok:true}
  },

  async requestReview(payload){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/approvals/request_review',payload)
    return {id:'A'+Date.now()}
  },
  async publishDecision(payload){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/approvals/publish_decision',payload)
    return {ok:true}
  },
  async handoffTask(payload){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/tasks/handoff',payload)
    return {ok:true}
  },

  async lockResource(payload){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/locks/acquire',payload)
    return {ok:true}
  },
  async renewLock(payload){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/locks/renew',payload)
    return {ok:true}
  },
  async releaseLock(payload){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/locks/release',payload)
    return {ok:true}
  },
  async cleanupLocks(){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/locks/cleanup',{})
    return {count:1}
  },

  async execTool(name, params){
    const cfg = await loadConfig()
    if(cfg.apiMode==='real') return postJson('/tools/execute',{name,params})
    return {event_id:'evt-'+Date.now(),ok:true,output:{name,params}}
  }
}
