import sqlite3, random
from werkzeug.security import generate_password_hash
from datetime import datetime, timedelta

def get_db():
    db = sqlite3.connect('database.db')
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db

def init_db():
    db = get_db()
    db.executescript('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT DEFAULT 'cashier' CHECK(role IN ('admin','cashier')),
        full_name TEXT NOT NULL,
        email TEXT, phone TEXT,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS customers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        phone TEXT UNIQUE NOT NULL,
        email TEXT, address TEXT,
        loyalty_points INTEGER DEFAULT 0,
        total_purchases REAL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL,
        description TEXT,
        icon TEXT DEFAULT 'fa-tag'
    );
    CREATE TABLE IF NOT EXISTS suppliers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, contact_person TEXT,
        phone TEXT, email TEXT, address TEXT,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        barcode TEXT UNIQUE,
        category_id INTEGER, supplier_id INTEGER,
        price REAL NOT NULL, cost_price REAL DEFAULT 0,
        stock INTEGER DEFAULT 0, min_stock INTEGER DEFAULT 10,
        unit TEXT DEFAULT 'pcs', image TEXT,
        expiry_date DATE, description TEXT,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (category_id) REFERENCES categories(id),
        FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
    );
    CREATE TABLE IF NOT EXISTS bills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_number TEXT UNIQUE NOT NULL,
        user_id INTEGER NOT NULL, customer_id INTEGER,
        subtotal REAL NOT NULL,
        discount_amount REAL DEFAULT 0, discount_code TEXT,
        tax_rate REAL DEFAULT 18.0, tax_amount REAL DEFAULT 0,
        total_amount REAL NOT NULL,
        payment_method TEXT DEFAULT 'cash',
        payment_status TEXT DEFAULT 'completed',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id),
        FOREIGN KEY (customer_id) REFERENCES customers(id)
    );
    CREATE TABLE IF NOT EXISTS bill_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL, unit_price REAL NOT NULL,
        discount REAL DEFAULT 0, total REAL NOT NULL,
        FOREIGN KEY (bill_id) REFERENCES bills(id) ON DELETE CASCADE,
        FOREIGN KEY (product_id) REFERENCES products(id)
    );
    CREATE TABLE IF NOT EXISTS discounts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL, description TEXT,
        discount_percent REAL NOT NULL,
        min_purchase REAL DEFAULT 0, max_discount REAL DEFAULT 500,
        valid_from DATE, valid_to DATE,
        usage_limit INTEGER DEFAULT 100, times_used INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL, message TEXT NOT NULL,
        type TEXT DEFAULT 'info',
        is_read INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS customer_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER REFERENCES customers(id),
            customer_name TEXT DEFAULT 'Walk-in',
            status TEXT DEFAULT 'pending' CHECK(status IN ('pending','processing','completed','cancelled')),
            note TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS customer_order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL REFERENCES customer_orders(id) ON DELETE CASCADE,
            product_id INTEGER NOT NULL REFERENCES products(id),
            quantity INTEGER NOT NULL DEFAULT 1,
            unit_price REAL NOT NULL
        )''')
    db.commit()
    _seed(db)
    db.close()

def _seed(db):
    if db.execute("SELECT id FROM users WHERE username='admin'").fetchone():
        return  # already seeded

    # Users
    db.execute("INSERT INTO users (username,password,full_name,email,role) VALUES (?,?,?,?,?)",
        ('admin', generate_password_hash('admin123'), 'Admin User', 'admin@supermart.com', 'admin'))
    db.execute("INSERT INTO users (username,password,full_name,email,role) VALUES (?,?,?,?,?)",
        ('cashier1', generate_password_hash('cash123'), 'Rahul Sharma', 'rahul@supermart.com', 'cashier'))
    db.execute("INSERT INTO users (username,password,full_name,email,role) VALUES (?,?,?,?,?)",
        ('cashier2', generate_password_hash('cash123'), 'Priya Patel', 'priya@supermart.com', 'cashier'))

    # Categories
    for c in [('Dairy & Eggs','Milk, butter, cheese','fa-cheese'),
               ('Fruits & Vegetables','Fresh produce','fa-apple-alt'),
               ('Snacks & Beverages','Chips, juices, sodas','fa-cookie-bite'),
               ('Grains & Cereals','Rice, wheat, oats','fa-seedling'),
               ('Personal Care','Soap, shampoo, toothpaste','fa-pump-soap'),
               ('Cleaning Supplies','Detergents, cleaners','fa-spray-can'),
               ('Frozen Foods','Ice cream, frozen meals','fa-snowflake'),
               ('Bakery','Bread, cakes, pastries','fa-bread-slice')]:
        db.execute("INSERT OR IGNORE INTO categories (name,description,icon) VALUES (?,?,?)", c)

    # Suppliers
    for s in [('Amul Dairy','Ramesh Kumar','9876543210','amul@supply.com','Anand, Gujarat'),
               ('Fresh Farms Co.','Suresh Patel','9123456789','fresh@farm.com','Pune, MH'),
               ('Haldirams Pvt Ltd','Anil Gupta','9234567890','haldi@snack.com','Nagpur'),
               ('Metro Wholesale','Vijay Singh','9345678901','metro@whole.com','Mumbai')]:
        db.execute("INSERT OR IGNORE INTO suppliers (name,contact_person,phone,email,address) VALUES (?,?,?,?,?)", s)

    db.commit()
    cats = {r['name']: r['id'] for r in db.execute('SELECT * FROM categories').fetchall()}
    sids = [r['id'] for r in db.execute('SELECT id FROM suppliers').fetchall()]
    exp = lambda d: (datetime.now()+timedelta(days=d)).strftime('%Y-%m-%d')

    # Products (name, barcode, cat, price, cost, stock, min, unit, shelf_days)
    products = [
        ('Amul Full Cream Milk 1L','8901030111234','Dairy & Eggs',62,45,80,15,'litre',30),
        ('Amul Butter 500g','8901030222345','Dairy & Eggs',245,180,50,10,'pcs',90),
        ('Farm Fresh Eggs (12pcs)','8901030333456','Dairy & Eggs',89,65,120,20,'dozen',15),
        ('Amul Paneer 200g','8901030444567','Dairy & Eggs',75,55,60,10,'pcs',20),
        ('Fresh Tomatoes 1kg','8901040111234','Fruits & Vegetables',35,20,200,30,'kg',5),
        ('Onions 1kg','8901040222345','Fruits & Vegetables',28,15,250,30,'kg',10),
        ('Bananas 1 dozen','8901040333456','Fruits & Vegetables',45,30,150,20,'dozen',7),
        ('Royal Gala Apples 1kg','8901040444567','Fruits & Vegetables',120,90,100,15,'kg',14),
        ("Lays Classic Chips 26g",'8901060111234','Snacks & Beverages',20,14,300,50,'pcs',180),
        ('Kurkure Masala 90g','8901060222345','Snacks & Beverages',20,14,250,40,'pcs',180),
        ('Coca Cola 750ml','8901060333456','Snacks & Beverages',40,28,180,30,'bottle',180),
        ('Tropicana Orange 1L','8901060444567','Snacks & Beverages',99,75,8,20,'litre',60),
        ('Basmati Rice 5kg','8901070111234','Grains & Cereals',399,300,80,10,'bag',365),
        ('Wheat Flour 10kg','8901070222345','Grains & Cereals',350,270,70,10,'bag',365),
        ('Maggi Noodles 70g','8901070333456','Grains & Cereals',14,10,500,80,'pcs',180),
        ('Surf Excel 1kg','8901080111234','Cleaning Supplies',199,140,90,15,'pcs',730),
        ('Colgate Toothpaste 200g','8901080222345','Personal Care',79,55,150,20,'pcs',730),
        ('Dove Soap 100g','8901080333456','Personal Care',55,38,200,30,'pcs',730),
        ('Modern Bread Loaf','8901090111234','Bakery',45,30,40,10,'pcs',5),
        ('Britannia Cake','8901090222345','Bakery',35,24,4,15,'pcs',30),
    ]
    for name,barcode,cat,price,cost,stock,minst,unit,shelf in products:
        db.execute('''INSERT OR IGNORE INTO products
            (name,barcode,category_id,supplier_id,price,cost_price,stock,min_stock,unit,expiry_date)
            VALUES (?,?,?,?,?,?,?,?,?,?)''',
            (name, barcode, cats.get(cat), random.choice(sids), price, cost, stock, minst, unit, exp(shelf)))

    # Discounts
    for d in [('SAVE10','Save 10% on ₹500+',10,500,200,'2026-01-01','2026-12-31'),
               ('FLAT50','Flat 15% off on ₹300+',15,300,50,'2026-01-01','2026-12-31'),
               ('EXPO20','Expo Special 20% off ₹1000+',20,1000,500,'2026-01-01','2026-12-31'),
               ('WELCOME5','New customer 5% off',5,0,100,'2026-01-01','2026-12-31')]:
        db.execute("INSERT OR IGNORE INTO discounts (code,description,discount_percent,min_purchase,max_discount,valid_from,valid_to) VALUES (?,?,?,?,?,?,?)", d)

    # Customers
    for c in [('Arjun Mehta','9001002001','arjun@email.com','Mumbai',250,2800.0),
               ('Sneha Reddy','9001002002','sneha@email.com','Pune',180,1950.0),
               ('Vikram Nair','9001002003','vikram@email.com','Bangalore',420,4300.0),
               ('Kavya Iyer','9001002004','kavya@email.com','Chennai',90,920.0)]:
        db.execute("INSERT OR IGNORE INTO customers (name,phone,email,address,loyalty_points,total_purchases) VALUES (?,?,?,?,?,?)", c)

    # Notifications
    db.execute("INSERT INTO notifications (title,message,type) VALUES (?,?,?)",
        ('System Ready','Supermarket Billing System initialized!','success'))
    db.execute("INSERT INTO notifications (title,message,type) VALUES (?,?,?)",
        ('Demo Tip','Use coupon EXPO20 for 20% off demo','info'))

    db.commit()
    print("[OK] Seed data loaded!")

if __name__ == '__main__':
    init_db()
    print("[OK] Database ready! Login: admin / admin123")
