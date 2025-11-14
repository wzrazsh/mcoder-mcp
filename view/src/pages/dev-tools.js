import { api } from '../api/mockApi.js'

export async function renderDevTools(root){
  const wrap=document.createElement('div');wrap.className='grid';root.appendChild(wrap)
  const left=panel('工具目录');wrap.appendChild(left.el)
  const right=panel('执行面板');wrap.appendChild(right.el)
  left.el.style.maxWidth='420px'
  const list=document.createElement('div');list.className='list';left.body.appendChild(list)
  const detail=document.createElement('div');right.body.appendChild(detail)
  const data=await api.tools()
  data.tools.forEach(t=>{
    const a=document.createElement('button');a.className='btn';a.textContent=t.name;a.onclick=()=>showTool(t,detail)
    list.appendChild(a)
  })
}

function showTool(tool,container){
  container.innerHTML=''
  const title=document.createElement('div');title.className='row';title.innerHTML=`<div class="badge">${tool.category}</div><h2 style="margin:0 0 8px 8px;font-size:16px">${tool.name}</h2>`
  container.appendChild(title)
  const form=document.createElement('form');form.className='list';container.appendChild(form)
  const fields={}
  tool.params.forEach(p=>{
    const row=document.createElement('div');row.className='list'
    const label=document.createElement('label');label.textContent=p.name
    const input=p.type==='select'?select(p.options):document.createElement('input')
    input.className='input';input.name=p.name;input.placeholder=p.placeholder||''
    row.appendChild(label);row.appendChild(input);form.appendChild(row);fields[p.name]=input
  })
  const actions=document.createElement('div');actions.className='controls';container.appendChild(actions)
  const run=document.createElement('button');run.className='btn primary';run.textContent='执行';actions.appendChild(run)
  const out=document.createElement('div');out.className='code';container.appendChild(out)
  run.onclick=async (e)=>{
    e.preventDefault();run.disabled=true;out.textContent='执行中'
    const payload=Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,v.value]))
    const res = await import('../api/mockApi.js').then(m=>m.api.execTool(tool.name,payload))
    out.textContent=JSON.stringify(res,null,2)
    run.disabled=false
  }
}

function select(options){
  const s=document.createElement('select')
  options.forEach(o=>{const op=document.createElement('option');op.value=o;op.textContent=o;s.appendChild(op)})
  return s
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div')
  el.appendChild(h3);el.appendChild(body)
  return {el,body}
}
