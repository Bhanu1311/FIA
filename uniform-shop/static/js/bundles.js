let BDL = { editing: null, sort:'popularity', q:'' };

document.addEventListener('DOMContentLoaded', ()=>{
  const sort = document.getElementById('sort');
  const search = document.getElementById('search');
  const btnRefresh = document.getElementById('btn-refresh');
  if(btnRefresh) btnRefresh.addEventListener('click', loadBundles);
  if(sort){ sort.addEventListener('change', ()=>{ BDL.sort=sort.value; loadBundles(); }); }
  if(search){ search.addEventListener('input', debounce(()=>{ BDL.q=search.value.trim(); loadBundles(); }, 250)); }
  loadBundles();
  // Editor moved to full-page; no modal wiring here
});

async function loadBundles(){
  const q = BDL.q||''; const sort = BDL.sort||'popularity';
  const builtins = await fetch(`/api/bundles?detailed=1&limit=50&sort=${encodeURIComponent(sort)}&q=${encodeURIComponent(q)}`, { credentials:'same-origin' }).then(r=>r.json()).catch(()=>({bundles:[]}));
  const customs = await fetch(`/api/bundles/custom?detailed=1`, { credentials:'same-origin' }).then(r=>r.json()).catch(()=>({bundles:[]}));
  const tb = document.querySelector('#tbl-bundles tbody');
  const rows = [];
  (builtins.bundles||[]).forEach(b=> rows.push(renderRow(b, false)));
  (customs.bundles||[]).forEach(b=> rows.push(renderRow(b, true)));
  tb.innerHTML = rows.join('');
  document.getElementById('empty').style.display = rows.length? 'none':'block';
}

function renderRow(b, isCustom){
  const items = (b.items||[]).map(it=> `${it.item_name} x${it.qty}`).join(', ');
  const count = (b.items||[]).reduce((a,it)=>a+Number(it.qty||0),0);
  const price = (typeof money==='function' && b.price_total!=null) ? money(b.price_total) : (b.price_total!=null? Number(b.price_total).toFixed(2):'');
  const dup = `openEditDuplicate(${JSON.stringify(b).replace(/"/g,'&quot;')})`;
  const actions = isCustom ? `
    <button class='btn' onclick='openEdit(${JSON.stringify(b).replace(/"/g,'&quot;')})'>Edit</button>
    <button class='btn' onclick='deleteBundle("${b.key}")'>Delete</button>
    <button class='btn' onclick='${dup}'>Duplicate</button>
  ` : `<button class='btn' onclick='${dup}'>Duplicate</button>`;
  return `<tr><td>${b.key}</td><td>${b.title}</td><td>${b.category}</td><td>${price||''}</td><td>${count||0}</td><td>${items}</td><td>${actions}</td></tr>`;
}

function openEdit(bundle){
  BDL.editing = bundle || null;
  const m = document.getElementById('modal-edit'); const f = document.getElementById('form-edit'); f.reset();
  const tbody = document.getElementById('parts-body'); tbody.innerHTML = '';
  document.getElementById('edit-title').textContent = (bundle && bundle.key)? 'Edit Bundle' : 'New Bundle';
  if(bundle && bundle.key){
    f.key.value = bundle.key; f.key.readOnly = true;
    f.title.value = bundle.title||''; f.category.value = bundle.category || 'Custom';
    (bundle.items||[]).forEach(it=> addPartRow('item', { name: it.item_name, qty: it.qty }));
  } else {
    f.key.readOnly = false; f.category.value = 'Custom';
  }
  initPickers();
  setTimeout(updatePreviewTotal, 0);
  m.classList.add('show');
}

function openEditDuplicate(bundle){
  const copy = JSON.parse(JSON.stringify(bundle||{}));
  copy.key = '';
  copy.title = (bundle && bundle.title)? `Copy of ${bundle.title}` : 'Copy';
  openEdit(copy);
}

function addPartRow(kind, pref){
  const tbody = document.getElementById('parts-body');
  const tr = document.createElement('tr');
  if(kind==='bundle'){
    tr.innerHTML = `
      <td>Bundle</td>
      <td><input class='input' data-kind='bundle' placeholder='e.g., school-kit' value='${pref?.key||''}' /></td>
      <td><input class='input qty-input' type='number' min='1' value='${pref?.qty||1}' /></td>
      <td class='number unit'></td>
      <td class='number total'></td>
      <td><button class='btn' type='button'>Remove</button></td>`;
  } else {
    const nameVal = pref?.name||'';
    const skuAttr = pref?.sku? ` data-sku="${(pref.sku+'').replace(/"/g,'&quot;')}"` : '';
    const shown = nameVal || (pref?.sku||'');
    tr.innerHTML = `
      <td>Item</td>
      <td><input class='input' data-kind='item'${skuAttr} placeholder='e.g., School Shirt White or SKU-123' value='${shown}' /></td>
      <td><input class='input qty-input' type='number' min='1' value='${pref?.qty||1}' /></td>
      <td class='number unit'></td>
      <td class='number total'></td>
      <td><button class='btn' type='button'>Remove</button></td>`;
  }
  tbody.appendChild(tr);
  tr.querySelector('button').addEventListener('click', ()=> tr.remove());
  const inputs = tr.querySelectorAll('input');
  inputs[0].addEventListener('blur', ()=> updatePartPrice(tr));
  inputs[1].addEventListener('input', ()=> updatePartPrice(tr));
  updatePartPrice(tr);
}

async function saveBundle(e){
  e.preventDefault();
  const f = e.target; const key = f.key.value.trim(); const title = f.title.value.trim(); const category = f.category.value.trim()||'Custom';
  const parts = [];
  Array.from(document.querySelectorAll('#parts-body tr')).forEach(row=>{
    const inputs = row.querySelectorAll('input'); if(inputs.length<2) return; const val = inputs[0].value.trim(); const qty = Math.max(1, Number(inputs[1].value)||1);
    const kind = inputs[0].getAttribute('data-kind')==='bundle'? 'bundle':'item';
    const part = { kind, qty };
    if(kind==='bundle'){
      if(!val) return; part.key = val;
    } else {
      const sku = inputs[0].getAttribute('data-sku');
      if(sku){ part.sku = sku.trim(); }
      else if(val.toUpperCase().startsWith('SKU-')){ part.sku = val; }
      else { part.name = val; }
      if(!part.name && !part.sku) return;
    }
    parts.push(part);
  });
  if(!key){ showToast('Key is required','error'); return; }
  if(!title){ showToast('Title is required','error'); return; }
  if(parts.length===0){ showToast('Add at least one part','error'); return; }
  try{
    const r = await fetch('/api/bundles/custom', { method:'POST', headers:{'Content-Type':'application/json'}, credentials:'same-origin', body: JSON.stringify({ key, title, category, parts }) });
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Save failed');
    showToast('Bundle saved','success'); document.getElementById('modal-edit').classList.remove('show'); loadBundles();
  }catch(err){ showToast(err.message,'error'); }
}

async function deleteBundle(key){
  const ok = confirm('Delete this bundle?'); if(!ok) return;
  try{
    const r = await fetch(`/api/bundles/custom/${encodeURIComponent(key)}`, { method:'DELETE', credentials:'same-origin' });
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Delete failed');
    showToast('Deleted','success'); loadBundles();
  }catch(err){ showToast(err.message,'error'); }
}

async function initPickers(){
  // Items picker
  const qi = document.getElementById('pick-q');
  const list = document.getElementById('pick-items');
  const loadItems = async()=>{
    const q = (qi.value||'').trim();
    const r = await fetch(`/api/inventory?status=Active&q=${encodeURIComponent(q)}`, { credentials:'same-origin' });
    const j = await r.json().catch(()=>({items:[]}));
    const items = (j.items||[]).slice(0,50);
    list.innerHTML = items.map(it=>`<div class='picker-item' data-name="${it.item_name.replace(/"/g,'&quot;')}" data-sku="${(it.sku||'').replace(/"/g,'&quot;')}"><span>${it.item_name}</span><span class='muted'>${it.sku||''}</span></div>`).join('');
    list.querySelectorAll('.picker-item').forEach(el=> el.addEventListener('click', ()=>{
      const name = el.getAttribute('data-name');
      const sku = el.getAttribute('data-sku');
      addPartRow('item', { name, sku, qty:1 });
    }));
  };
  qi.addEventListener('input', debounce(loadItems, 250));
  await loadItems();
  // Bundles picker
  const qb = document.getElementById('pick-bq');
  const blist = document.getElementById('pick-bundles');
  const loadBundlesList = async()=>{
    const q = (qb.value||'').trim();
    const r = await fetch(`/api/bundles?limit=100&sort=alpha&q=${encodeURIComponent(q)}`, { credentials:'same-origin' });
    const j = await r.json().catch(()=>({bundles:[]}));
    const bundles = j.bundles||[];
    blist.innerHTML = bundles.map(b=>`<div class='picker-item' data-key="${b.key}"><span>${b.title}</span><span class='muted'>${b.key}</span></div>`).join('');
    blist.querySelectorAll('.picker-item').forEach(el=> el.addEventListener('click', ()=>{
      const key = el.getAttribute('data-key');
      addPartRow('bundle', { key, qty:1 });
    }));
  };
  qb.addEventListener('input', debounce(loadBundlesList, 250));
  await loadBundlesList();
}

// Pricing helpers and preview
const ITEM_CACHE = new Map();
async function lookupItem(val, sku){
  if(sku){
    const key = 'sku:'+sku.toLowerCase();
    if(ITEM_CACHE.has(key)) return ITEM_CACHE.get(key);
    const r = await fetch(`/api/inventory?status=Active&q=${encodeURIComponent(sku)}`, { credentials:'same-origin' });
    const j = await r.json().catch(()=>({items:[]}));
    const items = j.items||[];
    let found = items.find(it=> (it.sku||'').toLowerCase()===sku.toLowerCase());
    if(!found) found = items[0];
    if(found){ ITEM_CACHE.set(key, found); return found; }
    return null;
  } else if(val){
    const key = 'name:'+val.toLowerCase();
    if(ITEM_CACHE.has(key)) return ITEM_CACHE.get(key);
    const r = await fetch(`/api/inventory?status=Active&q=${encodeURIComponent(val)}`, { credentials:'same-origin' });
    const j = await r.json().catch(()=>({items:[]}));
    const items = j.items||[];
    let found = items.find(it=> (it.item_name||'').toLowerCase()===val.toLowerCase());
    if(!found) found = items[0];
    if(found){ ITEM_CACHE.set(key, found); return found; }
    return null;
  }
  return null;
}

async function updatePartPrice(row){
  const inputs = row.querySelectorAll('input');
  if(inputs.length<2) return;
  const kind = inputs[0].getAttribute('data-kind');
  const qty = Math.max(1, Number(inputs[1].value)||1);
  const unitEl = row.querySelector('.unit');
  const totalEl = row.querySelector('.total');
  if(kind==='bundle'){
    const key = inputs[0].value.trim();
    if(!key){ unitEl.textContent=''; totalEl.textContent=''; updatePreviewTotal(); return; }
    try{
      const r = await fetch('/api/bundles/expand', { method:'POST', headers:{'Content-Type':'application/json'}, credentials:'same-origin', body: JSON.stringify({ key }) });
      const j = await r.json();
      if(j && j.ok){
        const p = Number(j.price_total||0);
        unitEl.textContent = (typeof money==='function')? money(p): p.toFixed(2);
        const lt = p * qty;
        totalEl.textContent = (typeof money==='function')? money(lt): lt.toFixed(2);
      } else {
        unitEl.textContent='-'; totalEl.textContent='-';
      }
    }catch(e){ unitEl.textContent=''; totalEl.textContent=''; }
    updatePreviewTotal();
    return;
  }
  const sku = inputs[0].getAttribute('data-sku');
  const val = inputs[0].value.trim();
  const item = await lookupItem(val, sku);
  if(item && (item.selling_price!=null)){
    const up = Number(item.selling_price)||0;
    unitEl.textContent = (typeof money==='function')? money(up): up.toFixed(2);
    const lt = up * qty;
    totalEl.textContent = (typeof money==='function')? money(lt): lt.toFixed(2);
  } else {
    unitEl.textContent=''; totalEl.textContent='';
  }
  updatePreviewTotal();
}

function updatePreviewTotal(){
  let sum = 0;
  document.querySelectorAll('#parts-body tr .total').forEach(el=>{
    const n = Number((el.textContent||'').replace(/[^0-9.]/g,''))||0;
    sum += n;
  });
  const tgt = document.getElementById('preview-total');
  if(tgt){ tgt.textContent = `Total: ${ (typeof money==='function')? money(sum): sum.toFixed(2) }`; }
}
