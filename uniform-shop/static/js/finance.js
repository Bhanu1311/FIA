document.addEventListener('DOMContentLoaded', ()=>{
  // default dates: last 30 days
  const to=new Date(), from=new Date(); from.setDate(from.getDate()-30);
  document.getElementById('f-to').value = to.toISOString().slice(0,10);
  document.getElementById('f-from').value = from.toISOString().slice(0,10);
  document.getElementById('f-apply').addEventListener('click', loadAll);
  document.getElementById('acc-form').addEventListener('submit', onCreateAccount);
  document.getElementById('entry-form').addEventListener('submit', onAddEntry);
  const ed = document.querySelector('#entry-form [name="entry_date"]'); if(ed) ed.value = new Date().toISOString().slice(0,10);
  loadAccounts().then(loadAll);
});

async function loadAccounts(){
  const r = await fetch('/api/finance/accounts'); const j=await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  const sel = document.getElementById('entry-account');
  sel.innerHTML = (j.accounts||[]).map(a=>`<option value='${a.id}'>${a.name} (${a.type})</option>`).join('');
}

async function loadAll(){ await Promise.all([loadSummary(), loadEntries(), loadByAccount()]); }

async function loadSummary(){
  const from = document.getElementById('f-from').value, to = document.getElementById('f-to').value;
  const r = await fetch(`/api/finance/summary?from=${from}&to=${to}`); const j=await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  document.getElementById('sum-income').textContent = money(j.income_total);
  document.getElementById('sum-expense').textContent = money(j.expense_total);
  const net = Number(j.net||0); const el=document.getElementById('sum-net'); el.textContent = money(net); el.style.color = net>=0 ? 'var(--success)':'var(--danger)';
}

async function loadEntries(){
  const from = document.getElementById('f-from').value, to = document.getElementById('f-to').value;
  const r = await fetch(`/api/finance/entries?from=${from}&to=${to}`); const j=await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  const tb = document.querySelector('#entries tbody');
  tb.innerHTML = (j.entries||[]).map(e=>`<tr>
    <td>${e.entry_date}</td><td>${e.account_name}</td><td>${money(e.amount)}</td><td>${e.description||''}</td>
    <td><button class='btn' onclick='delEntry(${e.id})'>Delete</button></td>
  </tr>`).join('');
}

async function loadByAccount(){
  const from = document.getElementById('f-from').value, to = document.getElementById('f-to').value;
  const r = await fetch(`/api/finance/summary?from=${from}&to=${to}`); const j=await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  const tb = document.querySelector('#by-account tbody');
  tb.innerHTML = (j.by_account||[]).map(x=>`<tr><td>${x.account}</td><td>${money(x.total)}</td></tr>`).join('');
}

async function onCreateAccount(e){
  e.preventDefault(); const fd=new FormData(e.target); const name=fd.get('name'), type=fd.get('type');
  const btn=document.getElementById('acc-save'); disable(btn,true);
  try{ const r=await fetch('/api/finance/accounts',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,type})}); const j=await r.json(); if(!j.ok) throw new Error(j.error||'Failed'); showToast('Account created','success'); e.target.reset(); await loadAccounts(); }
  catch(err){ showToast(err.message,'error'); }
  finally{ disable(btn,false); }
}

async function onAddEntry(e){
  e.preventDefault(); const fd=new FormData(e.target);
  const payload = Object.fromEntries(fd.entries()); payload.amount = Number(payload.amount); payload.account_id = Number(payload.account_id);
  const btn=document.getElementById('entry-add'); disable(btn,true);
  try{ const r=await fetch('/api/finance/entries',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}); const j=await r.json(); if(!j.ok) throw new Error(j.error||'Failed'); showToast('Entry added','success'); e.target.reset(); await loadAll(); }
  catch(err){ showToast(err.message,'error'); }
  finally{ disable(btn,false); }
}

async function delEntry(id){
  if(!confirm('Delete this entry?')) return;
  const r = await fetch(`/api/finance/entries/${id}`,{method:'DELETE'}); const j=await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  showToast('Deleted','success'); loadAll();
}

