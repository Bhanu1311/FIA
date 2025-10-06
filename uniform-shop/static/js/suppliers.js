let sup = { list: [], editingId: null };

document.addEventListener('DOMContentLoaded', () => {
  const s = document.getElementById('search');
  s.addEventListener('input', debounce(()=>load(s.value.trim()), 250));
  document.getElementById('btn-add').addEventListener('click', ()=> openModal());
  document.getElementById('btn-cancel').addEventListener('click', closeModal);
  document.getElementById('form').addEventListener('submit', save);
  load('');
});

async function load(q){
  const r = await fetch(`/api/suppliers?q=${encodeURIComponent(q||'')}`); const j = await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  sup.list = j.suppliers||[]; render();
}

function render(){
  const tb = document.querySelector('#tbl tbody');
  tb.innerHTML = sup.list.map(x=>`
    <tr>
      <td>${x.name}</td>
      <td>${x.contact_person||''}</td>
      <td>${x.phone||''}</td>
      <td>${x.email||''}</td>
      <td>${x.address||''}</td>
      <td><button class="btn" onclick="openModal(${x.id})">Edit</button></td>
    </tr>
  `).join('');
  document.getElementById('empty').style.display = sup.list.length? 'none':'block';
}

function openModal(id){
  sup.editingId = id||null; const m=document.getElementById('modal'); const f=document.getElementById('form');
  f.reset(); document.getElementById('modal-title').textContent = id? 'Edit Supplier':'Add Supplier';
  if(id){ const x=sup.list.find(y=>y.id===id); if(x){ ['name','contact_person','phone','email','address'].forEach(k=>f[k].value=x[k]||''); } }
  m.classList.add('show');
}
function closeModal(){ document.getElementById('modal').classList.remove('show'); }

async function save(e){
  e.preventDefault(); const f=e.target; const btn=document.getElementById('btn-save'); disable(btn,true);
  const data = Object.fromEntries(new FormData(f).entries());
  try{
    const r = await fetch(sup.editingId? `/api/suppliers/${sup.editingId}`:'/api/suppliers', { method: sup.editingId?'PUT':'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(data)});
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Save failed');
    showToast('Saved','success'); closeModal(); load(document.getElementById('search').value.trim());
  }catch(err){ showToast(err.message,'error'); }
  finally{ disable(btn,false); }
}

