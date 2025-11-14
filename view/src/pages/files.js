import { api } from '../api/mockApi.js'

export async function renderFiles(root){
  const wrap=document.createElement('div');wrap.className='grid';root.appendChild(wrap)
  const left=panel('文件');wrap.appendChild(left.el)
  const right=panel('预览');wrap.appendChild(right.el)
  left.el.style.maxWidth='420px'
  const search=document.createElement('input');search.className='input';search.placeholder='搜索路径前缀'
  left.body.appendChild(search)
  const list=document.createElement('div');list.className='list';left.body.appendChild(list)
  const idx=await api.filesIndex()
  function draw(){
    const kw=search.value.toLowerCase()
    list.innerHTML=''
    idx.items.filter(p=>p.toLowerCase().includes(kw)).slice(0,200).forEach(p=>{
      const a=document.createElement('button');a.className='btn';a.textContent=p;a.onclick=()=>preview(p,right.body)
      list.appendChild(a)
    })
  }
  search.oninput=draw
  draw()
}

async function preview(path,container){
  container.innerHTML='加载中'
  const chunks=await api.fileChunks(path)
  const pre=document.createElement('div');pre.className='code';pre.textContent=chunks.content
  container.innerHTML='';container.appendChild(pre)
}

function panel(title){
  const el=document.createElement('div');el.className='panel'
  const h3=document.createElement('h3');h3.textContent=title
  const body=document.createElement('div');el.appendChild(h3);el.appendChild(body)
  return {el,body}
}
