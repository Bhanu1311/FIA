let bill = { items: [], cart: [], customer: null };

document.addEventListener('DOMContentLoaded', () => {
  const cs = document.getElementById('cat-search'); if(cs) cs.addEventListener('input', debounce(renderCatalog, 300));
  const selBtn = document.getElementById('select-customer'); if(selBtn) selBtn.addEventListener('click', openCustomerModal);
  const custClose = document.getElementById('cust-close'); if(custClose) custClose.addEventListener('click', ()=> document.getElementById('modal-customers').classList.remove('show'));
  const custSearch = document.getElementById('cust-search'); if(custSearch) custSearch.addEventListener('input', debounce(loadCustomers, 300));
  const newCust = document.getElementById('new-customer'); if(newCust) newCust.addEventListener('click', ()=> document.getElementById('modal-new-customer').classList.add('show'));
  const ncCancel = document.getElementById('nc-cancel'); if(ncCancel) ncCancel.addEventListener('click', ()=> document.getElementById('modal-new-customer').classList.remove('show'));
  const formNew = document.getElementById('form-new-customer'); if(formNew) formNew.addEventListener('submit', saveNewCustomer);
  const checkoutBtn = document.getElementById('checkout'); if(checkoutBtn) checkoutBtn.addEventListener('click', checkout);

  // Quick bundles
  initBundles();

  // Inline customer search dropdown
  const custInline = document.getElementById('customer-search');
  if(custInline){
    custInline.addEventListener('input', debounce(loadCustomerSuggest, 250));
    custInline.addEventListener('focus', ()=> loadCustomerSuggest());
    document.addEventListener('click', (e)=>{
      const box = document.getElementById('customer-suggest');
      if(!box) return;
      if(!box.contains(e.target) && e.target!==custInline){ box.style.display='none'; }
    });
  }

  loadCatalog(); if(custSearch) loadCustomers();
});

async function loadCatalog(){
  const r = await fetch('/api/inventory?status=Active'); const j = await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  bill.items = j.items||[];
  // build categories
  const cats = Array.from(new Set(bill.items.map(i=>i.category))).sort();
  const sel = document.getElementById('cat-filter');
  sel.innerHTML = '<option value="">All Categories</option>' + cats.map(c=>`<option>${c}</option>`).join('');
  sel.onchange = renderCatalog;
  renderCatalog();
}

function renderCatalog(){
  const q = (document.getElementById('cat-search').value||'').toLowerCase();
  const cat = document.getElementById('cat-filter').value;
  const c = document.getElementById('catalog');
  const items = bill.items.filter(i=> (cat? i.category===cat : true) && (i.item_name.toLowerCase().includes(q) || i.sku.toLowerCase().includes(q)));
  c.innerHTML = items.map(i=> `
    <div class='item'>
      <div>
        <div><b>${i.item_name}</b> <span class='muted'>(${i.sku})</span></div>
        <div class='muted'>${i.category} • ${i.use_case} • ${i.size||''}</div>
        <div>${money(i.selling_price)} — On hand: ${i.on_hand}</div>
      </div>
      <div>
        <input type='number' min='1' max='${i.on_hand}' value='1' id='qty-${i.id}' class='input' style='width:80px' />
        <button class='btn' onclick='addToCart(${i.id})'>Add to Cart</button>
      </div>
    </div>
  `).join('');
}

function addToCart(id){
  const item = bill.items.find(x=>x.id===id); if(!item) return;
  const qty = Math.max(1, Math.min(Number(document.getElementById(`qty-${id}`).value||1), Number(item.on_hand)));
  // Enforce qty <= on_hand
  if(qty > Number(item.on_hand)) { showToast('Insufficient stock','error'); return; }
  const existing = bill.cart.find(c=>c.item_id===id);
  if(existing){ existing.qty = Math.min(existing.qty + qty, Number(item.on_hand)); }
  else bill.cart.push({ item_id: id, name: item.item_name, unit_price: Number(item.selling_price), qty });
  renderCart();
}

function addItemByName(name, qty=1){
  const item = bill.items.find(i=> (i.item_name||'').toLowerCase() === (name||'').toLowerCase());
  if(!item){ return false; }
  const existing = bill.cart.find(c=> c.item_id===item.id);
  const maxAdd = Math.max(0, Number(item.on_hand) - (existing? existing.qty:0));
  const addQty = Math.min(qty, maxAdd);
  if(addQty<=0){ return false; }
  if(existing){ existing.qty += addQty; }
  else bill.cart.push({ item_id: item.id, name: item.item_name, unit_price: Number(item.selling_price), qty: addQty });
  return true;
}

function addBundle(key){
  // fetch expansion from backend to remain source-of-truth
  fetch('/api/bundles/expand', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ key }) })
    .then(r=> r.json())
    .then(j=>{
      if(!j.ok){ showToast(j.error||'Failed','error'); return; }
      const items = j.items||[];
      let added=false;
      items.forEach(it=>{
        const item = bill.items.find(x=> x.id===it.item_id);
        if(!item) return;
        const existing = bill.cart.find(c=> c.item_id===it.item_id);
        const maxAdd = Math.max(0, Number(item.on_hand) - (existing? existing.qty:0));
        const d = Math.min(Number(it.qty)||1, maxAdd);
        if(d<=0) return;
        if(existing){ existing.qty += d; } else { bill.cart.push({ item_id:item.id, name:item.item_name, unit_price:Number(item.selling_price), qty:d }); }
        added = true;
      });
      if(added){ showToast('Bundle added','success'); renderCart(); } else { showToast('Items not in stock','error'); }
    })
    .catch(()=> showToast('Failed to add bundle','error'));
}

async function initBundles(){
  try{
    const r = await fetch('/api/bundles?limit=6&detailed=1');
    const j = await r.json(); if(!j.ok) return;
    const list = document.getElementById('bundles'); if(!list) return;
    list.innerHTML = (j.bundles||[]).map(b=> `
      <div class='bundle-card'>
        <div class='bundle-title'>${b.title}</div>
        <div class='bundle-meta'>${b.category} • Est. ${money(b.price_total||0)}</div>
        <div class='bundle-actions'>
          <button class='btn btn-info' data-add='${b.key}'>Add</button>
          <button class='btn' data-view='${b.key}'>View</button>
        </div>
        <div class='bundle-items' id='bundle-${b.key}'>
          ${(b.items||[]).map(it=> `<div class='item'><span>${it.item_name}</span><span class='muted'>x${it.qty}</span></div>`).join('')}
        </div>
      </div>
    `).join('');
    // wire up buttons
    list.querySelectorAll('[data-add]').forEach(btn=> btn.addEventListener('click', ()=> addBundle(btn.getAttribute('data-add'))));
    list.querySelectorAll('[data-view]').forEach(btn=> btn.addEventListener('click', ()=>{
      const k = btn.getAttribute('data-view');
      const panel = document.getElementById(`bundle-${k}`);
      if(panel){ panel.classList.toggle('open'); }
    }));
  }catch(_){ /* ignore */ }
}

function renderCart(){
  const el = document.getElementById('cart');
  el.innerHTML = bill.cart.map(c=> `
    <div class='item'>
      <div>${c.name}</div>
      <div>
        <input type='number' min='1' value='${c.qty}' style='width:70px' class='input' onchange='updateQty(${c.item_id}, this.value)' />
        x ${money(c.unit_price)}
        <button class='btn' onclick='removeItem(${c.item_id})'>Remove</button>
      </div>
    </div>
  `).join('');
  const total = bill.cart.reduce((s,c)=> s + c.qty*c.unit_price, 0);
  document.getElementById('cart-count').textContent = bill.cart.length;
  document.getElementById('cart-total').textContent = money(total);
  document.getElementById('checkout').disabled = !(bill.customer && bill.cart.length);
  loadRecs();
}

function updateQty(id, v){ const c=bill.cart.find(x=>x.item_id===id); if(!c) return; c.qty=Math.max(1, Number(v)||1); renderCart(); }
function removeItem(id){ bill.cart = bill.cart.filter(x=>x.item_id!==id); renderCart(); }

function openCustomerModal(){ document.getElementById('modal-customers').classList.add('show'); loadCustomers(); }

async function loadCustomers(){
  const q = document.getElementById('cust-search').value||'';
  const r = await fetch(`/api/customers?q=${encodeURIComponent(q)}`); const j = await r.json();
  if(!j.ok){ showToast(j.error,'error'); return; }
  const list = document.getElementById('cust-list');
  list.innerHTML = (j.customers||[]).map(c=> `<div class='item'>
    <div>${c.name} <span class='muted'>${c.email||''}</span></div>
    <div><button class='btn' onclick='selectCustomer(${c.id}, ${JSON.stringify(c.name).replace(/"/g,'&quot;')})'>Select</button></div>
  </div>`).join('');
}

function selectCustomer(id, name){ bill.customer={id, name}; document.getElementById('customer-name').textContent = name; document.getElementById('modal-customers').classList.remove('show'); renderCart(); }

async function loadCustomerSuggest(){
  const q = (document.getElementById('customer-search').value||'').trim();
  const box = document.getElementById('customer-suggest'); if(!box){ return; }
  if(q.length<1){ box.style.display='none'; return; }
  try{
    const r = await fetch(`/api/customers?q=${encodeURIComponent(q)}`); const j = await r.json();
    if(!j.ok){ box.style.display='none'; return; }
    const items = (j.customers||[]).slice(0,8);
    box.innerHTML = items.map(c=> `<div class='suggest-item' data-id='${c.id}' data-name='${c.name.replace(/</g,'&lt;')}'>${c.name} <span class='muted'>${c.email||''}</span></div>`).join('');
    box.style.display = items.length? 'block':'none';
    box.querySelectorAll('.suggest-item').forEach(el=>{
      el.addEventListener('click', ()=>{
        const id = Number(el.getAttribute('data-id')); const name = el.getAttribute('data-name');
        bill.customer = {id, name};
        document.getElementById('customer-name').textContent = name;
        document.getElementById('customer-search').value = '';
        box.style.display='none';
        renderCart();
      });
    });
  }catch(_){ box.style.display='none'; }
}

async function saveNewCustomer(e){
  e.preventDefault(); const f=e.target; const payload=Object.fromEntries(new FormData(f).entries());
  try{ const r=await fetch('/api/customers',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}); const j=await r.json(); if(!j.ok) throw new Error(j.error||'Failed'); showToast('Customer created','success'); document.getElementById('modal-new-customer').classList.remove('show'); loadCustomers(); }
  catch(err){ showToast(err.message,'error'); }
}

async function checkout(){
  try{
    const lines = bill.cart.map(c=> ({ item_id: c.item_id, qty: c.qty, unit_price: c.unit_price }));
    const r = await fetch('/api/orders/sales/checkout', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ customer_id: bill.customer.id, lines }) });
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Checkout failed');
    showToast(`Order ${j.order_no} completed`,'success');
    const orderId = j.order_id;
    // Offer print receipt
    setTimeout(()=>{
      if(confirm('Print receipt now?')){
        window.open(`/receipt/${orderId}`,'_blank');
      }
    }, 100);
    bill.cart=[]; renderCart(); loadCatalog();
  }catch(err){ showToast(err.message,'error'); }
}

async function loadRecs(){
  try{
    const recWrap = document.getElementById('recs'); const recList = document.getElementById('recs-list');
    if(!recWrap||!recList){ return; }
    if(!bill.cart.length){ recWrap.style.display='none'; recList.innerHTML=''; return; }
    const first = bill.cart[0];
    const item = bill.items.find(i=> i.id===first.item_id);
    if(!item || !item.sku){ recWrap.style.display='none'; return; }
    const r = await fetch(`/api/analytics/recommendations?sku=${encodeURIComponent(item.sku)}`);
    const j = await r.json(); if(!j.ok){ recWrap.style.display='none'; return; }
    const recs = (j.recs||[]).filter(x=> !bill.cart.some(c=> c.item_id===x.item_id));
    if(!recs.length){ recWrap.style.display='none'; recList.innerHTML=''; return; }
    recList.innerHTML = recs.map(x=> `
      <div class='item'>
        <div><b>${x.item_name}</b> <span class='muted'>(${x.sku})</span></div>
        <div>${money(x.price)} <button class='btn btn-info' data-item='${x.item_id}'>Add</button></div>
      </div>
    `).join('');
    recWrap.style.display='block';
    recList.querySelectorAll('button[data-item]').forEach(btn=>{
      btn.addEventListener('click', ()=>{
        const id = Number(btn.getAttribute('data-item'));
        const it = bill.items.find(i=> i.id===id); if(!it) return;
        const existing = bill.cart.find(c=>c.item_id===id);
        if(existing){ existing.qty = Math.min(existing.qty + 1, Number(it.on_hand)); }
        else bill.cart.push({ item_id: id, name: it.item_name, unit_price: Number(it.selling_price), qty: 1 });
        renderCart();
      });
    });
  }catch(e){ /* ignore */ }
}
