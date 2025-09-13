from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from werkzeug.security import check_password_hash, generate_password_hash
import mysql.connector
from datetime import datetime, date
import os
from functools import wraps

app = Flask(__name__)
app.secret_key = '505a16eecd5bbccf45ba1cbd01ebe8ad'

# Database configuration
DB_CONFIG = {
    'host': 'localhost',
    'user': 'root',
    'password': '',  # Default XAMPP password is empty
    'database': 'pos_system'
}

def get_db_connection():
    """Get database connection"""
    return mysql.connector.connect(**DB_CONFIG)

def login_required(f):
    """Decorator to require login"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    """Decorator to require admin role"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session or session.get('role') != 'admin':
            flash('Admin access required')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE username = %s AND is_active = TRUE", (username,))
        user = cursor.fetchone()
        conn.close()
        
        if user and check_password_hash(user['password_hash'], password):
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            session['full_name'] = user['full_name']
            flash('Login successful')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully')
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get today's sales
    cursor.execute("""
        SELECT COUNT(*) as total_sales, COALESCE(SUM(total_amount), 0) as total_revenue
        FROM sales WHERE DATE(sale_date) = %s AND status = 'completed'
    """, (date.today(),))
    today_stats = cursor.fetchone()
    
    # Get low stock items
    cursor.execute("""
        SELECT name, stock_quantity, min_stock_level 
        FROM products 
        WHERE stock_quantity <= min_stock_level AND is_active = TRUE
        ORDER BY stock_quantity ASC
        LIMIT 5
    """)
    low_stock = cursor.fetchall()
    
    # Get recent sales
    cursor.execute("""
        SELECT s.sale_number, s.total_amount, s.sale_date, u.full_name
        FROM sales s 
        JOIN users u ON s.user_id = u.id
        WHERE s.status = 'completed'
        ORDER BY s.sale_date DESC 
        LIMIT 5
    """)
    recent_sales = cursor.fetchall()
    
    conn.close()
    
    return render_template('dashboard.html', 
                         today_stats=today_stats,
                         low_stock=low_stock,
                         recent_sales=recent_sales)

@app.route('/pos')
@login_required
def pos():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM products WHERE is_active = TRUE ORDER BY name")
    products = cursor.fetchall()
    conn.close()
    
    return render_template('pos.html', products=products)

@app.route('/products')
@login_required
def products():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM products WHERE is_active = TRUE ORDER BY name")
    products = cursor.fetchall()
    conn.close()
    
    return render_template('products.html', products=products)

@app.route('/add_product', methods=['GET', 'POST'])
@admin_required
def add_product():
    if request.method == 'POST':
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                INSERT INTO products (name, barcode, price, cost_price, stock_quantity, category, description)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (
                request.form['name'],
                request.form['barcode'] or None,
                float(request.form['price']),
                float(request.form['cost_price'] or 0),
                int(request.form['stock_quantity'] or 0),
                request.form['category'] or None,
                request.form['description'] or None
            ))
            conn.commit()
            flash('Product added successfully')
            return redirect(url_for('products'))
        except Exception as e:
            flash(f'Error adding product: {str(e)}')
        finally:
            conn.close()
    
    return render_template('add_product.html')

@app.route('/api/search_product')
@login_required
def search_product():
    query = request.args.get('q', '')
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    cursor.execute("""
        SELECT id, name, price, stock_quantity, barcode
        FROM products 
        WHERE (name LIKE %s OR barcode = %s) AND is_active = TRUE
        LIMIT 10
    """, (f'%{query}%', query))
    
    products = cursor.fetchall()
    conn.close()
    
    return jsonify(products)

@app.route('/api/process_sale', methods=['POST'])
@login_required
def process_sale():
    try:
        data = request.json
        items = data['items']
        payment_method = data['payment_method']
        
        if not items:
            return jsonify({'error': 'No items in cart'}), 400
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Generate sale number
        sale_number = f"SALE{datetime.now().strftime('%Y%m%d%H%M%S')}"
        
        # Calculate total
        total_amount = sum(item['quantity'] * item['price'] for item in items)
        
        # Insert sale
        cursor.execute("""
            INSERT INTO sales (sale_number, user_id, total_amount, payment_method)
            VALUES (%s, %s, %s, %s)
        """, (sale_number, session['user_id'], total_amount, payment_method))
        
        sale_id = cursor.lastrowid
        
        # Insert sale items and update stock
        for item in items:
            cursor.execute("""
                INSERT INTO sale_items (sale_id, product_id, quantity, unit_price, total_price)
                VALUES (%s, %s, %s, %s, %s)
            """, (sale_id, item['product_id'], item['quantity'], item['price'], 
                  item['quantity'] * item['price']))
            
            # Update stock
            cursor.execute("""
                UPDATE products 
                SET stock_quantity = stock_quantity - %s 
                WHERE id = %s
            """, (item['quantity'], item['product_id']))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True,
            'sale_number': sale_number,
            'total': total_amount
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/reports')
@admin_required
def reports():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Daily sales
    cursor.execute("""
        SELECT DATE(sale_date) as date, COUNT(*) as transactions, SUM(total_amount) as revenue
        FROM sales 
        WHERE status = 'completed' AND sale_date >= DATE_SUB(NOW(), INTERVAL 7 DAY)
        GROUP BY DATE(sale_date)
        ORDER BY date DESC
    """)
    daily_sales = cursor.fetchall()
    
    # Top products
    cursor.execute("""
        SELECT p.name, SUM(si.quantity) as total_sold, SUM(si.total_price) as revenue
        FROM sale_items si
        JOIN products p ON si.product_id = p.id
        JOIN sales s ON si.sale_id = s.id
        WHERE s.status = 'completed' AND s.sale_date >= DATE_SUB(NOW(), INTERVAL 30 DAY)
        GROUP BY p.id, p.name
        ORDER BY total_sold DESC
        LIMIT 10
    """)
    top_products = cursor.fetchall()
    
    conn.close()
    
    return render_template('reports.html', 
                         daily_sales=daily_sales,
                         top_products=top_products)

if __name__ == '__main__':
    app.run(debug=True)