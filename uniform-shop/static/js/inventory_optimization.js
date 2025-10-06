// Optimization tab enhancements: debounced policy save, badges, bulk reorder
(function(){
  const kWnd = 'ss_opt_window';
  let debounceTimers = {};

  function qs(id){ return document.getElementById(id); }
  function valNum(v){ const n=Number(v); return isNaN(n)? null : n; }

  function bindPolicyDebounced(){
    const f = qs('form-policy'); if(!f) return;
    const fields = ['lead_time_days','order_cost','holding_cost_rate','service_level','demand_window_days'];
    fields.forEach(name=>{
      const el = f[name]; if(!el) return;
      el.addEventListener('input', ()=>{
        const v = el.value;
        const err = validate(name, v);
        setErr(name, err);
        if(err) return;
        if(debounceTimers[name]) clearTimeout(debounceTimers[name]);
        debounceTimers[name] = setTimeout(()=> patchField(name, v), 500);
      });
    });
  }

  function validate(name, v){
    const n = Number(v);
    switch(name){
      case 'lead_time_days': return (n>=1)? null : 'Lead time must be \u2265 1';
      case 'order_cost': return (n>=0)? null : 'Order cost must be \u2265 0';
      case 'holding_cost_rate': return (n>0 && n<=1)? null : 'Holding rate in (0,1]';
      case 'service_level': return (n>=0.8 && n<=0.999)? null : 'Service level in [0.8,0.999]';
      case 'demand_window_days': return (n>=14 && n<=365)? null : 'Window in [14,365]';
    }
    return null;
  }

  function setErr(name, msg){
    const el = qs('err-'+name); if(!el) return;
    if(msg){ el.textContent = msg; el.style.display = 'block'; }
    else { el.style.display = 'none'; }
  }

  async function patchField(name, v){
    try{
      const id = window.optState?.policyId; if(!id) return;
      const payload = {}; payload[name] = Number(v);
      const r = await fetch(`/api/inventory/policy/${id}`, { method:'PATCH', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload) });
      const j = await r.json(); if(!j.ok) throw new Error(j.error||'Failed');
      showToast('Policy updated','success');
    }catch(err){ showToast(err.message,'error'); }
  }

  async function refreshInsights(){
    try{ await fetch('/api/analytics/refresh',{method:'POST'}); showToast('Insights refreshed','success'); await loadForecast(); }
    catch(e){ showToast('Failed to refresh','error'); }
  }

  async function loadForecast(){
    try{
      const r = await fetch('/api/analytics/forecast?limit=50'); const j = await r.json();
      if(!j.ok){ showToast(j.error,'error'); return; }
      const tb = document.querySelector('#fc-table tbody'); const e = document.getElementById('fc-empty');
      if(!tb||!e) return;
      tb.innerHTML = (j.items||[]).map(x=> `
        <tr>
          <td>${x.sku}</td>
          <td>${x.item_name}</td>
          <td>${(Number(x.daily_demand)||0).toFixed(2)}</td>
          <td>${(Number(x.forecast_qty)||0).toFixed(0)}</td>
          <td>${x.on_hand}</td>
          <td><b>${(Number(x.suggested)||0).toFixed(0)}</b></td>
        </tr>
      `).join('');
      e.style.display = ((j.items||[]).length? 'none':'block');
    }catch(e){ /* ignore */ }
  }

  document.addEventListener('DOMContentLoaded', ()=>{
    if(qs('tab-opt')){
      bindPolicyDebounced();
      const w = qs('opt-window'); if(w && !w.value){ const saved = localStorage.getItem(kWnd); if(saved) w.value = saved; }
      const fcBtn = document.getElementById('fc-refresh'); if(fcBtn){ fcBtn.addEventListener('click', refreshInsights); }
      loadForecast();
    }
  });
})();
