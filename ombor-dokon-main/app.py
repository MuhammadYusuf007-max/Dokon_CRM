# app.py
import os
import secrets
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, abort, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_wtf.csrf import CSRFProtect
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
import csv
from io import StringIO, BytesIO
import pytz

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.config['SECRET_KEY'] = secrets.token_hex(32)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(BASE_DIR, 'ombor.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = UPLOAD_DIR
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

# Session sozlamalari (HTTP uchun)
app.config['SESSION_COOKIE_SECURE'] = False
app.config['SESSION_COOKIE_HTTPONLY'] = True

db = SQLAlchemy(app)
csrf = CSRFProtect(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

TZ = pytz.timezone('Asia/Tashkent')

# ----- MODELLAR -----
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(100), nullable=True)
    price = db.Column(db.Integer, nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    image = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(TZ))

class Sale(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, nullable=False)
    product_name = db.Column(db.String(200), nullable=False)
    qty = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Integer, nullable=False)
    total = db.Column(db.Integer, nullable=False)
    sold_at = db.Column(db.DateTime, default=lambda: datetime.now(TZ))

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# ----- DB yaratish -----
with app.app_context():
    db.create_all()
    if not User.query.filter_by(username='root').first():
        hashed_pw = generate_password_hash('aliakbar19911992', method='scrypt')
        db.session.add(User(username='root', password_hash=hashed_pw))
        db.session.commit()

# ----- KONTEKST -----
def clean_image_path(path):
    if not path: return None
    return os.path.basename(path.replace('\\', '/'))

@app.context_processor
def inject_globals():
    return dict(clean_image_path=clean_image_path)

# ----- ROUTELAR -----
@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated: return redirect(url_for('index'))
    if request.method == "POST":
        user = User.query.filter_by(username=request.form.get("username")).first()
        if user and check_password_hash(user.password_hash, request.form.get("password")):
            login_user(user)
            return redirect(url_for('index'))
        flash("Xato!", "danger")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route("/")
@login_required
def index():
    q = request.args.get("q", "").strip()
    if q:
        products = Product.query.filter((Product.name.ilike(f"%{q}%")) | (Product.category.ilike(f"%{q}%"))).all()
    else:
        products = Product.query.order_by(Product.id.desc()).all()
    
    total_products = Product.query.count()
    total_quantity = db.session.query(db.func.sum(Product.quantity)).scalar() or 0
    total_sales = Sale.query.count()
    total_revenue = db.session.query(db.func.sum(Sale.total)).scalar() or 0
    stats = {'total_products': total_products, 'total_quantity': total_quantity, 'total_sales': total_sales, 'total_revenue': total_revenue}
    
    return render_template("index.html", products=products, q=q, stats=stats)

@app.route("/add", methods=["GET", "POST"])
@login_required
def add():
    if request.method == "POST":
        file = request.files.get("image")
        img_name = None
        if file and file.filename != "":
            img_name = datetime.now(TZ).strftime("%Y%m%d%H%M%S_") + secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], img_name))
        
        p = Product(
            name=request.form.get("name"),
            category=request.form.get("category"),
            price=int(request.form.get("price", 0)),
            quantity=int(request.form.get("quantity", 0)),
            image=img_name
        )
        db.session.add(p)
        db.session.commit()
        return redirect(url_for('index'))
    return render_template("add.html")

@app.route("/edit/<int:id>", methods=["GET", "POST"])
@login_required
def edit(id):
    p = db.get_or_404(Product, id)
    if request.method == "POST":
        p.name = request.form.get("name")
        p.category = request.form.get("category")
        p.price = int(request.form.get("price", 0))
        p.quantity = int(request.form.get("quantity", 0))
        file = request.files.get("image")
        if file and file.filename != "":
            img_name = datetime.now(TZ).strftime("%Y%m%d%H%M%S_") + secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], img_name))
            p.image = img_name
        db.session.commit()
        return redirect(url_for('index'))
    return render_template("edit.html", p=p)

@app.route("/delete/<int:id>", methods=["POST"])
@login_required
def delete(id):
    db.session.delete(db.get_or_404(Product, id))
    db.session.commit()
    return redirect(url_for('index'))

@app.route("/sell/<int:id>", methods=["GET", "POST"])
@login_required
def sell(id):
    p = db.get_or_404(Product, id)
    if request.method == "POST":
        qty = int(request.form.get("qty", 0))
        price = int(request.form.get("unit_price", p.price))
        if qty > 0 and qty <= p.quantity:
            total = qty * price
            p.quantity -= qty
            db.session.add(Sale(product_id=p.id, product_name=p.name, qty=qty, unit_price=price, total=total))
            db.session.commit()
            return redirect(url_for('index'))
    return render_template("sell.html", p=p)

@app.route("/sales")
@login_required
def sales_log():
    rows = Sale.query.order_by(Sale.sold_at.desc()).all()
    grand_total = sum(r.total for r in rows)
    return render_template("sales_log.html", rows=rows, grand_total=grand_total)

@app.route("/export_products_csv")
@login_required
def export_products_csv():
    si = StringIO()
    si.write('\ufeff')
    writer = csv.writer(si)
    writer.writerow(["ID", "Nomi", "Narxi", "Soni"])
    for p in Product.query.all():
        writer.writerow([p.id, p.name, p.price, p.quantity])
    return send_file(BytesIO(si.getvalue().encode('utf-8')), mimetype='text/csv', as_attachment=True, download_name='products.csv')

@app.route("/export_sales_csv")
@login_required
def export_sales_csv():
    si = StringIO()
    si.write('\ufeff')
    writer = csv.writer(si)
    writer.writerow(["ID", "Mahsulot", "Soni", "Narxi", "Umumiy", "Vaqti"])
    for s in Sale.query.order_by(Sale.sold_at.desc()).all():
        writer.writerow([s.id, s.product_name, s.qty, s.unit_price, s.total, s.sold_at.strftime("%Y-%m-%d %H:%M:%S")])
    return send_file(BytesIO(si.getvalue().encode('utf-8')), mimetype='text/csv', as_attachment=True, download_name='sales.csv')

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, debug=False)
