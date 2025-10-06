document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('filter').addEventListener('click', loadRefunds);
  document.getElementById('btn-refund').addEventListener('click', ()=> document.getElementById('modal-refund').classList.add('show'));
  document.getElementById('rf-cancel').addEventListener('click', ()=> document.getElementById('modal-refund').classList.remove('show'));
  document.getElementById('form-refund').addEventListener('submit', submitRefund);
  document.getElementById('rf-load').addEventListener('click', loadOrderLines);
  loadRefunds();
});

async function loadRefunds(){
  const from = document.getElementById('from').value||''; const to = document.getElementById('to').value||'';
  const r = await fetch(`/api/refunds?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`);
  const j = await r.json(); if(!j.ok){ showToast(j.error,'error'); return; }
  const tb = document.querySelector('#tbl tbody');
  tb.innerHTML = j.refunds.map(x=> `<tr>
    <td>${x.id}</td><td>${x.order_id} (${x.order_no})</td><td>${x.customer}</td><td>${x.created_at}</td><td>${money(x.amount)}</td><td>${x.reason||''}</td><td></td>
  </tr>`).join('');
  document.getElementById('empty').style.display = j.refunds.length? 'none':'block';
}

async function loadOrderLines(){
  const raw = (document.getElementById('rf-order-id').value||'').trim();
  if(!raw){ showToast('Enter an order no or ID','error'); return; }
  const digitsOnly = /^\d+$/.test(raw);
  let orderId = null;
  try{
    if(digitsOnly){
      orderId = Number(raw);
    } else {
      const r0 = await fetch(`/api/orders/sales?q=${encodeURIComponent(raw)}`);
      const j0 = await r0.json();
      if(!j0.ok || !Array.isArray(j0.orders) || j0.orders.length===0){ throw new Error('Order not found'); }
      const exact = j0.orders.find(o=> (o.order_no||'').trim().toLowerCase()===raw.toLowerCase());
      orderId = Number((exact||j0.orders[0]).id);
    }
    const r = await fetch(`/api/orders/sales/${orderId}`);
    const j = await r.json(); if(!j.ok) throw new Error(j.error||'Order not found');
    window.__refundOrderId = orderId;
    const tb = document.querySelector('#rf-lines tbody');
    tb.innerHTML = j.order.lines.map(l=> `
      <tr data-item-id='${l.item_id}' data-price='${Number(l.unit_price)}' data-sold='${Number(l.qty)}'>
        <td>${l.item_name} <span class='muted'>(${l.sku})</span></td>
        <td>${l.qty}</td>
        <td>${money(l.unit_price)}</td>
        <td><input type='number' class='input rf-qty' min='0' max='${l.qty}' value='0' style='width:90px' /></td>
      </tr>
    `).join('');
    document.getElementById('rf-lines-card').style.display = j.order.lines.length? 'block':'none';
    document.querySelectorAll('.rf-qty').forEach(inp=> inp.addEventListener('input', debounce(updateRefundAmount, 100)));
    updateRefundAmount();
  }catch(err){ showToast(err.message,'error'); }
}

function updateRefundAmount(){
  let amt = 0; document.querySelectorAll('#rf-lines tbody tr').forEach(tr=>{
    const qty = Math.max(0, Math.min(Number(tr.querySelector('.rf-qty').value||0), Number(tr.dataset.sold)));
    const price = Number(tr.dataset.price);
    amt += qty * price;
  });
  document.getElementById('rf-amount').textContent = money(amt);
}

async function submitRefund(e){
  e.preventDefault(); const f=e.target;
  const order_id = (window.__refundOrderId!=null) ? Number(window.__refundOrderId) : Number(f.order_id.value);
  const lines = Array.from(document.querySelectorAll('#rf-lines tbody tr')).map(tr=>{
    const qty = Math.max(0, Math.min(Number(tr.querySelector('.rf-qty').value||0), Number(tr.dataset.sold)));
    return { item_id: Number(tr.dataset.itemId || tr.getAttribute('data-item-id')), qty, unit_price: Number(tr.dataset.price) };
  }).filter(l=> l.qty>0);
  if(!order_id){ showToast('Load a valid order first','error'); return; }
  if(!lines.length){ showToast('Select at least one refund qty','error'); return; }
  try{
    const r=await fetch('/api/refunds',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ order_id, lines, restock: f.restock.checked, reason: f.reason.value })});
    const j=await r.json(); if(!j.ok) throw new Error(j.error||'Failed');
    showToast(`Refund #${j.refund_id} processed (${money(j.amount)})`,'success'); document.getElementById('modal-refund').classList.remove('show'); window.__refundOrderId=null; loadRefunds();
  }catch(err){ showToast(err.message,'error'); }
}
