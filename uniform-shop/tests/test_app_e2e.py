import os
import sys
import json
from datetime import date

import pytest


@pytest.fixture(scope="session")
def app_client():
    # Ensure we import the app from project root/uniform-shop
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    if base not in sys.path:
        sys.path.insert(0, base)
    # Dev-friendly email behavior for OTP during tests
    os.environ.setdefault('MAIL_SUPPRESS_SEND', '1')
    os.environ.setdefault('OTP_DEV_MODE', '1')
    import app as appmod
    app = appmod.app
    client = app.test_client()
    # Log in as owner for authenticated tests
    r = client.post('/api/auth/login', json={'username': 'owner', 'password': 'owner123'})
    assert r.status_code == 200 and (r.get_json() or {}).get('ok'), 'login failed for test client'
    return client


def test_unauthorized_metrics():
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    if base not in sys.path:
        sys.path.insert(0, base)
    import app as appmod
    app = appmod.app
    client = app.test_client()  # unauthenticated
    r = client.get('/api/metrics')
    assert r.status_code == 401
    j = r.get_json()
    assert j and j.get('ok') is False


def test_end_to_end(app_client):
    c = app_client
    # Metrics
    j = c.get('/api/metrics').get_json()
    assert j and j.get('ok')

    # Suppliers
    j = c.get('/api/suppliers').get_json(); assert j.get('ok')
    j = c.post('/api/suppliers', json={'name': 'QA Supplies', 'email': 'qa@s.com'}).get_json(); assert j.get('ok') and j.get('id')

    # Customers
    cust_name = f"QA Customer"
    j = c.post('/api/customers', json={'name': cust_name}).get_json(); assert j.get('ok'); customer_id = j.get('id')
    j = c.get('/api/customers?q=QA').get_json(); assert j.get('ok') and any(cu['id']==customer_id for cu in j.get('customers') or [])

    # Inventory
    payload = {'sku':'SKU-PYTEST-001','item_name':'PyTest Item','category':'QA','use_case':'Test','on_hand':5,'min_level':1,'cost_price':10,'selling_price':15,'status':'Active'}
    j = c.post('/api/inventory', json=payload).get_json(); assert j.get('ok'); item_id = j.get('id')
    j = c.post(f'/api/inventory/{item_id}/adjust', json={'delta': -1, 'reason': 'ADJUST'}).get_json(); assert j.get('ok')
    j = c.patch(f'/api/inventory/{item_id}/status', json={'status':'Inactive'}).get_json(); assert j.get('ok')
    j = c.patch(f'/api/inventory/{item_id}/status', json={'status':'Active'}).get_json(); assert j.get('ok')

    # Sales checkout
    j = c.post('/api/orders/sales/checkout', json={'customer_id': customer_id, 'lines':[{'item_id': item_id, 'qty': 1, 'unit_price': 15.0}]}).get_json()
    assert j.get('ok') and j.get('order_no')

    # Refund
    # Find order id via listing
    ords = c.get(f"/api/orders/sales?q={j['order_no']}").get_json(); assert ords.get('ok')
    order_id = (ords.get('orders') or [{}])[0].get('id')
    j = c.post('/api/refunds', json={'order_id': order_id, 'lines':[{'item_id': item_id, 'qty': 1}], 'restock': True}).get_json(); assert j.get('ok')

    # Purchase receiving (stock up)
    sups = c.get('/api/suppliers').get_json().get('suppliers') or []
    supplier_id = sups[0]['id'] if sups else None
    if supplier_id:
        j = c.post('/api/orders/purchase/receive', json={'supplier_id': supplier_id, 'lines':[{'item_id': item_id, 'qty': 3, 'unit_cost': 9.5}]}).get_json()
        assert j.get('ok') and j.get('po_no')

    # Tailoring
    j = c.post('/api/tailoring/jobs', json={'customer_id': customer_id, 'priority':'High', 'due_date': date.today().isoformat()}).get_json(); assert j.get('ok'); job_id = j.get('id')
    j = c.patch(f'/api/tailoring/jobs/{job_id}/status', json={'status':'Ready'}).get_json(); assert j.get('ok')
    j = c.get('/api/tailoring/stats').get_json(); assert j.get('ok')

    # Finance
    accs = c.get('/api/finance/accounts').get_json(); assert accs.get('ok') and accs.get('accounts')
    acc_id = accs['accounts'][0]['id']
    j = c.post('/api/finance/entries', json={'account_id': acc_id, 'amount': 50.0, 'entry_date': date.today().isoformat(), 'description': 'pytest'}).get_json(); assert j.get('ok')
    j = c.get('/api/finance/summary?from=2000-01-01&to=2100-01-01').get_json(); assert j.get('ok')

    # Reports
    assert c.get('/api/reports/overview?from=2000-01-01&to=2100-01-01').get_json().get('ok')
    assert c.get('/api/reports/top-items?limit=5&from=2000-01-01&to=2100-01-01').get_json().get('ok')
    assert c.get('/api/reports/sales-trend?from=2000-01-01&to=2100-01-01&granularity=daily').get_json().get('ok')
    assert c.get('/api/reports/inventory-breakdown').get_json().get('ok')

    # Users CRUD
    u = c.post('/api/users', json={'username': 'pytest_user', 'password': 'secret12', 'role': 'Employee', 'email':'pytest@example.com'}).get_json(); assert u.get('ok'); uid = u.get('id')
    assert c.put(f'/api/users/{uid}', json={'email':'pytest2@example.com'}).get_json().get('ok')
    assert c.patch(f'/api/users/{uid}/password', json={'password':'secret34'}).get_json().get('ok')
    assert c.patch(f'/api/users/{uid}/status', json={'status':'Disabled'}).get_json().get('ok')
    assert c.delete(f'/api/users/{uid}').get_json().get('ok')

    # OTP dev
    otp = c.post('/api/otp/request', json={'email':'pytest@example.com'}).get_json(); assert otp.get('ok') and otp.get('dev_code')
    assert c.post('/api/otp/verify', json={'email':'pytest@example.com', 'code': otp['dev_code']}).get_json().get('ok')

