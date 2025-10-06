let BE = { parts: [] };

document.addEventListener('DOMContentLoaded', ()=>{
  // Wire controls
  document.getElementById('be-add-item').addEventListener('click', ()=> addRow('item'));
  document.getElementById('be-add-sku').addEventListener('click', ()=>{
    const sku = prompt('Enter Item SKU'); if(!sku) return; addRow('item', { sku: sku.trim(), qty:1 });
  });
  document.getElementById('be-add-bundle').addEventListener('click', ()=> addRow('bundle'));
  document.getElementById('be-save').addEventListener('click', saveBundle);
  // Pickers
  document.getElementById('be-pick-q').addEventListener('input', debounce(loadItems, 250));
  document.getElementById('be-pick-bq').addEventListener('input', debounce(loadBundles, 250));
  loadItems(); loadBundles();
  // Prefill for edit/duplicate
  prefillIfNeeded();
});

function addRow(kind, pref){
  const tb = document.querySelector('#be-parts tbody');
  const tr = document.createElement('tr');
  if(kind==='bundle'){
    tr.innerHTML = `
      <td>Bundle</td>
      <td><input class='input' data-kind='bundle' placeholder='e.g., school-kit' value='${pref?.key||''}' /></td>
      <td><input class='input' type='number' min='1' value='${pref?.qty||1}' /></td>
      <td class='number unit'></td>
      <td class='number line'></td>
      <td><button class='btn' type='button'>Remove</button></td>`;
  } else {
    const skuAttr = pref?.sku? ` data-sku="${(pref.sku+'').replace(/"/g,'&quot;')}"` : '';
    const shown = (pref?.name||'') || (pref?.sku||'');
    tr.innerHTML = `
      <td>Item</td>
      <td><input class='input' data-kind='item'${skuAttr} placeholder='e.g., School Shirt White or SKU-123' value='${shown}' /></td>
      <td><input class='input' type='number' min='1' value='${pref?.qty||1}' /></td>
      <td class='number unit'></td>
      <td class='number line'></td>
      <td><button class='btn' type='button'>Remove</button></td>`;
  }
  tb.appendChild(tr);
  tr.querySelector('button').addEventListener('click', ()=>{ tr.remove(); updateTotalPreview(); });
  const inp = tr.querySelectorAll('input');
  inp[0].addEventListener('blur', ()=> updateRowPrice(tr));
  inp[1].addEventListener('input', ()=> updateRowPrice(tr));
  updateRowPrice(tr);
}

async function loadItems(){
  const q = (document.getElementById('be-pick-q').value||'').trim();
  try{
    const r = await fetch(`/api/inventory?status=Active&q=${encodeURIComponent(q)}`);
    const j = await r.json();
    const list = document.getElementById('be-pick-items');
    list.innerHTML = (j.items||[]).slice(0,50).map(it=>
      `<div class='picker-item' data-name="${it.item_name.replace(/"/g,'&quot;')}" data-sku="${(it.sku||'').replace(/"/g,'&quot;')}"><span>${it.item_name}</span><span class='muted'>${it.sku||''}</span></div>`
    ).join('');
    list.querySelectorAll('.picker-item').forEach(el=> el.addEventListener('click', ()=>{
      addRow('item', { name: el.getAttribute('data-name'), sku: el.getAttribute('data-sku'), qty:1 });
    }));
  }catch(_){ /* ignore */ }
}

async function loadBundles(){
  const q = (document.getElementById('be-pick-bq').value||'').trim();
  try{
    const r = await fetch(`/api/bundles?limit=100&sort=alpha&q=${encodeURIComponent(q)}`);
    const j = await r.json();
    const list = document.getElementById('be-pick-bundles');
    list.innerHTML = (j.bundles||[]).map(b=>
      `<div class='picker-item' data-key="${b.key}"><span>${b.title}</span><span class='muted'>${b.key}</span></div>`
    ).join('');
    list.querySelectorAll('.picker-item').forEach(el=> el.addEventListener('click', ()=>{
      addRow('bundle', { key: el.getAttribute('data-key'), qty:1 });
    }));
  }catch(_){ /* ignore */ }
}

const ITEM_CACHE = new Map();
async function lookupItem(val, sku){
  if(sku){
    const key = 'sku:'+sku.toLowerCase(); if(ITEM_CACHE.has(key)) return ITEM_CACHE.get(key);
    const r = await fetch(`/api/inventory?status=Active&q=${encodeURIComponent(sku)}`); const j=await r.json();
    let found = (j.items||[]).find(it=> (it.sku||'').toLowerCase()===sku.toLowerCase()); if(!found) found = (j.items||[])[0];
    if(found) ITEM_CACHE.set(key, found); return found || null;
  }
  if(val){
    const key = 'name:'+val.toLowerCase(); if(ITEM_CACHE.has(key)) return ITEM_CACHE.get(key);
    const r = await fetch(`/api/inventory?status=Active&q=${encodeURIComponent(val)}`); const j=await r.json();
    let found = (j.items||[]).find(it=> (it.item_name||'').toLowerCase()===val.toLowerCase()); if(!found) found = (j.items||[])[0];
    if(found) ITEM_CACHE.set(key, found); return found || null;
  }
  return null;
}

async function updateRowPrice(tr){
  const inputs = tr.querySelectorAll('input'); if(inputs.length<2) return;
  const kind = inputs[0].getAttribute('data-kind'); const qty = Math.max(1, Number(inputs[1].value)||1);
  const u = tr.querySelector('.unit'); const l = tr.querySelector('.line');
  if(kind==='bundle'){
    const key = inputs[0].value.trim(); if(!key){ u.textContent=''; l.textContent=''; updateTotalPreview(); return; }
    try{ const r=await fetch('/api/bundles/expand',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key})}); const j=await r.json(); if(j&&j.ok){ const p=Number(j.price_total||0); u.textContent=money(p); l.textContent=money(p*qty);} else { u.textContent='-'; l.textContent='-'; } }
    catch(_){ u.textContent=''; l.textContent=''; }
    updateTotalPreview(); return;
  }
  const sku = inputs[0].getAttribute('data-sku'); const val = inputs[0].value.trim(); const item = await lookupItem(val, sku);
  if(item && item.selling_price!=null){ const up = Number(item.selling_price)||0; u.textContent=money(up); l.textContent=money(up*qty); }
  else { u.textContent=''; l.textContent=''; }
  updateTotalPreview();
}

function updateTotalPreview(){
  let sum=0; document.querySelectorAll('#be-parts .line').forEach(el=>{ const n=Number((el.textContent||'').replace(/[^0-9.]/g,''))||0; sum+=n; });
  document.getElementById('be-total').textContent = `Total: ${money(sum)}`;
}

async function prefillIfNeeded(){
  // /bundles/new?from=key OR /bundles/edit/<key>
  const params = new URLSearchParams(location.search);
  const fromKey = params.get('from');
  let editKey = null;
  const m = location.pathname.match(/\/bundles\/edit\/(.+)$/);
  if(m){ editKey = decodeURIComponent(m[1]); }
  if(!(fromKey||editKey)) return;
  try{
    const key = (fromKey||editKey);
    const r = await fetch(`/api/bundles?detailed=1&limit=1&sort=alpha&q=${encodeURIComponent(key)}`);
    const j = await r.json(); const b = (j.bundles||[]).find(x=> x.key===key);
    if(!b) return;
    document.getElementById('be-title').value = b.title||'';
    document.getElementById('be-category').value = b.category||'Custom';
    if(editKey){ document.getElementById('be-key').value = b.key; document.getElementById('be-key').readOnly = true; }
    b.items.forEach(it=> addRow('item', { name: it.item_name, qty: it.qty }));
  }catch(_){ /* ignore */ }
}

async function saveBundle(){
  const key = (document.getElementById('be-key').value||'').trim();
  const title = (document.getElementById('be-title').value||'').trim();
  const category = (document.getElementById('be-category').value||'').trim()||'Custom';
  const parts = [];
  Array.from(document.querySelectorAll('#be-parts tbody tr')).forEach(tr=>{
    const inputs = tr.querySelectorAll('input'); if(inputs.length<2) return; const val = inputs[0].value.trim(); const qty = Math.max(1, Number(inputs[1].value)||1);
    const kind = inputs[0].getAttribute('data-kind')==='bundle'? 'bundle':'item';
    const part = { kind, qty };
    if(kind==='bundle'){ if(!val) return; part.key = val; }
    else { const sku = inputs[0].getAttribute('data-sku'); if(sku){ part.sku=sku.trim(); } else if(val.toUpperCase().startsWith('SKU-')){ part.sku=val; } else { part.name=val; } if(!part.name && !part.sku) return; }
    parts.push(part);
  });
  if(!key){ showToast('Key is required','error'); return; }
  if(!title){ showToast('Title is required','error'); return; }
  if(parts.length===0){ showToast('Add at least one part','error'); return; }
  try{ const r=await fetch('/api/bundles/custom',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ key, title, category, parts })}); const j=await r.json(); if(!j.ok) throw new Error(j.error||'Save failed'); showToast('Saved','success'); window.location.href='/bundles'; }
  catch(err){ showToast(err.message,'error'); }
}

