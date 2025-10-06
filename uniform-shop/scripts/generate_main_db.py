import os
import sqlite3
import random
from datetime import datetime, timedelta, date
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parents[1]
DB_PATH = BASE / 'data.db'
SCHEMA_PATH = BASE / 'schema.sql'

sys.path.append(str(BASE))
from db import ensure_migrations  # type: ignore


def main():
    if DB_PATH.exists():
        DB_PATH.unlink()
    schema = SCHEMA_PATH.read_text(encoding='utf-8')
    conn = sqlite3.connect(DB_PATH.as_posix())
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.executescript(schema)
    conn.commit()
    ensure_migrations(conn)

    rnd = random.Random(42)

    def rand_name(prefix, n):
        return f"{prefix} {n:04d}"

    def rand_email(prefix, n):
        return f"{prefix}{n:04d}@example.com"

    # Users
    users = [
        ('owner','owner123','Owner','Active','owner@example.com'),
        ('employee','employee123','Employee','Active','employee@example.com'),
        ('tailor','tailor123','Tailor','Active','tailor@example.com'),
    ]
    for i in range(1,6):
        users.append((f'emp{i}', 'password', 'Employee', 'Active', f'emp{i}@example.com'))
    cur.executemany("INSERT INTO users(username,password,role,status,email) VALUES(?,?,?,?,?)", users)
    conn.commit()

    # Suppliers (10 curated)
    suppliers = []
    for i in range(1,11):
        suppliers.append((f"Supplier {i:03d}", f"Contact {i}", f"555{i:07d}", f"sup{i:03d}@supplier.com", f"{i} Supply St"))
    cur.executemany("INSERT INTO suppliers(name,contact_person,phone,email,address) VALUES(?,?,?,?,?)", suppliers)
    conn.commit()

    # Customers (curated: schools, institutions, businesses)
    curated_customers = [
        ("Springfield High School", "info@springfieldhs.edu", "5550001001", "101 Elm St"),
        ("Greenwood Academy", "admin@greenwood.ac", "5550001002", "22 Pine Ave"),
        ("Riverside Public School", "office@riversideps.edu", "5550001003", "7 River Rd"),
        ("St. Mary's Convent", "contact@stmarys.edu", "5550001004", "14 Church St"),
        ("Oakridge International School", "hello@oakridge.is", "5550001005", "55 Oak Blvd"),
        ("BrightKids Preschool", "hi@brightkids.edu", "5550001006", "3 Daisy Ln"),
        ("Newton College", "bursar@newtoncollege.edu", "5550001007", "9 Campus Way"),
        ("City Hospital", "store@cityhospital.org", "5550001008", "1 Health Park"),
        ("State Police Academy", "kit@statepolice.gov", "5550001009", "99 Patriot Dr"),
        ("Metro Transit", "ops@metrotransit.gov", "5550001010", "200 Central Depot"),
        ("TechCorp Pvt Ltd", "hr@techcorp.com", "5550001011", "14 Silicon Ave"),
        ("BlueWave Manufacturing", "procure@bluewave.com", "5550001012", "77 Industrial Rd"),
        ("Ridgeview High", "contact@ridgeview.edu", "5550001013", "4 Ridge Rd"),
        ("Fairview Elementary", "office@fairview.edu", "5550001014", "12 Fairview Dr"),
        ("Lakeside School", "hello@lakeside.edu", "5550001015", "8 Lakeside Dr"),
        ("Hillcrest Academy", "info@hillcrest.edu", "5550001016", "6 Hill St"),
        ("Northview High", "admin@northview.edu", "5550001017", "18 North Ave"),
        ("Southvale Primary", "office@southvale.edu", "5550001018", "20 South St"),
        ("Eastfield Middle", "office@eastfield.edu", "5550001019", "15 East Pkwy"),
        ("Westbrook School", "office@westbrook.edu", "5550001020", "16 West Blvd"),
        ("Riverdale High", "admin@riverdale.edu", "5550001021", "11 Riverbank"),
        ("Cedar Grove School", "info@cedargrove.edu", "5550001022", "5 Cedar Ave"),
        ("Maple Leaf Academy", "hello@mapleleaf.edu", "5550001023", "13 Maple Dr"),
        ("Elmwood Prep", "office@elmwoodprep.edu", "5550001024", "7 Elmwood Rd"),
        ("Pinecrest High", "admin@pinecrest.edu", "5550001025", "9 Pinecrest Ln"),
        ("Willowdale School", "office@willowdale.edu", "5550001026", "10 Willow Way"),
        ("Sunnydale Primary", "office@sunnydale.edu", "5550001027", "2 Sunshine Rd"),
        ("Meadowbrook High", "info@meadowbrook.edu", "5550001028", "3 Meadow Ln"),
        ("Harborview School", "admin@harborview.edu", "5550001029", "19 Harbor Rd"),
        ("Brookside Elementary", "office@brookside.edu", "5550001030", "23 Brook St"),
    ]
    cur.executemany("INSERT INTO customers(name,email,phone,address) VALUES(?,?,?,?)", curated_customers)
    conn.commit()

    # Inventory items (curated core + 60 general)
    CATS = ['Top','Bottom','Shirt','Outerwear','Accessories']
    USES = ['School','Sports','Work','Casual']
    items = []
    # Curated core for realistic bundles
    curated_core = [
        ("SKU-SSW-0001", "School Shirt White", "Shirt", "School", "Supplier 001", "M", 500, 20, 10.0, 16.0, "Active"),
        ("SKU-SPG-0001", "School Pants Grey", "Bottom", "School", "Supplier 001", "M", 500, 20, 12.0, 19.0, "Active"),
        ("SKU-TIE-0001", "School Tie Navy", "Accessories", "School", "Supplier 001", "Std", 600, 30, 3.0, 6.0, "Active"),
        ("SKU-SOX-0001", "Socks (Pack)", "Accessories", "School", "Supplier 001", "Std", 800, 40, 2.0, 5.0, "Active"),
        ("SKU-BLA-0001", "Blazer Navy", "Outerwear", "School", "Supplier 001", "M", 200, 10, 30.0, 50.0, "Active"),
        ("SKU-BLT-0001", "Belt Black", "Accessories", "School", "Supplier 001", "Std", 400, 20, 4.0, 8.0, "Active"),
        ("SKU-STEE-0001", "Sports Tee", "Top", "Sports", "Supplier 001", "M", 500, 20, 6.0, 10.0, "Active"),
        ("SKU-SSHO-0001", "Sports Shorts", "Bottom", "Sports", "Supplier 001", "M", 500, 20, 7.0, 12.0, "Active"),
        # Books core
        ("SKU-BKM-0001", "Textbook Math G8", "Books", "School", "Supplier 002", "Std", 300, 20, 8.0, 12.0, "Active"),
        ("SKU-BKS-0001", "Textbook Science G8", "Books", "School", "Supplier 002", "Std", 300, 20, 8.5, 13.0, "Active"),
        ("SKU-BKE-0001", "Workbook English G8", "Books", "School", "Supplier 002", "Std", 300, 20, 6.0, 9.5, "Active"),
        ("SKU-NBK-0005", "Notebook (5-Pack)", "Accessories", "School", "Supplier 003", "Std", 600, 40, 2.5, 6.0, "Active"),
        ("SKU-BKR-0001", "Story Book Classic", "Books", "Casual", "Supplier 003", "Std", 200, 15, 4.0, 7.0, "Active"),
        ("SKU-DIC-EN01", "English Dictionary", "Books", "School", "Supplier 003", "Std", 150, 10, 5.0, 9.0, "Active"),
    ]
    items.extend(curated_core)
    start_index = 1
    for i in range(start_index, 61):
        cat = rnd.choice(CATS)
        use = rnd.choice(USES)
        size = rnd.choice(['S','M','L','XL','XXL','Std'])
        base = ''.join([w[0] for w in (cat + ' ' + use).split()])
        sku = f"SKU-{base}-{i+1000:04d}"
        on_hand = rnd.randint(5, 200)
        min_level = rnd.randint(5, 40)
        cost = rnd.uniform(5, 250)
        price = round(cost * rnd.uniform(1.2, 2.0), 2)
        status = 'Active' if rnd.random() > 0.1 else 'Inactive'
        supplier = suppliers[rnd.randrange(len(suppliers))][0]
        items.append((sku, f"{cat} {use} {i:03d}", cat, use, supplier, size, on_hand, min_level, cost, price, status))
    cur.executemany(
        """
        INSERT INTO inventory_items(sku,item_name,category,use_case,supplier,size,on_hand,min_level,cost_price,selling_price,status)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)
        """,
        items,
    )
    conn.commit()

    # Purchase orders — 10 POs (seed some incoming stock)
    item_ids = [r['id'] for r in conn.execute("SELECT id FROM inventory_items WHERE status='Active'")]
    for p in range(10):
        sup_row = conn.execute("SELECT id FROM suppliers ORDER BY RANDOM() LIMIT 1").fetchone()
        supplier_id = sup_row['id'] if sup_row else None
        po_no = f"PO-{datetime.now():%Y%m}-{p+1:05d}"
        lines = []
        for _ in range(rnd.randint(10,20)):
            if not item_ids: break
            iid = rnd.choice(item_ids)
            qty = rnd.randint(10, 80)
            unit_cost = conn.execute("SELECT cost_price FROM inventory_items WHERE id=?", (iid,)).fetchone()[0]
            lines.append((iid, qty, unit_cost))
        total = sum(q*uc for _,q,uc in lines)
        cur.execute("INSERT INTO purchase_orders(po_no,supplier_id,status,total) VALUES(?,?,?,?)", (po_no, supplier_id, 'Received', total))
        po_id = cur.lastrowid
        for iid, qty, unit_cost in lines:
            cur.execute("INSERT INTO purchase_order_lines(po_id,item_id,qty,unit_cost,line_total) VALUES(?,?,?,?,?)", (po_id, iid, qty, unit_cost, qty*unit_cost))
            cur.execute("UPDATE inventory_items SET on_hand=on_hand+?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (qty, iid))
            cur.execute("INSERT INTO stock_movements(item_id, delta, reason, ref_id, note) VALUES(?,?,?,?,?)", (iid, qty, 'PO_RECEIVE', po_no, None))
        conn.commit()

    # Sales orders — 33 realistic orders over the last 30 days (bundled sets)
    customer_ids = [r['id'] for r in conn.execute("SELECT id FROM customers").fetchall()]
    active_items = [dict(r) for r in conn.execute("SELECT id, item_name, size, selling_price, on_hand FROM inventory_items WHERE status='Active'")]
    # Map curated names to ids
    def item_id_by_name(name):
        row = conn.execute("SELECT id, selling_price, size FROM inventory_items WHERE item_name=?", (name,)).fetchone()
        return (row[0], row[1], row[2]) if row else (None, None, None)
    CUR = {
        'shirt': item_id_by_name('School Shirt White'),
        'pants': item_id_by_name('School Pants Grey'),
        'tie': item_id_by_name('School Tie Navy'),
        'socks': item_id_by_name('Socks (Pack)'),
        'blazer': item_id_by_name('Blazer Navy'),
        'belt': item_id_by_name('Belt Black'),
        'tee': item_id_by_name('Sports Tee'),
        'shorts': item_id_by_name('Sports Shorts'),
        # books
        'math8': item_id_by_name('Textbook Math G8'),
        'sci8': item_id_by_name('Textbook Science G8'),
        'eng8': item_id_by_name('Workbook English G8'),
        'nbk': item_id_by_name('Notebook (5-Pack)'),
        'story': item_id_by_name('Story Book Classic'),
        'dict': item_id_by_name('English Dictionary'),
    }
    for o in range(33):
        order_no = f"SO-{datetime.now():%Y%m}-{o+1:05d}"
        cust_id = rnd.choice(customer_ids)
        days_ago = rnd.randint(0, 29)
        created_at = (datetime.now() - timedelta(days=days_ago, hours=rnd.randint(0,23))).strftime('%Y-%m-%d %H:%M:%S')
        # Scenario mix with realistic bundles
        scenario = rnd.choices(['school','sports','winter','books','random'], weights=[5,3,2,3,1], k=1)[0]
        lines = []
        def add_line(key, qty=1):
            iid, price, size = CUR.get(key, (None, None, None))
            if not iid:
                return
            onh = conn.execute("SELECT on_hand FROM inventory_items WHERE id=?", (iid,)).fetchone()[0]
            q = min(qty, max(0, onh))
            if q <= 0:
                return
            lines.append((iid, size, q, price))
        if scenario == 'school':
            add_line('shirt', rnd.randint(1,2))
            add_line('pants', 1)
            add_line('tie', 1)
            if rnd.random() < 0.5: add_line('socks', 1)
            if rnd.random() < 0.3: add_line('belt', 1)
        elif scenario == 'sports':
            add_line('tee', 1)
            add_line('shorts', 1)
            if rnd.random() < 0.7: add_line('socks', 1)
        elif scenario == 'winter':
            add_line('blazer', 1)
            add_line('shirt', 1)
            add_line('tie', 1)
        elif scenario == 'books':
            # Grade 8 pack + optional notebook and dictionary
            add_line('math8', 1)
            add_line('sci8', 1)
            add_line('eng8', 1)
            if rnd.random() < 0.7: add_line('nbk', 1)
            if rnd.random() < 0.4: add_line('dict', 1)
        else:
            # random 1–3 items
            line_ct = rnd.randint(1,3)
            chosen = rnd.sample(active_items, k=min(line_ct, len(active_items)))
            for it in chosen:
                iid = it['id']
                on_hand = conn.execute("SELECT on_hand FROM inventory_items WHERE id=?", (iid,)).fetchone()[0]
                if on_hand <= 0:
                    continue
                qty = rnd.randint(1, min(2, on_hand))
                unit_price = conn.execute("SELECT selling_price FROM inventory_items WHERE id=?", (iid,)).fetchone()[0]
                lines.append((iid, it.get('size'), qty, unit_price))
        if not lines:
            continue
        subtotal = sum(q*up for _,_,q,up in lines)
        cur.execute("INSERT INTO sales_orders(order_no, customer_id, status, created_at, subtotal) VALUES(?,?,?,?,?)", (order_no, cust_id, 'Closed', created_at, subtotal))
        order_id = cur.lastrowid
        for iid, size, qty, unit_price in lines:
            cur.execute("INSERT INTO sales_order_lines(order_id,item_id,size,qty,unit_price,line_total) VALUES(?,?,?,?,?,?)", (order_id, iid, size, qty, unit_price, qty*unit_price))
            cur.execute("UPDATE inventory_items SET on_hand=on_hand-?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (qty, iid))
            cur.execute("INSERT INTO stock_movements(item_id, delta, reason, ref_id, note) VALUES(?,?,?,?,?)", (iid, -qty, 'SO_DISPATCH', order_no, None))
        # Finance entry: Sales
        acc = conn.execute("SELECT id FROM gl_accounts WHERE name='Sales' LIMIT 1").fetchone()
        if not acc:
            cur.execute("INSERT INTO gl_accounts(name,type) VALUES(?,?)", ('Sales','Income'))
            acc_id = cur.lastrowid
        else:
            acc_id = acc['id']
        cur.execute("INSERT INTO gl_entries(account_id, amount, entry_date, description, created_by) VALUES(?,?,?,?,?)", (acc_id, float(subtotal), created_at.split(' ')[0], f"Sales {order_no}", 1))
        conn.commit()
    conn.commit()

    # Tailoring jobs (35)
    for j in range(1,36):
        cust_id = rnd.choice(customer_ids)
        status = rnd.choice(['Requested','In Progress','Ready','Delivered'])
        due = (date.today() + timedelta(days=rnd.randint(-15,30))).isoformat()
        notes = f"Job {j} notes"
        job_no = f"JOB-{j:05d}"
        cur.execute("INSERT INTO tailoring_jobs(job_no,customer_id,status,priority,due_date,notes) VALUES(?,?,?,?,?,?)", (job_no, cust_id, status, rnd.choice(['Normal','High']), due, notes))
    conn.commit()

    # Refunds (~10%)
    order_ids = [r['id'] for r in conn.execute("SELECT id FROM sales_orders").fetchall()]
    sample_k = max(1, int(len(order_ids)*0.10))
    for rid in rnd.sample(order_ids, k=sample_k):
        line = conn.execute("SELECT item_id, qty, unit_price FROM sales_order_lines WHERE order_id=? ORDER BY RANDOM() LIMIT 1", (rid,)).fetchone()
        if not line: continue
        qty = 1 if line['qty'] > 0 else 0
        if qty <= 0: continue
        amount = qty * float(line['unit_price'])
        cur.execute("INSERT INTO refunds(order_id, amount, reason) VALUES(?,?,?)", (rid, amount, 'QA refund'))
        cur.execute("UPDATE inventory_items SET on_hand=on_hand+? WHERE id=?", (qty, line['item_id']))
        cur.execute("INSERT INTO stock_movements(item_id, delta, reason, ref_id, note) VALUES(?,?,?,?,?)", (line['item_id'], qty, 'SO_RETURN', str(rid), 'Refund restock'))
    conn.commit()

    conn.close()
    print("Generated:", DB_PATH, "bytes:", DB_PATH.stat().st_size)


if __name__ == '__main__':
    main()
