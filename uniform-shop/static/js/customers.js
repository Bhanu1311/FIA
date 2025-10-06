let state = { customers: [], editingId: null };

document.addEventListener('DOMContentLoaded', () => {
  const search = document.getElementById('search');
  search.addEventListener('input', debounce(()=>loadCustomers(search.value.trim()), 300));
  document.getElementById('btn-new').addEventListener('click', ()=> openModal());
  document.getElementById('btn-cancel').addEventListener('click', closeModal);
  document.getElementById('form').addEventListener('submit', saveCustomer);
  loadCustomers('');
});

async function loadCustomers(q){
  const r = await fetch(`/api/customers?q=${encodeURIComponent(q||'')}`);
  const j = await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  state.customers = j.customers||[];
  renderTable();
}

function renderTable(){
  const tb = document.querySelector('#tbl tbody');
  tb.innerHTML = state.customers.map(c=>`
    <tr>
      <td>${c.name||''}</td>
      <td>${c.email||''}</td>
      <td>${c.phone||''}</td>
      <td>${c.address||''}</td>
      <td>${segmentBadge(c.segment)}</td>
      <td>${c.ltv!=null? money(c.ltv): ''}</td>
      <td>
        <button class="btn" onclick="openModal(${c.id})">Edit</button>
      </td>
    </tr>
  `).join('');
  document.getElementById('empty').style.display = state.customers.length? 'none': 'block';
}

function segmentBadge(seg){
  if(!seg) return '';
  const map = {
    'Champion': 'btn-success',
    'Loyal': 'btn-info',
    'At Risk': 'btn-warning',
    'Regular': ''
  };
  const cls = map[seg] || '';
  return `<span class="badge ${cls}">${seg}</span>`;
}

function openModal(id){
  state.editingId = id||null;
  const modal = document.getElementById('modal');
  const form = document.getElementById('form');
  form.reset();
  document.getElementById('modal-title').textContent = id? 'Edit Customer':'New Customer';
  if(id){
    const c = state.customers.find(x=>x.id===id);
    if(c){
      form.name.value = c.name||'';
      form.email.value = c.email||'';
      form.phone.value = c.phone||'';
      form.address.value = c.address||'';
    }
  }
  modal.classList.add('show');
}

function closeModal(){ document.getElementById('modal').classList.remove('show'); }

async function saveCustomer(e){
  e.preventDefault();
  const btn = document.getElementById('btn-save');
  disable(btn, true);
  const form = e.target;
  const payload = { name: form.name.value.trim(), email: form.email.value.trim(), phone: form.phone.value.trim(), address: form.address.value.trim() };
  try{
    const r = await fetch(state.editingId? `/api/customers/${state.editingId}`:'/api/customers', {
      method: state.editingId? 'PUT':'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const j = await r.json();
    if(!j.ok) throw new Error(j.error||'Save failed');
    showToast('Saved','success');
    closeModal();
    loadCustomers(document.getElementById('search').value.trim());
  }catch(err){ showToast(err.message,'error'); }
  finally{ disable(btn,false); }
}
