import os, json, sqlite3, random, string, time, smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
try:
    import requests as req_lib
    SMS_AVAILABLE = True
except ImportError:
    SMS_AVAILABLE = False

# ── Email Config (Gmail) ──────────────────────────────────────────────────────
# Use a Gmail account. Enable 2FA, then create an App Password:
# myaccount.google.com → Security → App Passwords → Generate
EMAIL_HOST     = 'smtp.gmail.com'
EMAIL_PORT     = 587
EMAIL_USER     = os.environ.get('EMAIL_USER', 'your_gmail@gmail.com')
EMAIL_PASSWORD = os.environ.get('EMAIL_PASSWORD', 'your_app_password_here')
EMAIL_FROM     = f'SuperMart Pro <{EMAIL_USER}>'

# ── Fast2SMS Config (optional SMS) ───────────────────────────────────────────
FAST2SMS_API_KEY = 'YOUR_FAST2SMS_API_KEY_HERE'

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'supermarket_secret_2024_expo')
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

def allowed_file(f): return '.' in f and f.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def get_db():
    db = sqlite3.connect('database.db')
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session: return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session: return redirect(url_for('login'))
        if session.get('role') != 'admin':
            flash('Admin access required!', 'danger')
            return redirect(url_for('billing'))
        return f(*args, **kwargs)
    return decorated

def gen_bill_no():
    return 'BILL-' + datetime.now().strftime('%Y%m%d') + '-' + ''.join(random.choices(string.digits, k=4))

# ── AUTH ──────────────────────────────────────────────────────────────────────
@app.route('/')
def index():
    return redirect(url_for('dashboard') if 'user_id' in session else url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        db = get_db()
        user = db.execute('SELECT * FROM users WHERE username=? AND is_active=1', (request.form['username'],)).fetchone()
        db.close()
        if user and check_password_hash(user['password'], request.form['password']):
            session.update({'user_id': user['id'], 'username': user['username'],
                            'role': user['role'], 'full_name': user['full_name']})
            flash(f'Welcome back, {user["full_name"]}!', 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid credentials!', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear(); flash('Logged out!', 'info'); return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        db = get_db()
        try:
            db.execute('INSERT INTO users (username,password,full_name,email,phone,role) VALUES (?,?,?,?,?,?)',
                (request.form['username'], generate_password_hash(request.form['password']),
                 request.form['full_name'], request.form.get('email',''),
                 request.form.get('phone',''), request.form.get('role','cashier')))
            db.commit(); flash('Account created! Please login.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError: flash('Username already exists!', 'danger')
        finally: db.close()
    return render_template('register.html')

# ── DASHBOARD ─────────────────────────────────────────────────────────────────
@app.route('/dashboard')
@login_required
def dashboard():
    if session.get('role') != 'admin': return redirect(url_for('billing'))
    db = get_db()
    stats = {
        'total_revenue': db.execute("SELECT COALESCE(SUM(total_amount),0) FROM bills WHERE payment_status='completed'").fetchone()[0],
        'total_bills': db.execute("SELECT COUNT(*) FROM bills").fetchone()[0],
        'total_products': db.execute("SELECT COUNT(*) FROM products WHERE is_active=1").fetchone()[0],
        'total_customers': db.execute("SELECT COUNT(*) FROM customers").fetchone()[0],
        'low_stock': db.execute("SELECT COUNT(*) FROM products WHERE stock<=min_stock AND is_active=1").fetchone()[0],
        'today_revenue': db.execute("SELECT COALESCE(SUM(total_amount),0) FROM bills WHERE DATE(created_at)=DATE('now') AND payment_status='completed'").fetchone()[0],
        'today_bills': db.execute("SELECT COUNT(*) FROM bills WHERE DATE(created_at)=DATE('now')").fetchone()[0],
    }
    recent_bills = db.execute('''SELECT b.*,u.full_name as cashier_name,c.name as customer_name
        FROM bills b LEFT JOIN users u ON b.user_id=u.id LEFT JOIN customers c ON b.customer_id=c.id
        ORDER BY b.created_at DESC LIMIT 8''').fetchall()
    low_stock_products = db.execute('''SELECT p.*,cat.name as category_name FROM products p
        LEFT JOIN categories cat ON p.category_id=cat.id
        WHERE p.stock<=p.min_stock AND p.is_active=1 ORDER BY p.stock ASC LIMIT 6''').fetchall()
    notifications = db.execute('SELECT * FROM notifications WHERE is_read=0 ORDER BY created_at DESC LIMIT 5').fetchall()
    db.close()
    return render_template('admin_dashboard.html', stats=stats, recent_bills=recent_bills,
                           low_stock_products=low_stock_products, notifications=notifications)

# ── PRODUCTS ──────────────────────────────────────────────────────────────────
@app.route('/products')
@login_required
def products():
    db = get_db()
    search = request.args.get('search',''); cat_id = request.args.get('category',''); sort = request.args.get('sort','name')
    q = 'SELECT p.*,cat.name as category_name,s.name as supplier_name FROM products p LEFT JOIN categories cat ON p.category_id=cat.id LEFT JOIN suppliers s ON p.supplier_id=s.id WHERE p.is_active=1'
    params = []
    if search: q += ' AND (p.name LIKE ? OR p.barcode LIKE ?)'; params += [f'%{search}%',f'%{search}%']
    if cat_id: q += ' AND p.category_id=?'; params.append(cat_id)
    q += {' price_asc':' ORDER BY p.price ASC',' price_desc':' ORDER BY p.price DESC',' stock':' ORDER BY p.stock ASC'}.get(' '+sort,' ORDER BY p.name ASC')
    prods = db.execute(q, params).fetchall()
    cats = db.execute('SELECT * FROM categories ORDER BY name').fetchall()
    db.close()
    return render_template('products.html', products=prods, categories=cats, search=search, selected_category=cat_id, sort=sort)

@app.route('/products/add', methods=['GET','POST'])
@login_required
def add_product():
    db = get_db()
    if request.method == 'POST':
        barcode = request.form.get('barcode') or ''.join(random.choices(string.digits, k=13))
        img = None
        if 'image' in request.files:
            f = request.files['image']
            if f and f.filename and allowed_file(f.filename):
                fn = datetime.now().strftime('%Y%m%d%H%M%S') + '_' + secure_filename(f.filename)
                f.save(os.path.join(app.config['UPLOAD_FOLDER'], fn)); img = fn
        try:
            db.execute('''INSERT INTO products (name,barcode,category_id,supplier_id,price,cost_price,stock,min_stock,unit,expiry_date,description,image)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                (request.form['name'], barcode, request.form.get('category_id') or None,
                 request.form.get('supplier_id') or None, float(request.form['price']),
                 float(request.form.get('cost_price',0)), int(request.form.get('stock',0)),
                 int(request.form.get('min_stock',10)), request.form.get('unit','pcs'),
                 request.form.get('expiry_date') or None, request.form.get('description',''), img))
            db.commit(); flash('Product added!', 'success'); return redirect(url_for('products'))
        except sqlite3.IntegrityError: flash('Barcode already exists!', 'danger')
        finally: db.close()
    else:
        cats = db.execute('SELECT * FROM categories').fetchall()
        sups = db.execute('SELECT * FROM suppliers WHERE is_active=1').fetchall()
        db.close()
        return render_template('add_product.html', categories=cats, suppliers=sups)

@app.route('/products/edit/<int:pid>', methods=['GET','POST'])
@login_required
def edit_product(pid):
    db = get_db()
    if request.method == 'POST':
        prod = db.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone()
        img = prod['image']
        if 'image' in request.files:
            f = request.files['image']
            if f and f.filename and allowed_file(f.filename):
                fn = datetime.now().strftime('%Y%m%d%H%M%S') + '_' + secure_filename(f.filename)
                f.save(os.path.join(app.config['UPLOAD_FOLDER'], fn)); img = fn
        db.execute('''UPDATE products SET name=?,price=?,cost_price=?,stock=?,min_stock=?,unit=?,
            category_id=?,supplier_id=?,expiry_date=?,description=?,image=? WHERE id=?''',
            (request.form['name'], float(request.form['price']), float(request.form.get('cost_price',0)),
             int(request.form.get('stock',0)), int(request.form.get('min_stock',10)),
             request.form.get('unit','pcs'), request.form.get('category_id') or None,
             request.form.get('supplier_id') or None, request.form.get('expiry_date') or None,
             request.form.get('description',''), img, pid))
        db.commit(); db.close(); flash('Product updated!', 'success'); return redirect(url_for('products'))
    prod = db.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone()
    cats = db.execute('SELECT * FROM categories').fetchall()
    sups = db.execute('SELECT * FROM suppliers WHERE is_active=1').fetchall()
    db.close()
    return render_template('edit_product.html', product=prod, categories=cats, suppliers=sups)

@app.route('/products/delete/<int:pid>', methods=['POST'])
@admin_required
def delete_product(pid):
    db = get_db(); db.execute('UPDATE products SET is_active=0 WHERE id=?',(pid,)); db.commit(); db.close()
    return jsonify({'success': True})

# ── BILLING / POS ─────────────────────────────────────────────────────────────
@app.route('/billing')
@login_required
def billing():
    db = get_db()
    cats = db.execute('SELECT * FROM categories ORDER BY name').fetchall()
    prods = db.execute('''SELECT p.*,cat.name as category_name FROM products p
        LEFT JOIN categories cat ON p.category_id=cat.id WHERE p.is_active=1 AND p.stock>0 ORDER BY p.name''').fetchall()
    db.close()
    return render_template('billing.html', categories=cats, products=prods)

@app.route('/billing/checkout', methods=['POST'])
@login_required
def checkout():
    data = request.get_json(); cart = data.get('cart', [])
    if not cart: return jsonify({'success': False, 'message': 'Cart is empty'})
    db = get_db()
    try:
        customer_id = None
        phone = data.get('customer_phone','').strip()
        if phone:
            cust = db.execute('SELECT * FROM customers WHERE phone=?', (phone,)).fetchone()
            if cust: customer_id = cust['id']
            else:
                db.execute('INSERT INTO customers (name,phone) VALUES (?,?)', (data.get('customer_name','Walk-in'), phone))
                db.commit(); customer_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
        discount_amount = 0; disc_code = data.get('discount_code','').strip()
        if disc_code:
            disc = db.execute("SELECT * FROM discounts WHERE code=? AND is_active=1 AND (valid_to IS NULL OR valid_to>=DATE('now'))", (disc_code,)).fetchone()
            if disc:
                sub_raw = sum(i['price']*i['quantity'] for i in cart)
                if sub_raw >= disc['min_purchase']:
                    discount_amount = min(sub_raw * disc['discount_percent']/100, disc['max_discount'])
                    db.execute('UPDATE discounts SET times_used=times_used+1 WHERE id=?', (disc['id'],))
        subtotal = sum(i['price']*i['quantity'] for i in cart)
        taxable = subtotal - discount_amount; tax = round(taxable*18/100, 2); total = round(taxable+tax, 2)
        bill_no = gen_bill_no()
        db.execute('''INSERT INTO bills (bill_number,user_id,customer_id,subtotal,discount_amount,discount_code,tax_rate,tax_amount,total_amount,payment_method)
            VALUES (?,?,?,?,?,?,?,?,?,?)''',
            (bill_no, session['user_id'], customer_id, subtotal, discount_amount, disc_code, 18.0, tax, total, data.get('payment_method','cash')))
        db.commit(); bill_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
        for item in cart:
            db.execute('INSERT INTO bill_items (bill_id,product_id,quantity,unit_price,total) VALUES (?,?,?,?,?)',
                (bill_id, item['product_id'], item['quantity'], item['price'], item['price']*item['quantity']))
            db.execute('UPDATE products SET stock=stock-? WHERE id=?', (item['quantity'], item['product_id']))
            p = db.execute('SELECT * FROM products WHERE id=?', (item['product_id'],)).fetchone()
            if p and p['stock'] <= p['min_stock']:
                db.execute("INSERT INTO notifications (title,message,type) VALUES (?,?,?)",
                    (f'Low Stock: {p["name"]}', f'Only {p["stock"]} units remaining!', 'warning'))
        if customer_id:
            pts = int(total/10)
            db.execute('UPDATE customers SET loyalty_points=loyalty_points+?,total_purchases=total_purchases+? WHERE id=?', (pts, total, customer_id))
        db.commit(); db.close()
        return jsonify({'success': True, 'bill_id': bill_id, 'bill_number': bill_no, 'total': total})
    except Exception as e:
        db.close(); return jsonify({'success': False, 'message': str(e)})

# ── INVOICE ───────────────────────────────────────────────────────────────────
@app.route('/invoice/<int:bill_id>')
@login_required
def invoice(bill_id):
    db = get_db()
    bill = db.execute('''SELECT b.*,u.full_name as cashier_name,c.name as customer_name,c.phone as customer_phone,c.loyalty_points
        FROM bills b LEFT JOIN users u ON b.user_id=u.id LEFT JOIN customers c ON b.customer_id=c.id WHERE b.id=?''', (bill_id,)).fetchone()
    items = db.execute('''SELECT bi.*,p.name as product_name,p.unit FROM bill_items bi
        JOIN products p ON bi.product_id=p.id WHERE bi.bill_id=?''', (bill_id,)).fetchall()
    db.close()
    return render_template('invoice.html', bill=bill, items=items)

# ── BILLING HISTORY ───────────────────────────────────────────────────────────
@app.route('/billing-history')
@login_required
def billing_history():
    db = get_db(); page = int(request.args.get('page',1)); per_page = 15; offset = (page-1)*per_page
    search = request.args.get('search','')
    q = '''SELECT b.*,u.full_name as cashier_name,c.name as customer_name FROM bills b
        LEFT JOIN users u ON b.user_id=u.id LEFT JOIN customers c ON b.customer_id=c.id'''
    params = []
    if search: q += ' WHERE (b.bill_number LIKE ? OR c.name LIKE ? OR c.phone LIKE ?)'; params = [f'%{search}%']*3
    q += ' ORDER BY b.created_at DESC LIMIT ? OFFSET ?'; params += [per_page, offset]
    bills = db.execute(q, params).fetchall()
    total = db.execute('SELECT COUNT(*) FROM bills').fetchone()[0]
    db.close()
    return render_template('billing_history.html', bills=bills, page=page,
                           total_pages=(total+per_page-1)//per_page, search=search)

# ── ANALYTICS ─────────────────────────────────────────────────────────────────
@app.route('/analytics')
@admin_required
def analytics():
    return render_template('analytics.html')

@app.route('/api/analytics/daily')
@admin_required
def analytics_daily():
    db = get_db()
    data = db.execute("""SELECT DATE(created_at) as date,COUNT(*) as bills,COALESCE(SUM(total_amount),0) as revenue
        FROM bills WHERE created_at>=DATE('now','-30 days') AND payment_status='completed'
        GROUP BY DATE(created_at) ORDER BY date""").fetchall()
    db.close(); return jsonify([dict(d) for d in data])

@app.route('/api/analytics/categories')
@admin_required
def analytics_categories():
    db = get_db()
    data = db.execute('''SELECT COALESCE(cat.name,'Uncategorized') as name,
        COALESCE(SUM(bi.total),0) as revenue,COALESCE(SUM(bi.quantity),0) as qty
        FROM bill_items bi JOIN products p ON bi.product_id=p.id
        LEFT JOIN categories cat ON p.category_id=cat.id GROUP BY cat.name ORDER BY revenue DESC LIMIT 8''').fetchall()
    db.close(); return jsonify([dict(d) for d in data])

@app.route('/api/analytics/top_products')
@admin_required
def analytics_top_products():
    db = get_db()
    data = db.execute('''SELECT p.name,COALESCE(SUM(bi.quantity),0) as qty_sold,COALESCE(SUM(bi.total),0) as revenue
        FROM bill_items bi JOIN products p ON bi.product_id=p.id
        GROUP BY p.id ORDER BY qty_sold DESC LIMIT 10''').fetchall()
    db.close(); return jsonify([dict(d) for d in data])

@app.route('/api/analytics/monthly')
@admin_required
def analytics_monthly():
    db = get_db()
    data = db.execute("""SELECT strftime('%Y-%m',created_at) as month,COUNT(*) as bills,COALESCE(SUM(total_amount),0) as revenue
        FROM bills WHERE payment_status='completed'
        GROUP BY strftime('%Y-%m',created_at) ORDER BY month DESC LIMIT 12""").fetchall()
    db.close(); return jsonify([dict(d) for d in data])

# ── CUSTOMERS ─────────────────────────────────────────────────────────────────
@app.route('/customers')
@login_required
def customers():
    db = get_db(); search = request.args.get('search','')
    custs = db.execute('SELECT * FROM customers WHERE name LIKE ? OR phone LIKE ? ORDER BY total_purchases DESC',
        (f'%{search}%', f'%{search}%')).fetchall()
    db.close(); return render_template('customers.html', customers=custs, search=search)

@app.route('/api/customer/phone/<phone>')
@login_required
def get_customer_by_phone(phone):
    db = get_db(); c = db.execute('SELECT * FROM customers WHERE phone=?',(phone,)).fetchone(); db.close()
    return jsonify({'success': True, 'customer': dict(c)}) if c else jsonify({'success': False})

# ── STOCK ─────────────────────────────────────────────────────────────────────
@app.route('/stock')
@login_required
def stock_management():
    db = get_db()
    prods = db.execute('''SELECT p.*,cat.name as category_name,s.name as supplier_name FROM products p
        LEFT JOIN categories cat ON p.category_id=cat.id
        LEFT JOIN suppliers s ON p.supplier_id=s.id WHERE p.is_active=1 ORDER BY p.stock ASC''').fetchall()
    stats = {
        'total_products': db.execute("SELECT COUNT(*) FROM products WHERE is_active=1").fetchone()[0],
        'low_stock': db.execute("SELECT COUNT(*) FROM products WHERE stock<=min_stock AND is_active=1").fetchone()[0],
        'out_of_stock': db.execute("SELECT COUNT(*) FROM products WHERE stock=0 AND is_active=1").fetchone()[0],
        'expiring_soon': db.execute("SELECT COUNT(*) FROM products WHERE expiry_date<=DATE('now','+30 days') AND expiry_date>=DATE('now') AND is_active=1").fetchone()[0],
    }
    db.close(); return render_template('stock_management.html', products=prods, stats=stats)

@app.route('/stock/update/<int:pid>', methods=['POST'])
@login_required
def update_stock(pid):
    db = get_db()
    db.execute('UPDATE products SET stock=stock+? WHERE id=?', (int(request.form.get('quantity',0)), pid))
    db.commit(); db.close(); flash('Stock updated!', 'success'); return redirect(url_for('stock_management'))

# ── ADMIN USERS ───────────────────────────────────────────────────────────────
@app.route('/admin/users')
@admin_required
def admin_users():
    db = get_db(); users = db.execute('SELECT * FROM users ORDER BY created_at DESC').fetchall(); db.close()
    return render_template('admin_users.html', users=users)

@app.route('/admin/users/toggle/<int:uid>', methods=['POST'])
@admin_required
def toggle_user(uid):
    db = get_db(); u = db.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
    new = 0 if u['is_active'] else 1
    db.execute('UPDATE users SET is_active=? WHERE id=?',(new,uid)); db.commit(); db.close()
    return jsonify({'success': True, 'is_active': new})

# ── DISCOUNT API ──────────────────────────────────────────────────────────────
@app.route('/api/discount/validate', methods=['POST'])
@login_required
def validate_discount():
    data = request.get_json(); code = data.get('code',''); subtotal = data.get('subtotal',0)
    db = get_db()
    disc = db.execute("SELECT * FROM discounts WHERE code=? AND is_active=1 AND (valid_to IS NULL OR valid_to>=DATE('now'))", (code,)).fetchone()
    db.close()
    if not disc: return jsonify({'success': False, 'message': 'Invalid coupon code'})
    if subtotal < disc['min_purchase']: return jsonify({'success': False, 'message': f'Min purchase ₹{disc["min_purchase"]:.0f} required'})
    amt = min(subtotal * disc['discount_percent']/100, disc['max_discount'])
    return jsonify({'success': True, 'discount_amount': round(amt,2), 'percent': disc['discount_percent'], 'description': disc['description']})

# ── NOTIFICATIONS ─────────────────────────────────────────────────────────────
@app.route('/api/notifications')
@login_required
def get_notifications():
    db = get_db(); n = db.execute('SELECT * FROM notifications WHERE is_read=0 ORDER BY created_at DESC LIMIT 10').fetchall(); db.close()
    return jsonify([dict(x) for x in n])

@app.route('/api/notifications/read/<int:nid>', methods=['POST'])
@login_required
def mark_read(nid):
    db = get_db(); db.execute('UPDATE notifications SET is_read=1 WHERE id=?',(nid,)); db.commit(); db.close()
    return jsonify({'success': True})

# ── API: PRODUCT SEARCH ───────────────────────────────────────────────────────
@app.route('/api/products/search')
@login_required
def search_products_api():
    q = request.args.get('q','')
    db = get_db()
    prods = db.execute('''SELECT p.*,cat.name as category_name FROM products p
        LEFT JOIN categories cat ON p.category_id=cat.id
        WHERE p.is_active=1 AND p.stock>0 AND (p.name LIKE ? OR p.barcode LIKE ?) LIMIT 10''',
        (f'%{q}%', f'%{q}%')).fetchall()
    db.close(); return jsonify([dict(p) for p in prods])

@app.route('/api/product/barcode/<barcode>')
@login_required
def get_product_by_barcode(barcode):
    db = get_db()
    p = db.execute('SELECT p.*,cat.name as category_name FROM products p LEFT JOIN categories cat ON p.category_id=cat.id WHERE p.barcode=? AND p.is_active=1', (barcode,)).fetchone()
    db.close()
    return jsonify({'success': True, 'product': dict(p)}) if p else jsonify({'success': False, 'message': 'Not found'})

# ── CATEGORIES (admin) ────────────────────────────────────────────────────────
@app.route('/admin/categories', methods=['GET','POST'])
@admin_required
def admin_categories():
    db = get_db()
    if request.method == 'POST':
        db.execute('INSERT OR IGNORE INTO categories (name,description,icon) VALUES (?,?,?)',
            (request.form['name'], request.form.get('description',''), request.form.get('icon','fa-tag')))
        db.commit(); flash('Category added!', 'success')
    cats = db.execute('SELECT c.*,COUNT(p.id) as product_count FROM categories c LEFT JOIN products p ON c.id=p.category_id AND p.is_active=1 GROUP BY c.id').fetchall()
    db.close(); return render_template('admin_categories.html', categories=cats)

# ── CUSTOMER KIOSK ───────────────────────────────────────────────────────────
@app.route('/kiosk')
def kiosk():
    """Customer self-service shopping page (no login required)."""
    db = get_db()
    cats = db.execute('SELECT * FROM categories ORDER BY name').fetchall()
    prods = db.execute('''SELECT p.*,cat.name as category_name FROM products p
        LEFT JOIN categories cat ON p.category_id=cat.id
        WHERE p.is_active=1 AND p.stock>0 ORDER BY cat.name, p.name''').fetchall()
    db.close()
    # Session cart for kiosk
    kiosk_cart = session.get('kiosk_cart', [])
    return render_template('customer_kiosk.html', categories=cats, products=prods, kiosk_cart=kiosk_cart)

@app.route('/kiosk/cart/add', methods=['POST'])
def kiosk_add_to_cart():
    data = request.get_json()
    pid = data.get('product_id'); qty = int(data.get('quantity', 1))
    db = get_db()
    p = db.execute('SELECT * FROM products WHERE id=? AND is_active=1 AND stock>0', (pid,)).fetchone()
    db.close()
    if not p: return jsonify({'success': False, 'message': 'Product not available'})
    cart = session.get('kiosk_cart', [])
    existing = next((i for i in cart if i['product_id'] == pid), None)
    if existing:
        new_qty = existing['quantity'] + qty
        if new_qty > p['stock']: return jsonify({'success': False, 'message': 'Insufficient stock'})
        existing['quantity'] = new_qty
    else:
        cart.append({'product_id': pid, 'name': p['name'], 'price': p['price'],
                     'quantity': qty, 'unit': p['unit']})
    session['kiosk_cart'] = cart
    session.modified = True
    total = sum(i['price'] * i['quantity'] for i in cart)
    return jsonify({'success': True, 'cart_count': sum(i['quantity'] for i in cart),
                    'cart_total': round(total, 2), 'cart': cart})

@app.route('/kiosk/cart/update', methods=['POST'])
def kiosk_update_cart():
    data = request.get_json(); pid = data.get('product_id'); qty = int(data.get('quantity', 0))
    cart = session.get('kiosk_cart', [])
    if qty <= 0: cart = [i for i in cart if i['product_id'] != pid]
    else:
        item = next((i for i in cart if i['product_id'] == pid), None)
        if item: item['quantity'] = qty
    session['kiosk_cart'] = cart; session.modified = True
    total = sum(i['price'] * i['quantity'] for i in cart)
    return jsonify({'success': True, 'cart_count': sum(i['quantity'] for i in cart), 'cart_total': round(total, 2), 'cart': cart})

@app.route('/kiosk/cart/clear', methods=['POST'])
def kiosk_clear_cart():
    session['kiosk_cart'] = []; session.modified = True
    return jsonify({'success': True})

@app.route('/kiosk/order/submit', methods=['POST'])
def kiosk_submit_order():
    cart = session.get('kiosk_cart', [])
    if not cart: return jsonify({'success': False, 'message': 'Cart is empty'})
    data = request.get_json() or {}
    customer_name = data.get('customer_name', 'Walk-in').strip() or 'Walk-in'
    phone = data.get('phone', '').strip()
    note = data.get('note', '').strip()
    db = get_db()
    try:
        customer_id = None
        if phone:
            c = db.execute('SELECT * FROM customers WHERE phone=?', (phone,)).fetchone()
            if c: customer_id = c['id']; customer_name = c['name']
            else:
                db.execute('INSERT INTO customers (name,phone) VALUES (?,?)', (customer_name, phone))
                db.commit(); customer_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
        db.execute('INSERT INTO customer_orders (customer_id,customer_name,note) VALUES (?,?,?)',
                   (customer_id, customer_name, note))
        db.commit()
        order_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
        for item in cart:
            db.execute('INSERT INTO customer_order_items (order_id,product_id,quantity,unit_price) VALUES (?,?,?,?)',
                       (order_id, item['product_id'], item['quantity'], item['price']))
        db.commit()
        session['kiosk_cart'] = []; session.modified = True
        db.close()
        return jsonify({'success': True, 'order_id': order_id, 'order_number': f'ORD-{order_id:04d}',
                        'message': f'Order ORD-{order_id:04d} placed! Please proceed to cashier.'})
    except Exception as e:
        db.close(); return jsonify({'success': False, 'message': str(e)})

@app.route('/api/pending-orders')
@login_required
def pending_orders():
    db = get_db()
    orders = db.execute('''SELECT co.*, COUNT(coi.id) as item_count,
        COALESCE(SUM(coi.quantity * coi.unit_price), 0) as order_total
        FROM customer_orders co
        LEFT JOIN customer_order_items coi ON co.id=coi.order_id
        WHERE co.status='pending'
        GROUP BY co.id ORDER BY co.created_at DESC''').fetchall()
    db.close()
    return jsonify([dict(o) for o in orders])

@app.route('/api/load-order/<int:order_id>')
@login_required
def load_order(order_id):
    db = get_db()
    order = db.execute('SELECT * FROM customer_orders WHERE id=?', (order_id,)).fetchone()
    if not order: db.close(); return jsonify({'success': False, 'message': 'Order not found'})
    items = db.execute('''SELECT coi.*,p.name,p.unit,p.stock FROM customer_order_items coi
        JOIN products p ON coi.product_id=p.id WHERE coi.order_id=?''', (order_id,)).fetchall()
    db.execute("UPDATE customer_orders SET status='processing' WHERE id=?", (order_id,))
    db.commit(); db.close()
    cart = [{'product_id': i['product_id'], 'name': i['name'], 'price': i['unit_price'],
              'quantity': i['quantity'], 'max_stock': i['stock']} for i in items]
    return jsonify({'success': True, 'cart': cart, 'customer_name': order['customer_name'],
                    'order_number': f'ORD-{order_id:04d}'})

@app.route('/api/order/complete/<int:order_id>', methods=['POST'])
@login_required
def complete_order(order_id):
    db = get_db()
    db.execute("UPDATE customer_orders SET status='completed' WHERE id=?", (order_id,))
    db.commit(); db.close()
    return jsonify({'success': True})

# ── OTP SYSTEM ────────────────────────────────────────────────────────────────
def send_email_otp(to_email, otp, username='User'):
    """Send OTP via Gmail SMTP. Returns (success, message)."""
    if EMAIL_USER == 'your_gmail@gmail.com' or EMAIL_PASSWORD == 'your_app_password_here':
        print(f'[EMAIL OTP DEMO] To: {to_email} | OTP: {otp}')
        return False, 'demo'  # Demo mode - not configured
    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = f'SuperMart Pro - Your Login OTP: {otp}'
        msg['From']    = EMAIL_FROM
        msg['To']      = to_email
        html = f"""
        <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;background:#1a2236;color:#e8eaf6;border-radius:16px;overflow:hidden">
          <div style="background:linear-gradient(135deg,#6c63ff,#00d4aa);padding:28px;text-align:center">
            <h2 style="color:#fff;margin:0;font-size:1.5rem">SuperMart Pro</h2>
            <p style="color:rgba(255,255,255,0.8);margin:4px 0 0">Professional Billing System</p>
          </div>
          <div style="padding:32px;text-align:center">
            <p style="font-size:1rem;color:#8892b0;margin-bottom:8px">Hi <strong style="color:#e8eaf6">{username}</strong>,</p>
            <p style="color:#8892b0;margin-bottom:24px">Your login OTP is:</p>
            <div style="background:#232f45;border-radius:12px;padding:20px;margin:0 auto 24px;display:inline-block">
              <span style="font-size:2.5rem;font-weight:900;letter-spacing:0.2em;color:#6c63ff">{otp}</span>
            </div>
            <p style="color:#8892b0;font-size:0.85rem">This OTP is valid for <strong>5 minutes</strong> and can only be used once.</p>
            <p style="color:#ff6b6b;font-size:0.78rem;margin-top:12px">If you did not request this, please ignore this email.</p>
          </div>
          <div style="background:#0f1629;padding:16px;text-align:center;font-size:0.75rem;color:#4a5568">
            &copy; 2024 SuperMart Pro Billing System
          </div>
        </div>"""
        msg.attach(MIMEText(html, 'html'))
        server = smtplib.SMTP(EMAIL_HOST, EMAIL_PORT)
        server.ehlo(); server.starttls(); server.ehlo()
        server.login(EMAIL_USER, EMAIL_PASSWORD)
        server.sendmail(EMAIL_USER, to_email, msg.as_string())
        server.quit()
        return True, f'OTP sent to {to_email}'
    except Exception as e:
        print(f'Email error: {e}')
        return False, str(e)

def send_sms_otp(phone, otp):
    """Send OTP via Fast2SMS. Returns True on success."""
    if not SMS_AVAILABLE or FAST2SMS_API_KEY == 'YOUR_FAST2SMS_API_KEY_HERE':
        print(f'[OTP DEMO] Phone: {phone} | OTP: {otp}')
        return False
    try:
        resp = req_lib.post('https://www.fast2sms.com/dev/bulkV2', headers={
            'authorization': FAST2SMS_API_KEY, 'Content-Type': 'application/json'
        }, json={'variables_values': otp, 'route': 'otp', 'numbers': phone}, timeout=10)
        return resp.json().get('return', False)
    except Exception as e:
        print(f'SMS Error: {e}'); return False

@app.route('/api/otp/send', methods=['POST'])
def send_otp():
    data = request.get_json()
    phone   = data.get('phone', '').strip()
    purpose = data.get('purpose', 'login')
    username_hint = data.get('username', '').strip()
    otp = str(random.randint(100000, 999999))
    session[f'otp_{purpose}']      = otp
    session[f'otp_{purpose}_time'] = time.time()

    # ── Login OTP: send to user's registered email ──────────────────────────
    if purpose == 'login' and username_hint:
        db = get_db()
        user = db.execute('SELECT * FROM users WHERE username=? AND is_active=1',
                          (username_hint,)).fetchone()
        db.close()
        if user and user['email']:
            ok, msg = send_email_otp(user['email'], otp, user['full_name'])
            if ok:
                return jsonify({'success': True, 'demo': False,
                                'message': f'OTP sent to {user["email"]}'})
            else:
                # Email not configured → demo mode
                return jsonify({'success': True, 'demo': True, 'otp': otp,
                                'message': 'Demo mode: set EMAIL_USER & EMAIL_PASSWORD in app.py for real email'})
        else:
            # No email on user record → demo mode
            return jsonify({'success': True, 'demo': True, 'otp': otp,
                            'message': 'No email on file. Demo OTP shown.'})

    # ── Payment OTP: send to customer phone/email ───────────────────────────
    if phone and len(phone) == 10 and phone.isdigit():
        sms_sent = send_sms_otp(phone, otp)
        if sms_sent:
            return jsonify({'success': True, 'demo': False, 'message': f'OTP sent to +91{phone}'})

    # Fallback demo mode
    return jsonify({'success': True, 'demo': True, 'otp': otp,
                    'message': 'Demo OTP (configure email/SMS for production)'})

@app.route('/api/otp/verify', methods=['POST'])
def verify_otp():
    data    = request.get_json()
    entered  = data.get('otp', '').strip()
    purpose  = data.get('purpose', 'login')
    stored   = session.get(f'otp_{purpose}')
    otp_time = session.get(f'otp_{purpose}_time', 0)
    if not stored:
        return jsonify({'success': False, 'message': 'No OTP found. Click Resend.'})
    if time.time() - otp_time > 300:
        return jsonify({'success': False, 'message': 'OTP expired (5 min). Click Resend.'})
    if entered == stored:
        session.pop(f'otp_{purpose}', None)
        session.pop(f'otp_{purpose}_time', None)
        return jsonify({'success': True, 'message': 'OTP verified!'})
    return jsonify({'success': False, 'message': 'Invalid OTP. Try again.'})

if __name__ == '__main__':
    os.makedirs('static/uploads', exist_ok=True)
    os.makedirs('static/images', exist_ok=True)
    from db_setup import init_db
    init_db()
    print("=" * 50)
    print("[*] Supermarket Billing System Running!")
    print("[*] Open: http://127.0.0.1:5000")
    print("[*] Admin: admin / admin123")
    print("=" * 50)
    app.run(debug=True)
