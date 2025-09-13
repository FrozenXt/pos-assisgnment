from flask import Flask, render_template, request, redirect, url_for, session
from models import db, Product, Sale, SaleItem

app = Flask(__name__)
app.config.from_object('config.Config')
db.init_app(app)

@app.route('/')
def index():
    products = Product.query.all()
    return render_template('index.html', products=products)

@app.route('/add_to_cart', methods=['POST'])
def add_to_cart():
    product_id = request.form.get('product_id')
    quantity = int(request.form.get('quantity', 1))
    cart = session.get('cart', {})
    cart[product_id] = cart.get(product_id, 0) + quantity
    session['cart'] = cart
    return redirect(url_for('index'))

@app.route('/checkout', methods=['GET', 'POST'])
def checkout():
    cart = session.get('cart', {})
    items = []
    subtotal = 0
    for pid, qty in cart.items():
        product = Product.query.get(int(pid))
        total = float(product.price) * qty
        subtotal += total
        items.append({'product': product, 'quantity': qty, 'subtotal': total})
    tax = subtotal * 0.1
    total_amount = subtotal + tax
    return render_template('checkout.html', items=items, subtotal=subtotal, tax=tax, total=total_amount)
