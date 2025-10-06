let inv = { items: [], editingId: null, adjustId: null };
let optState = { policyId: null, reorderId: null, reorderQty: 0, reorderCost: 0, histId: null, histWindow: 90 };

document.addEventListener('DOMContentLoaded', () => {
  // Tabs
  const tabKey = 'ss_inv_tab';
  function setTab(name){
    const isList = name !== 'opt';
    document.getElementById('tab-btn-list').classList.toggle('active', isList);
    document.getElementById('tab-btn-opt').classList.toggle('active', !isList);
    document.getElementById('tab-list').classList.toggle('active', isList);
    document.getElementById('tab-opt').classList.toggle('active', !isList);
    localStorage.setItem(tabKey, name);
    if(!isList){ loadOptimization(); }
  }
  document.getElementById('tab-btn-list').addEventListener('click', ()=> setTab('list'));
  document.getElementById('tab-btn-opt').addEventListener('click', ()=> setTab('opt'));

  const s = document.getElementById('search');
  s.addEventListener('input', debounce(()=>load(), 250));
  document.getElementById('status').addEventListener('change', load);
  document.getElementById('lowonly').addEventListener('change', load);
  document.getElementById('btn-add').addEventListener('click', ()=> openItem());
  document.getElementById('item-cancel').addEventListener('click', ()=> document.getElementById('modal-item').classList.remove('show'));
  document.getElementById('form-item').addEventListener('submit', saveItem);
  document.getElementById('adj-cancel').addEventListener('click', ()=> document.getElementById('modal-adjust').classList.remove('show'));
  document.getElementById('form-adjust').addEventListener('submit', saveAdjust);
  document.getElementById('opt-refresh').addEventListener('click', loadOptimization);
  const wnd = document.getElementById('opt-window'); if(wnd){
    const k='ss_opt_window'; const saved = Number(localStorage.getItem(k)||0); if(saved){ wnd.value=saved; }
    wnd.addEventListener('change', ()=>{ const v = Math.max(14, Math.min(365, Number(wnd.value)||90)); wnd.value=v; localStorage.setItem(k, v); loadOptimization(); });
  }
  const bulk = document.getElementById('opt-reorder-selected'); if(bulk){ bulk.addEventListener('click', openReorderConfirm); }
  const selAll = document.getElementById('opt-select-all'); if(selAll){ selAll.addEventListener('change', ()=>{
    document.querySelectorAll('#opt-table .opt-select').forEach(cb=> cb.checked = selAll.checked);
  }); }
  const help = document.getElementById('opt-help'); if(help){ help.addEventListener('click', ()=> document.getElementById('modal-opt-help').classList.add('show')); }
  const helpClose = document.getElementById('opt-help-close'); if(helpClose){ helpClose.addEventListener('click', ()=> document.getElementById('modal-opt-help').classList.remove('show')); }
  const rcCancel = document.getElementById('reorder-confirm-cancel'); if(rcCancel){ rcCancel.addEventListener('click', ()=> document.getElementById('modal-reorder-confirm').classList.remove('show')); }
  const rcCreate = document.getElementById('reorder-confirm-create'); if(rcCreate){ rcCreate.addEventListener('click', submitReorderConfirm); }
  const rcView = document.getElementById('reorder-view-drafts'); if(rcView){ rcView.addEventListener('click', ()=>{ window.location.href='/orders?tab=purchase&po_status=Draft'; }); }
  const rcClose = document.getElementById('reorder-result-close'); if(rcClose){ rcClose.addEventListener('click', ()=>{
    document.getElementById('modal-reorder-confirm').classList.remove('show');
    // reset modal state
    document.getElementById('reorder-result').style.display='none';
    document.getElementById('reorder-result-actions').style.display='none';
    document.getElementById('reorder-confirm-actions').style.display='flex';
    document.getElementById('reorder-summary').style.display='block';
    document.getElementById('reorder-supplier-summary').style.display='block';
  }); }
  load();
  setTab(localStorage.getItem(tabKey) || 'list');
});

async function load(){
  const q = document.getElementById('search').value.trim();
  const status = document.getElementById('status').value;
  const lowonly = document.getElementById('lowonly').checked;
  const r = await fetch(`/api/inventory?q=${encodeURIComponent(q)}&status=${encodeURIComponent(status)}&low_stock=${lowonly}`);
  const j = await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  inv.items = j.items||[]; render();
}

function render(){
  const tb = document.querySelector('#tbl tbody');
  tb.innerHTML = inv.items.map(x=>{
    const low = Number(x.on_hand) <= Number(x.min_level);
    return `<tr>
      <td>${x.sku}<div class="muted">${x.item_name}</div></td>
      <td>${x.category}</td>
      <td>${x.use_case}</td>
      <td>${x.size||''}</td>
      <td>${x.on_hand} ${low? '<span class="badge">Running Low</span>':''}</td>
      <td>${money(x.cost_price)}</td>
      <td>${money(x.selling_price)}</td>
      <td>${x.status}</td>
      <td>
        <button class="btn" onclick="openItem(${x.id})">Edit</button>
        <button class="btn" onclick="openAdjust(${x.id})">Adjust</button>
        <button class="btn" onclick="toggleStatus(${x.id}, '${x.status==='Active'?'Inactive':'Active'}')">${x.status==='Active'?'Deactivate':'Activate'}</button>
      </td>
    </tr>`;
  }).join('');
  document.getElementById('empty').style.display = inv.items.length? 'none':'block';
}

function openItem(id){
  inv.editingId = id||null; const m = document.getElementById('modal-item'); const f = document.getElementById('form-item'); f.reset();
  document.getElementById('item-title').textContent = id? 'Edit Item':'Add Item';
  if(id){
    const x = inv.items.find(i=>i.id===id);
    if(x){
      const keys = ['sku','item_name','category','use_case','supplier','size','on_hand','min_level','cost_price','selling_price','status','lead_time_days','order_cost','holding_cost_rate','service_level','demand_window_days'];
      for(const k of keys){ if(f[k]) f[k].value = (x[k]??''); }
    }
  }
  m.classList.add('show');
}

async function saveItem(e){
  e.preventDefault(); const f = e.target; const btn = document.getElementById('item-save'); disable(btn,true);
  const data = Object.fromEntries(new FormData(f).entries());
  ['on_hand','min_level','cost_price','selling_price','lead_time_days','order_cost','holding_cost_rate','service_level','demand_window_days']
    .forEach(k=>{ if(k in data && data[k]!=='' ) data[k]=Number(data[k]); });
  try{
    const r = await fetch(inv.editingId? `/api/inventory/${inv.editingId}`:'/api/inventory', {
      method: inv.editingId? 'PUT':'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(data)
    });
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Save failed');
    showToast(`Saved${j.sku? ' (SKU '+j.sku+')':''}`,'success'); document.getElementById('modal-item').classList.remove('show'); load(); loadOptimization();
  }catch(err){ showToast(err.message,'error'); }
  finally{ disable(btn,false); }
}

function openAdjust(id){ inv.adjustId=id; document.getElementById('form-adjust').reset(); document.getElementById('modal-adjust').classList.add('show'); }

async function saveAdjust(e){
  e.preventDefault(); const f = e.target; const btn = document.getElementById('adj-save'); disable(btn,true);
  const payload = { delta: Number(f.delta.value), reason: f.reason.value, note: f.note.value };
  try{
    const r = await fetch(`/api/inventory/${inv.adjustId}/adjust`, { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)});
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Failed');
    showToast('Adjusted','success'); document.getElementById('modal-adjust').classList.remove('show'); load();
  }catch(err){ showToast(err.message,'error'); }
  finally{ disable(btn,false); }
}

async function toggleStatus(id, status){
  const r = await fetch(`/api/inventory/${id}/status`, { method:'PATCH', headers:{'Content-Type':'application/json'}, body: JSON.stringify({status}) });
  const j = await r.json(); if(!j.ok){ showToast(j.error,'error'); return; } load();
}

async function loadOptimization(){
  try{
    const wnd = document.getElementById('opt-window');
    const w = wnd? Number(wnd.value)||90 : (window.SS_OPT_WINDOW_DEFAULT||90);
    const r = await fetch(`/api/inventory/optimization?window_days=${w}`);
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Failed');
    const tb = document.querySelector('#opt-table tbody');
    const rowsData = j.rows||[];
    window.optRows = rowsData;
    const rows = rowsData.map(x=> {
      const canOrder = Number(x.suggested_order ?? x.suggested) > 0;
      const qty = Number(x.suggested_order ?? x.suggested) || 0;
      const orderBtn = canOrder ? `<button class="btn primary" onclick="openReorder(${x.item_id}, ${qty}, ${Number(x.cost_price)||0})">Add to Draft PO</button>` : `<button class="btn disabled">Add to Draft PO</button>`;
      const histBtn = `<button class="btn" onclick="openHistory(${x.item_id}, ${Number(x.window_days)||90})">History</button>`;
      const policyBtn = (window.SS_ROLE === 'Owner') ? `<button class="btn" onclick="openPolicy(${x.item_id})">Policy</button>` : '';
      const actions = `${orderBtn} ${histBtn} ${policyBtn}`;
      const rop = Number(x.reorder_point ?? x.rop)||0;
      const onh = Number(x.on_hand)||0;
      const onHandCell = (onh <= rop) ? `<span class="badge-rop-warn">${onh}</span>` : `${onh}`;
      const why = (onh <= rop) ? `On‑hand ${onh} ≤ ROP ${rop}` : 'Healthy stock';
      return `
      <tr>
        <td><input type="checkbox" class="opt-select" data-id="${x.item_id}" data-qty="${qty}" data-cost="${Number(x.cost_price)||0}" /> ${x.sku}</td>
        <td>${x.item_name}</td>
        <td>${x.supplier||''}</td>
        <td>${onHandCell}</td>
        <td>${(Number(x.demand_daily)||0).toFixed(2)}</td>
        <td>${x.reorder_point ?? x.rop}</td>
        <td><b>${qty}</b></td>
        <td class='muted'>${why}</td>
        <td>${actions}</td>
      </tr>`;
    }).join('');
    tb.innerHTML = rows; document.getElementById('opt-empty').style.display = (j.rows||[]).length? 'none' : 'block';
  }catch(err){ showToast(err.message,'error'); }
}

function openReorderConfirm(){
  const checks = Array.from(document.querySelectorAll('#opt-table .opt-select:checked'));
  if(checks.length===0){ showToast('Select items first','error'); return; }
  const items = checks.map(ch=>({ id: Number(ch.dataset.id), qty: Number(ch.dataset.qty)||0, unit_cost: Number(ch.dataset.cost)||0, sku: ch.closest('tr').children[0].textContent.trim(), name: ch.closest('tr').children[1].textContent.trim(), supplier: ch.closest('tr').children[2].textContent.trim() }))
    .filter(it=> it.qty>0);
  if(items.length===0){ showToast('No positive Suggested qty','error'); return; }
  window.__reorderItems = items;
  const sum = document.getElementById('reorder-summary');
  sum.innerHTML = items.map(it=> `<div class='item'><span>${it.sku} — ${it.name}</span><span>Qty ${it.qty}</span></div>`).join('');
  // per-supplier totals
  const bySup = {};
  items.forEach(it=>{
    const k = it.supplier||'Unassigned';
    if(!bySup[k]) bySup[k] = { qty:0, value:0 };
    bySup[k].qty += Number(it.qty)||0;
    bySup[k].value += (Number(it.qty)||0) * (Number(it.unit_cost)||0);
  });
  const supList = Object.entries(bySup).map(([sup, v])=> `<div class='item'><span><b>${sup}</b></span><span>${v.qty} units • ${money(v.value)}</span></div>`).join('');
  const supEl = document.getElementById('reorder-supplier-summary');
  supEl.innerHTML = `<div class='muted'>Grouped by supplier</div>${supList}`;
  // ensure correct sections visible
  document.getElementById('reorder-result').style.display='none';
  document.getElementById('reorder-result-actions').style.display='none';
  document.getElementById('reorder-confirm-actions').style.display='flex';
  document.getElementById('reorder-summary').style.display='block';
  document.getElementById('reorder-supplier-summary').style.display='block';
  document.getElementById('modal-reorder-confirm').classList.add('show');
}

async function submitReorderConfirm(){
  const items = (window.__reorderItems||[]).map(it=> ({ id: it.id, qty: it.qty, unit_cost: it.unit_cost }));
  if(!items.length){ document.getElementById('modal-reorder-confirm').classList.remove('show'); return; }
  try{
    const r = await fetch('/api/inventory/optimization/reorder', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ items }) });
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Failed');
    // Show result with View Drafts button
    const res = document.getElementById('reorder-result');
    const poNos = (j.data?.po_nos||[]);
    res.innerHTML = poNos.length ? poNos.map(po=> `<div class='item'><span>PO</span><span>${po}</span></div>`).join('') : `<div class='item'><span>No drafts created</span></div>`;
    document.getElementById('reorder-summary').style.display='none';
    document.getElementById('reorder-supplier-summary').style.display='none';
    document.getElementById('reorder-confirm-actions').style.display='none';
    document.getElementById('reorder-result').style.display='block';
    document.getElementById('reorder-result-actions').style.display='flex';
  }catch(err){ showToast(err.message,'error'); }
}

function openReorder(id, qty, unit_cost){
  optState.reorderId = id; optState.reorderQty = qty; optState.reorderCost = unit_cost||0;
  const f = document.getElementById('form-reorder'); if(!f) return; f.qty.value = qty; f.unit_cost.value = (unit_cost||0).toFixed(2);
  document.getElementById('modal-reorder').classList.add('show');
}

async function submitReorder(e){
  e.preventDefault(); const f = e.target; const qty = Math.max(1, Number(f.qty.value)||1); const unit_cost = Number(f.unit_cost.value)||0;
  try{
    const payload = { items: [{ id: optState.reorderId, qty, unit_cost }] };
    const r = await fetch('/api/inventory/optimization/reorder', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload) });
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Reorder failed');
    showToast(`Draft PO(s): ${(j.data?.po_nos||[]).join(', ')}`,'success');
    document.getElementById('modal-reorder').classList.remove('show');
  }catch(err){ showToast(err.message,'error'); }
}

function openHistory(id, window_days){
  optState.histId = id; optState.histWindow = window_days||90; document.getElementById('modal-history').classList.add('show'); loadHistory();
}

async function loadHistory(){
  try{
    const r = await fetch(`/api/inventory/${optState.histId}/sales?window_days=${optState.histWindow}`);
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Failed');
    const days = j.data?.days || []; const tb = document.querySelector('#hist-table tbody');
    tb.innerHTML = days.map(d=> `<tr><td>${d.date}</td><td>${d.qty}</td></tr>`).join('');
    document.getElementById('hist-meta').textContent = `Window: ${optState.histWindow} days, Total units: ${j.data?.total||0}`;
  }catch(err){ showToast(err.message,'error'); }
}

function openPolicy(id){
  if(window.SS_ROLE !== 'Owner') return;
  optState.policyId = id; const f=document.getElementById('form-policy'); if(!f) return; f.reset();
  const r = (window.optRows||[]).find(x=> x.item_id===id) || {};
  if(f.lead_time_days) f.lead_time_days.value = Number(r.lead_time_days||7);
  if(f.order_cost) f.order_cost.value = (Number(r.order_cost||200)).toFixed(2);
  if(f.holding_cost_rate) f.holding_cost_rate.value = (Number(r.holding_cost_rate||0.2)).toFixed(2);
  if(f.service_level) f.service_level.value = (Number(r.service_level||0.95)).toFixed(2);
  const wnd = Number(r.demand_window_days || r.window_days || 90);
  if(f.demand_window_days) f.demand_window_days.value = wnd;
  document.getElementById('modal-policy').classList.add('show');
}

async function submitPolicy(e){
  e.preventDefault(); const f=e.target;
  const payload = Object.fromEntries(new FormData(f).entries());
  ['lead_time_days','demand_window_days'].forEach(k=> payload[k] = Number(payload[k]||0));
  ['order_cost','holding_cost_rate','service_level'].forEach(k=> payload[k] = Number(payload[k]||0));
  try{
    const r = await fetch(`/api/inventory/policy/${optState.policyId}`, { method:'PATCH', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload) });
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Failed');
    showToast('Policy updated','success'); document.getElementById('modal-policy').classList.remove('show'); loadOptimization();
  }catch(err){ showToast(err.message,'error'); }
}
