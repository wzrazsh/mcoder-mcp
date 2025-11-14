import { api } from '../api/mockApi.js'

export async function renderDocs(root){
  const wrap=document.createElement('div');wrap.className='grid';root.appendChild(wrap)
  const left=panel('文档库');wrap.appendChild(left.el)
  const right=panel('预览');wrap.appendChild(right.el)
  left.el.style.maxWidth='420px'
  const list=document.createElement('div');list.className='list';left.body.appendChild(list)
  const idx=await api.docsIndex()
  idx.items.forEach(it=>{
    const a=document.createElement('button');a.className='btn';a.textContent=it.title;a.onclick=async()=>{
      right.body.innerHTML='加载中'
      const text=await api.docContent(it.path)
      const tabs=document.createElement('div');tabs.className='tabs'
      const t1=tab('预览',true,()=>{pre.innerHTML=escapeHtml(text).replace(/\n/g,'<br/>')})
      const t2=tab('源码',false,()=>{pre.textContent=text})
      tabs.appendChild(t1);tabs.appendChild(t2)
      const pre=document.createElement('div');pre.className='code'
      right.body.innerHTML='';right.body.appendChild(tabs);right.body.appendChild(pre)
      t1.click()
    }
    list.appendChild(a)
  })
}

function escapeHtml(str){
  return str.replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]))
}

function tab(text,active,cb){
  const el=document.createElement('div');el.className='tab'+(active?' active':'');el.textContent=text;el.onclick=()=>{el.parentElement.querySelectorAll('.tab').forEach(x=>x.classList.remove('active'));el.classList.add('active');cb()};return el
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div');el.appendChild(h3);el.appendChild(body)
  return {el,body}
}
