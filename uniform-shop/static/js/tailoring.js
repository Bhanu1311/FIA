let tState = { jobs: [], customer: null };

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.seg-btn').forEach(b=> b.addEventListener('click', ()=> switchView(b.dataset.view)));
  document.getElementById('btn-new-job').addEventListener('click', ()=> document.getElementById('modal-job').classList.add('show'));
  document.getElementById('job-cancel').addEventListener('click', ()=> document.getElementById('modal-job').classList.remove('show'));
  document.getElementById('form-job').addEventListener('submit', createJob);
  // customer picker wiring
  const btnPick = document.getElementById('tj-select-customer');
  const modal = document.getElementById('tj-modal-customers');
  const closeBtn = document.getElementById('tj-cust-close');
  const search = document.getElementById('tj-cust-search');
  if(btnPick){ btnPick.addEventListener('click', ()=>{ modal.classList.add('show'); loadTjCustomers(); }); }
  if(closeBtn){ closeBtn.addEventListener('click', ()=> modal.classList.remove('show')); }
  if(search){ search.addEventListener('input', debounce(loadTjCustomers, 300)); }
  loadStats(); loadJobs();
});

function switchView(v){ document.querySelectorAll('.seg-btn').forEach(b=> b.classList.toggle('active', b.dataset.view===v)); document.getElementById('board').style.display = v==='board'? 'grid':'none'; document.getElementById('list').style.display = v==='list'? 'block':'none'; }

async function loadStats(){ const r=await fetch('/api/tailoring/stats'); const j=await r.json(); if(!j.ok) return; document.getElementById('t-pending').textContent=j.pending; document.getElementById('t-inprog').textContent=j.in_progress; document.getElementById('t-ready').textContent=j.ready; document.getElementById('t-today').textContent=j.due_today; }

async function loadJobs(){ const r=await fetch('/api/tailoring/jobs'); const j=await r.json(); if(!j.ok){ showToast(j.error,'error'); return; } tState.jobs=j.jobs||[]; renderJobs(); }

function renderJobs(){
  document.querySelectorAll('.col-body').forEach(c=> c.innerHTML='');
  const tbody = document.querySelector('#tbl-jobs tbody'); tbody.innerHTML='';
  tState.jobs.forEach(j=>{
    const statusList = ['Requested','In Progress','Ready','Delivered'];
    const card = document.createElement('div');
    const cls = `job-card status-${(j.status||'').replace(' ','\\ ')}`;
    card.className = cls;
    const due = j.due_date || '—';
    card.innerHTML = `
      <div>
        <div class='title'>${j.job_no} — ${j.customer}</div>
        <div class='meta'>Priority: <span class='badge'>${j.priority||'Normal'}</span> • Due: ${due}</div>
      </div>
      <div>
        <select class='input' onchange='updateStatus(${j.id}, this.value)'>${statusList.map(s=>`<option ${s===j.status?'selected':''}>${s}</option>`).join('')}</select>
      </div>`;
    const col = document.querySelector(`.col-body[data-status='${j.status}']`); if(col) col.appendChild(card);
    tbody.insertAdjacentHTML('beforeend', `<tr><td>${j.job_no}</td><td>${j.customer}</td><td>${j.status}</td><td>${j.priority}</td><td>${j.due_date||''}</td></tr>`);
  });
}

async function createJob(e){
  e.preventDefault(); const f=e.target; const payload=Object.fromEntries(new FormData(f).entries());
  payload.customer_id = Number(payload.customer_id || document.getElementById('tj-customer-id').value || 0);
  if(!payload.customer_id){ showToast('Please select a customer','error'); return; }
  if(payload.order_id==='') delete payload.order_id; else payload.order_id = Number(payload.order_id);
  payload.status = 'Requested';
  try{ const r=await fetch('/api/tailoring/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}); const j=await r.json(); if(!j.ok) throw new Error(j.error||'Failed'); showToast('Job created','success'); document.getElementById('modal-job').classList.remove('show'); loadStats(); loadJobs(); }
  catch(err){ showToast(err.message,'error'); }
}

async function updateStatus(id, status){ const r=await fetch(`/api/tailoring/jobs/${id}/status`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({status})}); const j=await r.json(); if(!j.ok){ showToast(j.error,'error'); return; } loadStats(); loadJobs(); }

async function loadTjCustomers(){
  const q = document.getElementById('tj-cust-search').value||'';
  const r = await fetch(`/api/customers?q=${encodeURIComponent(q)}`); const j = await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  const list = document.getElementById('tj-cust-list');
  list.innerHTML = (j.customers||[]).map(c=> `<div class='item'>
    <div>${c.name} <span class='muted'>${c.email||''}</span></div>
    <div><button class='btn' onclick='selectTjCustomer(${c.id}, ${JSON.stringify('').replace(/"/g,'&quot;')})'>Select</button></div>
  </div>`).join('');
  // Note: We cannot safely inline the name in onclick with quotes; attach after render
  Array.from(list.querySelectorAll('.item')).forEach((el, idx)=>{
    const c = (j.customers||[])[idx];
    const btn = el.querySelector('button');
    btn.addEventListener('click', ()=> selectTjCustomer(c.id, c.name));
  });
}

function selectTjCustomer(id, name){
  tState.customer = {id, name};
  document.getElementById('tj-customer-id').value = id;
  document.getElementById('tj-customer-name').textContent = name || '';
  document.getElementById('tj-modal-customers').classList.remove('show');
}
