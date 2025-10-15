from flask import Flask, render_template, request, session, redirect, url_for, flash, make_response, jsonify
import pymysql, os, time
from datetime import datetime, date
from functools import wraps
from werkzeug.utils import secure_filename
from shapely.geometry import Polygon
import re
import base64
import pytz
from mobile_app import mobile_bp
# from de_api import db_bp
# import new helpers from config.py
from config import get_db_connection, get_config_class
import os
import logging
# Decide environment: prefer FLASK_ENV, fall back to APP_ENV, default to 'development'
_env = os.getenv('FLASK_ENV') or os.getenv('APP_ENV') or 'development'

# Single app creation
app = Flask(__name__)

# Load appropriate config class (DevelopmentConfig / ProductionConfig)
app.config.from_object(get_config_class(_env))

# Validate required production settings
if _env.lower() in ('production', 'prod') and not app.config.get("SECRET_KEY"):
    raise RuntimeError("FLASK_SECRET_KEY is not set — will not start in production")

# Register blueprints and other settings
app.register_blueprint(mobile_bp)
# app.register_blueprint(db_bp)
# Upload folder from config (fallback to static/images for compatibility)
app.config['UPLOAD_FOLDER'] = app.config.get('UPLOAD_FOLDER', 'static/images')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Configurations
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}  # Allowed image extensions

# if not app.config.get("SECRET_KEY"):
#     raise RuntimeError("FLASK_SECRET_KEY is not set — will not start in production")

# app = Flask(__name__)
# app.register_blueprint(mobile_bp)
# app.secret_key = "secret_k$y"
# app.config['UPLOAD_FOLDER'] = 'static/images'
# # Configurations
# ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}  # Allowed image extensions
# Create logs directory if it doesn't exist
log_dir = 'logs'
os.makedirs(log_dir, exist_ok=True)
today_str = datetime.now().strftime('%Y-%m-%d')
log_file = os.path.join(log_dir, f'{today_str}-data.log')
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)  
console_handler = logging.StreamHandler()
console_formatter = logging.Formatter('[%(asctime)s] %(levelname)s in %(module)s: %(message)s')
console_handler.setFormatter(console_formatter)
file_handler = logging.FileHandler(log_file)
file_formatter = logging.Formatter('[%(asctime)s] %(levelname)s in %(module)s: %(message)s')
file_handler.setFormatter(file_formatter)

# Add handlers if not already added
if not logger.handlers:
    logger.addHandler(console_handler)
    logger.addHandler(file_handler)
    
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'laundryname' not in session:
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'laundryname' in session:
        logger.info(f"User '{session.get('login_session')}' already logged in, redirecting to dashboard.")
        return redirect(url_for('dashboard'))

    error = None

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        ltype = request.form['ltype']  # 'admin' or 'manager'
        logger.debug(f"Login attempt for user: {username}, type: {ltype}")

        try:
            conn = get_db_connection()
            cursor = conn.cursor()  # To return results as dict
            logger.debug("Database connection established.")

            if ltype == 'admin':
                cursor.execute("SELECT * FROM admin WHERE username=%s AND password=%s", (username, password))
            else:
                cursor.execute("SELECT * FROM tbl_manager WHERE username=%s AND password=%s", (username, password))

            user = cursor.fetchone()

            if user:
                logger.info(f"User '{username}' authenticated successfully as '{ltype}'.")
                session['laundryname'] = user['name']
                session['login_session'] = username
                session['ltype'] = ltype

                if ltype == 'manager':
                    cursor.execute("SELECT zone_id FROM tbl_manager WHERE username=%s", (username,))
                    zone = cursor.fetchone()
                    if zone:
                        session['zone_id'] = zone['zone_id']
                        logger.info(f"Manager '{username}' assigned to zone_id: {zone['zone_id']}")
                        cursor.close()
                        conn.close()
                        return redirect(url_for('manager_dashboard'))
                    else:
                        error = "Zone ID not found for this manager."
                        logger.warning(f"Manager '{username}' login failed: Zone ID not found.")
                        cursor.close()
                        conn.close()
                        return render_template("login.html", error=error, current_year=datetime.now().year)

                cursor.close()
                conn.close()
                logger.info(f"Redirecting admin '{username}' to dashboard.")
                return redirect(url_for('dashboard'))

            else:
                error = "Invalid username or password!"
                logger.warning(f"Failed login attempt for user '{username}'. Invalid credentials.")
                cursor.close()
                conn.close()

        except Exception as e:
            logger.error(f"Error during login for user '{username}': {e}", exc_info=True)
            error = "An error occurred. Please try again later."

    return render_template("login.html", error=error, current_year=datetime.now().year)

def get_profile_image(username, ltype):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        if ltype == 'admin':
            cursor.execute("SELECT profileimg FROM admin WHERE username=%s", (username,))
        else:
            cursor.execute("SELECT profileimg FROM tbl_manager WHERE username=%s", (username,))

        row = cursor.fetchone()
        cursor.close()
        conn.close()

        if row and row['profileimg']:
            img_data = row['profileimg']
            return "data:image/png;base64," + base64.b64encode(img_data).decode('utf-8')
        else:
            return "/static/default_profile.png"
    except Exception as e:
        print("Profile image error:", e)
        return "/static/default_profile.png"
 
@app.context_processor
def inject_user_profile_image():
    if 'login_session' in session and 'ltype' in session:
        profile_img = get_profile_image(session['login_session'], session['ltype'])
    else:
        profile_img = "/static/default_profile.png"
    return dict(profile_img=profile_img, laundryname=session.get('laundryname'))

# Logout
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    logger.info(f"User '{session.get('login_session')}' accessed the dashboard.")

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        logger.debug("Database connection established for dashboard data.")

        # Basic Counts
        def get_count(table):
            cursor.execute(f"SELECT COUNT(*) AS total FROM {table}")
            total = cursor.fetchone()['total']
            logger.debug(f"Count for table '{table}': {total}")
            return total

        counts = {
            'zones': get_count('zones'),
            'categories': get_count('tbl_category'),
            'coupons': get_count('tbl_scoupon'),
            'codes': get_count('tbl_code'),
            'vehicles': get_count('tbl_vehicle'),
            'riders': get_count('tbl_rider'),
            'users': get_count('tbl_user'),
            'payments': get_count('tbl_payment_list'),
        }

        # Order Statuses
        cursor.execute("""
            SELECT
                SUM(status = 'Pending') AS pending,
                SUM(status = 'Processing') AS processing,
                SUM(status = 'Completed') AS completed,
                SUM(status = 'Cancelled') AS canceled,
                SUM(status = 'On Route') AS onroute
            FROM (
                SELECT o_status AS status FROM tbl_order
                UNION ALL
                SELECT status FROM tbl_packer_mover
                UNION ALL
                SELECT status FROM tbl_parcel
            ) AS combined
        """)
        statuses = cursor.fetchone()
        logger.debug(f"Order statuses fetched: {statuses}")

        # Sales
        def get_sales(query):
            cursor.execute(query)
            total_sale = cursor.fetchone()['total_sale'] or 0.0
            logger.debug(f"Sales query executed: {query}, result: {total_sale}")
            return total_sale

        order_sales = get_sales("SELECT SUM(o_total) AS total_sale FROM tbl_order WHERE o_status = 'Completed'")
        logistics_sales = get_sales("SELECT SUM(total) AS total_sale FROM tbl_packer_mover WHERE status = 'Completed'")
        parcel_sales = get_sales("SELECT SUM(total) AS total_sale FROM tbl_parcel WHERE status = 'Completed'")
        total_sales = round(order_sales + logistics_sales + parcel_sales, 2)
        logger.info(f"Total sales calculated: {total_sales}")

        # Earnings
        def get_earning(query):
            cursor.execute(query)
            commission = cursor.fetchone()['commission'] or 0.0
            logger.debug(f"Earnings query executed: {query}, result: {commission}")
            return commission

        order_commission = get_earning("SELECT SUM(o_total * dcommission / 100) AS commission FROM tbl_order WHERE o_status = 'Completed'")
        logistics_commission = get_earning("SELECT SUM(total * dcommission / 100) AS commission FROM tbl_packer_mover WHERE status = 'Completed'")
        parcel_commission = get_earning("SELECT SUM(total * dcommission / 100) AS commission FROM tbl_parcel WHERE status = 'Completed'")
        total_earnings = round(order_commission + logistics_commission + parcel_commission, 2)
        logger.info(f"Total earnings calculated: {total_earnings}")

        cursor.execute("SELECT currency FROM tbl_setting LIMIT 1")
        currency = cursor.fetchone().get('currency', '₹')
        logger.debug(f"Currency fetched: {currency}")

    except Exception as e:
        logger.error(f"Error fetching dashboard data: {e}", exc_info=True)
        cursor.close()
        conn.close()
        return "An error occurred while loading the dashboard.", 500

    finally:
        cursor.close()
        conn.close()
        logger.debug("Database connection closed after dashboard data retrieval.")

    dashboard_sections = [
        # Dashboard sections as before
    ]

    logger.info(f"Dashboard sections prepared for user '{session.get('login_session')}'.")
    return render_template('dashboard_old.html', dashboard_sections=dashboard_sections)

# Helper: Get Orders by Status
def get_order_status(status):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as total FROM tbl_order WHERE o_status = %s", (status,))
    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page
    cursor.execute("SELECT id, o_status, dzone FROM tbl_order WHERE o_status = %s LIMIT %s OFFSET %s", (status, per_page, offset))
    orders = cursor.fetchall()
    for i, order in enumerate(orders, start=offset + 1):
        order["sr_no"] = i
        order["status"] = status
    cursor.close()
    conn.close()
    return orders, page, total_pages

# Order routes
@app.route("/pending-order")
def pending_orders():
    orders, page, total_pages = get_order_status('Pending')
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/process-order")
def process_orders():
    orders, page, total_pages = get_order_status('Processing')
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/onroute-order")
def onroute_orders():
    orders, page, total_pages = get_order_status('On Route')
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/completed-order")
def completed_orders():
    orders, page, total_pages = get_order_status('Completed')
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/cancel-order")
def cancel_orders():
    orders, page, total_pages = get_order_status('Cancelled')
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

# preview
@app.route('/order-preview/<int:order_id>')
def order_preview(order_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get order details
    cursor.execute("SELECT * FROM tbl_order WHERE id = %s", (order_id,))
    order = cursor.fetchone()

    if not order:
        return "Order not found", 404

    # Get user details
    cursor.execute("SELECT name FROM tbl_user WHERE id = %s", (order['uid'],))
    user = cursor.fetchone()

    conn.close()

    return render_template("partials/order_preview.html", order=order, user=user)

# Helper: Get packer and movers order by Status
def get_packer_movers_order_status(status):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as total FROM tbl_packer_mover WHERE status = %s", (status,))
    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page
    cursor.execute("SELECT id, status, dzone FROM tbl_packer_mover WHERE status = %s LIMIT %s OFFSET %s", (status, per_page, offset))
    orders = cursor.fetchall()
    for i, order in enumerate(orders, start=offset + 1):
        order["sr_no"] = i
        order["status"] = status
    cursor.close()
    conn.close()
    return orders, page, total_pages

# packer_mover oder routes
@app.route("/pending-packer-movers")
def pending_packer_movers():
    orders, page, total_pages = get_packer_movers_order_status('Pending')
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/process-packer-movers")
def process_packer_movers():
    orders, page, total_pages = get_packer_movers_order_status('Processing')
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/onroute-packer-movers")
def onroute_packer_movers():
    orders, page, total_pages = get_packer_movers_order_status('On Route')
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/completed-packer-movers")
def completed_packer_movers():
    orders, page, total_pages = get_packer_movers_order_status('Completed')
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/cancel-packer-movers")
def cancel_packer_movers():
    orders, page, total_pages = get_packer_movers_order_status('Cancelled')
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

# Helper: Get parcel order by Status
def get_parcel_order_status(status):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as total FROM tbl_parcel WHERE status = %s", (status,))
    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page
    cursor.execute("SELECT id, status, dzone FROM tbl_parcel WHERE status = %s LIMIT %s OFFSET %s", (status, per_page, offset))
    orders = cursor.fetchall()
    for i, order in enumerate(orders, start=offset + 1):
        order["sr_no"] = i
        order["status"] = status
    cursor.close()
    conn.close()
    return orders, page, total_pages

# parcel oder routes
@app.route("/pending-parcel")
def pending_parcel():
    orders, page, total_pages = get_packer_movers_order_status('Pending')
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/process-parcel")
def process_parcel():
    orders, page, total_pages = get_packer_movers_order_status('Processing')
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/onroute-parcel")
def onroute_parcel():
    orders, page, total_pages = get_packer_movers_order_status('On Route')
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/completed-parcel")
def completed_parcel():
    orders, page, total_pages = get_packer_movers_order_status('Completed')
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/cancel-parcel")
def cancel_parcel():
    orders, page, total_pages = get_packer_movers_order_status('Cancelled')
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

# Configurations
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}  # Allowed image extensions

# Helper function to check if the file type is allowed
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

import base64

@app.route('/add-category', methods=['GET', 'POST'])
def add_category():
    if request.method == 'POST':
        name = request.form.get('category_name')
        status = int(request.form.get('category_status', '0'))
        file = request.files.get('category_file')

        if not name:
            flash('Category name is required.', 'danger')
            return render_template('add_category.html')

        if file and allowed_file(file.filename):
            # Read the file as binary data
            file_data = file.read()
        else:
            file_data = None

        # Save the binary data (BLOB) and other category data to the database
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO tbl_category (cat_name, cat_status, cat_img) VALUES (%s, %s, %s)",
            (name, status, file_data)  # Store binary data in 'cat_img'
        )
        conn.commit()
        cursor.close()
        conn.close()

        flash('Your category was added successfully!', 'success')
        return redirect(url_for('list_categories'))

    return render_template('add_category.html')


@app.route('/list-category')
def list_categories():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM tbl_category")
    categories = cursor.fetchall()

    cursor.close()
    conn.close()

    # Convert BLOB data to base64 for embedding in HTML
    for cat in categories:
        if cat['cat_img']:  # Check if image data exists
            cat['cat_img'] = base64.b64encode(cat['cat_img']).decode('utf-8')  # Convert to base64 string

    return render_template('list_category.html', categories=categories)


# Edit category
@app.route('/edit-category/<int:id>', methods=['GET', 'POST'])
def edit_category(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_category WHERE id = %s", (id,))
    category = cursor.fetchone()
    if not category:
        flash('Category not found!', 'danger')
        return redirect(url_for('list_categories'))

    if request.method == 'POST':
        name = request.form.get('category_name')
        status = int(request.form.get('category_status', '0'))
        file = request.files.get('cat_img')
        if file and file.filename:
            filename = secure_filename(file.filename)
            new_filename = f"{int(time.time())}_{filename}"
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], new_filename)
            file.save(file_path)
            db_img_path = f"images/category/{new_filename}"
        else:
            db_img_path = category['cat_img']
        cursor.execute("UPDATE tbl_category SET cat_name=%s, cat_status=%s, cat_img=%s WHERE id=%s", (name, status, db_img_path, id))
        conn.commit()
        flash("Category updated successfully!", "success")
        return redirect(url_for('list_categories'))

    cursor.close()
    conn.close()
    return render_template('edit-category.html', category=category)

# Add Packer Category
@app.route('/add-packer-category', methods=['GET', 'POST'])
def add_packer_category():
    if request.method == 'POST':
        name = request.form.get('category_name')
        status = int(request.form.get('category_status', '0'))  # Ensure the status is correctly captured
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("INSERT INTO tbl_pcat (title, status) VALUES (%s, %s)", (name, status))
        conn.commit()
        cursor.close()
        conn.close()
        flash('Your category was added successfully!', 'success')
        return redirect(url_for('list_packer_categories'))
    
    return render_template('packer_mover_category.html')

# list packer category
# List Packer Categories
@app.route('/list-packer-category')
def list_packer_categories():
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get total number of categories
    cursor.execute("SELECT COUNT(*) as total FROM tbl_pcat")
    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page

    cursor.execute("SELECT * FROM tbl_pcat LIMIT %s OFFSET %s", (per_page, offset))
    list_categories = cursor.fetchall()

    # Add a serial number for display
    for i, cat in enumerate(list_categories, start=offset + 1):
        cat["sr_no"] = i
    
    cursor.close()
    conn.close()

    return render_template('list_packer_category.html', list_categories=list_categories, page=page, total_pages=total_pages)

# edit packer catergory 
@app.route('/edit-packer-category/<int:id>', methods=['GET', 'POST'])
def edit_packer_category(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_pcat WHERE id = %s", (id,))
    category = cursor.fetchone()
    if not category:
        flash('Category not found!', 'danger')
        return redirect(url_for('list_packer_categories'))

    if request.method == 'POST':
        name = request.form.get('title')
        status = int(request.form.get('category_status', '0'))
        cursor.execute("UPDATE tbl_pcat SET title=%s, status=%s WHERE id=%s", (name, status, id))
        conn.commit()
        flash("Category updated successfully!", "success")
        return redirect(url_for('list_packer_categories'))

    cursor.close()
    conn.close()
    return render_template('edit-packer-category.html', category=category)



@app.route('/add-sub-category', methods=['GET', 'POST'])
def add_sub_category():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        # Get the form data
        cat_id = request.form['cat_id']
        sub_category_name = request.form.get('sub_category_name')
        sub_category_status = int(request.form.get('status', '0'))

        # Insert the new subcategory into the database
        cursor.execute("""
            INSERT INTO tbl_subcat (title, status, cat_id)
            VALUES (%s, %s, %s)""", (sub_category_name, sub_category_status, cat_id))
        conn.commit()
        flash('Sub Category added successfully', 'success')

        return redirect(url_for('list_sub_categories'))

    # Get categories for the dropdown list
    cursor.execute("SELECT * FROM tbl_pcat")
    categories = cursor.fetchall()
    
    return render_template('add_sub_categrory.html', categories=categories)

@app.route('/list-sub-category')
def list_sub_categories():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT tbl_subcat.id, tbl_subcat.title, tbl_subcat.status, tbl_pcat.title AS category_name
        FROM tbl_subcat
        JOIN tbl_pcat ON tbl_subcat.cat_id = tbl_pcat.id
    """)
    sub_categories = cursor.fetchall()
    return render_template('list-sub-category.html', sub_categories=sub_categories)

@app.route('/edit-sub-category/<int:id>', methods=['GET', 'POST'])
def edit_sub_category(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_subcat WHERE id = %s", (id,))
    category = cursor.fetchone()
    if not category:
        flash('Category not found!', 'danger')
        return redirect(url_for('list_sub_categories'))

    if request.method == 'POST':
        cat_id = request.form['cat_id']
        sub_category_name = request.form.get('sub_category_name')
        sub_category_status = int(request.form.get('status', '0'))
        cursor.execute("UPDATE tbl_subcat SET cat_id= %s, title=%s, status=%s WHERE id=%s", (cat_id, sub_category_name, sub_category_status, id))
        conn.commit()
        flash("Category updated successfully!", "success")
        return redirect(url_for('list_sub_categories'))
    # Get categories for the dropdown list
    cursor.execute("SELECT * FROM tbl_pcat")
    category = cursor.fetchall()
    
    return render_template('edit-sub-category.html', category=category)

def get_subcat(cat_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_subcat WHERE cat_id=%s", cat_id)
    sub_categories = cursor.fetchall()

    return sub_categories

# def get_cat():
#     conn = get_db_connection()
#     cursor = conn.cursor()
#     cursor.execute("SELECT * FROM tbl_pcat")
#     categories = cursor.fetchall()

    return categories
def get_cat():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, title FROM tbl_pcat")
    categories = cursor.fetchall()
    cursor.close()
    conn.close()
    return categories

def get_subcat(cat_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, title FROM tbl_subcat WHERE cat_id = %s", (cat_id,))
    sub_categories = cursor.fetchall()
    cursor.close()
    conn.close()
    return sub_categories

# Add Product Route
@app.route('/add-product', methods=['GET', 'POST'])
def add_product():
    conn = get_db_connection()
    cursor = conn.cursor()

    categories = get_cat()  # e.g., returns [(1, "Electronics"), (2, "Books")]
    sub_categories = []
    selected_cat_id = None
    selected_status = 0  # Default value for status (Unpublish)

    if request.method == 'POST':
        cat_id = request.form.get('cat_id')
        selected_cat_id = cat_id  # for repopulating dropdown

        # If only category selected (to refresh subcategory)
        if not request.form.get('product_name'):
            cursor.execute("SELECT id, title FROM tbl_subcat WHERE cat_id = %s", (cat_id,))
            sub_categories = cursor.fetchall()
            return render_template('add-product.html', categories=categories,
                                   sub_categories=sub_categories, selected_cat_id=int(cat_id),
                                   selected_status=selected_status)

        # Final form submission
        sub_cat_id = request.form.get('sub_cat_id')
        product_name = request.form.get('product_name')
        product_price = request.form.get('product_price')
        status = int(request.form.get('status', '0'))  # Ensure 'status' is fetched as integer
        selected_status = status  # Keep the selected status value

        cursor.execute("INSERT INTO tbl_product (cat_id, subcat_id, title, price, status) VALUES (%s, %s, %s, %s, %s)",
                       (cat_id, sub_cat_id, product_name, product_price, status))
        conn.commit()
        conn.close()
        flash("Product added successfully", "success")
        return redirect(url_for('list_product'))

    return render_template('add-product.html', categories=categories, sub_categories=[], selected_cat_id=None, selected_status=selected_status)

# List categories
@app.route('/list-product')
def list_product():
    conn = get_db_connection()
    cursor = conn.cursor()
    display_details = []
    cursor.execute("SELECT * FROM tbl_product")
    products = cursor.fetchall()

    # Fetch categories and subcategories
    for product in products:
        cat_id = product.get('cat_id')
        cursor.execute("SELECT title FROM tbl_pcat WHERE id=%s", (cat_id,))
        cat = cursor.fetchone()
        cat_title = cat.get('title') if cat else ""

        subcat_id = product.get('subcat_id')
        cursor.execute("SELECT title FROM tbl_subcat WHERE id=%s", (subcat_id,))
        subcat = cursor.fetchone()
        sub_title = subcat.get('title') if subcat else ""

        product_title = product.get('title')
        product_price = product.get('price')
        product_status = product.get('status') 

        display_details.append({
            "category_title": cat_title,
            "subcategory_title": sub_title,
            "title": product_title,
            "price": product_price,
            "status": product_status,
            "id": product.get('id')
        })

    cursor.close()
    conn.close()

    return render_template('list-product.html', products=display_details)

@app.route('/edit-product/<int:id>', methods=['GET', 'POST'])
def edit_product(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Fetch product details
    cursor.execute("SELECT * FROM tbl_product WHERE id = %s", (id,))
    product = cursor.fetchone()

    if not product:
        flash('Product not found!', 'danger')
        return redirect(url_for('list_product'))

    cat_id = product['cat_id']
    subcat_id = product['subcat_id']

    # Fetch category and subcategory titles
    cursor.execute("SELECT title FROM tbl_pcat WHERE id = %s", (cat_id,))
    cat_title = cursor.fetchone()['title']
    
    cursor.execute("SELECT title FROM tbl_subcat WHERE id = %s", (subcat_id,))
    subcat_title = cursor.fetchone()['title']

    categories = get_cat()  # Fetch categories from DB
    sub_categories = get_subcat(cat_id)  # Fetch subcategories based on category

    if request.method == 'POST':
        cat_id = request.form.get('cat_id')
        sub_cat_id = request.form.get('sub_cat_id')
        product_name = request.form.get('product_name')
        product_price = request.form.get('product_price')
        status = int(request.form.get('status', '0'))

        cursor.execute("""
            UPDATE tbl_product
            SET cat_id=%s, subcat_id=%s, title=%s, price=%s, status=%s
            WHERE id=%s
        """, (cat_id, sub_cat_id, product_name, product_price, status, id))
        
        conn.commit()
        flash("Product updated successfully", "success")
        return redirect(url_for('list_product'))

    cursor.close()
    conn.close()
    
    return render_template('edit-product.html', product=product, categories=categories, sub_categories=sub_categories, cat_title=cat_title, subcat_title=subcat_title)


# # Edit category
# @app.route('/edit-product/<int:id>', methods=['GET', 'POST'])
# def edit_product(id):
#     conn = get_db_connection()
#     cursor = conn.cursor()
#     cursor.execute("SELECT * FROM tbl_product WHERE id = %s", (id,))
#     product = cursor.fetchall()
#     cat_id = product.get('cat_id')
#     subcat_id = product.get('subcat_id')
#     cursor.execute("SELECT title FROM tbl_pcat WHERE id = %s", (cat_id))
#     cat_title = cursor.fetchone()
#     cursor.execute("SELECT title FROM tbl_subcat WHERE id = %s", (subcat_id))
#     _title = cursor.fetchone()
#     categories = get_cat()  # e.g., returns [(1, "Electronics"), (2, "Books")]
#     sub_categories = []
#     selected_cat_id = None

#     if request.method == 'POST':
#         cat_id = request.form.get('cat_id')
#         selected_cat_id = cat_id  # for repopulating dropdown

#         # If only category selected (to refresh subcategory)
#         if not request.form.get('product_name'):
#             cursor.execute("SELECT id, title FROM tbl_subcat WHERE cat_id = %s", (cat_id,))
#             sub_categories = cursor.fetchall()
#             return render_template('add-product.html', categories=categories,
#                                    sub_categories=sub_categories, selected_cat_id=int(cat_id))

#         # Final form submission
#         sub_cat_id = request.form.get('sub_cat_id')
#         product_name = request.form.get('product_name')
#         product_price = request.form.get('product_price')
#         status = request.form.get('status')

#         cursor.execute("INSERT INTO tbl_product (cat_id, subcat_id, title, price, status) VALUES (%s, %s, %s, %s, %s)",
#                        (cat_id, sub_cat_id, product_name, product_price, status))
#         conn.commit()
#         conn.close()
#         flash("Product added successfully", "success")
#         return redirect(url_for('add_product'))
    
#     cursor.execute("SELECT * FROM tbl_category WHERE id = %s", (id,))
#     category = cursor.fetchone()
#     if not category:
#         flash('Category not found!', 'danger')
#         return redirect(url_for('list_categories'))

#     if request.method == 'POST':
#         name = request.form.get('category_name')
#         status = int(request.form.get('category_status', '0'))
#         file = request.files.get('cat_img')
#         if file and file.filename:
#             filename = secure_filename(file.filename)
#             new_filename = f"{int(time.time())}_{filename}"
#             file_path = os.path.join(app.config['UPLOAD_FOLDER'], new_filename)
#             file.save(file_path)
#             db_img_path = f"images/category/{new_filename}"
#         else:
#             db_img_path = category['cat_img']
#         cursor.execute("UPDATE tbl_category SET cat_name=%s, cat_status=%s, cat_img=%s WHERE id=%s", (name, status, db_img_path, id))
#         conn.commit()
#         flash("Category updated successfully!", "success")
#         return redirect(url_for('list_categories'))

    cursor.close()
    conn.close()
    return render_template('edit-category.html', category=category)


@app.route('/add-delivery-zone', methods=['GET', 'POST'])
def add_delivery_zone():
    if request.method == 'POST':
        name = request.form.get('zone_name')
        status = int(request.form.get('zone_status'))
         # look like this "(lat, lon), (lat, lon), ..."
        coord_text = request.form.get('coordinates') 

        try:
            # Step 1: Clean and parse coordinates from string
            coords = re.findall(r'\(([^)]+)\)', coord_text)
            coord_list = []
            for pair in coords:
                lat_str, lon_str = pair.split(',')
                lat = float(lat_str.strip())
                lon = float(lon_str.strip())
                coord_list.append((lon, lat)) 
            if coord_list[0] != coord_list[-1]:
                coord_list.append(coord_list[0])

            polygon = Polygon(coord_list)
            coordinates = polygon.wkt

            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO zones (title, status, coordinates, alias) VALUES (%s, %s, ST_GeomFromText(%s), %s)",
                (name, status, coordinates, " ")
            )
            conn.commit()
            cursor.close()
            conn.close()

            flash('Your zone was added successfully!', 'success')
            return redirect(url_for('list_delivery_zone'))

        except Exception as e:
            return f"Error: {e}", 400

    return render_template('add-delivery-zone.html')

# List categories
@app.route('/list-delivery-zone', methods=['GET'])
def list_delivery_zone():
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page

    conn = get_db_connection()
    cursor = conn.cursor()

    # Get total number of zones
    cursor.execute("SELECT COUNT(*) as total FROM zones")
    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page

    # Fetch paginated zones
    cursor.execute("SELECT id, title, status, ST_AsText(coordinates) FROM zones LIMIT %s OFFSET %s", (per_page, offset))
    delivery_zone = cursor.fetchall()
    # Inside your list_delivery_zone function
    for zone in delivery_zone:
        # Process the WKT coordinates and clean them for display
        coords_wkt = zone['ST_AsText(coordinates)']
        coords_str = coords_wkt.replace("POLYGON((", "").replace("))", "")
        coords_list = coords_str.split(",")
        print(coords_list)
        
        cleaned_coords = []
        for coord in coords_list:
            lat, lon = coord.split()
            cleaned_coords.append(f"({lat.strip()}, {lon.strip()})")
        
        zone['coordinates'] = ", ".join(cleaned_coords)
        print(cleaned_coords)

        print(delivery_zone)
    # Add serial numbers
    for i, cat in enumerate(delivery_zone, start=offset + 1):
        cat["sr_no"] = i

    cursor.close()
    conn.close()

    return render_template(
        'list-delivery-zone.html',
        delivery_zone=delivery_zone,
        page=page,
        total_pages=total_pages
    )


@app.route('/edit-delivery-zone/<int:id>', methods=['GET', 'POST'])
def edit_delivery_zone(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM zones WHERE id = %s", (id,))
    zones = cursor.fetchone()
    if not zones:
        flash('zones not found!', 'danger')
        return redirect(url_for('list-delivery-zone'))

    if request.method == 'POST':
        name = request.form.get('zone_name')
        status = int(request.form.get('status', '0'))
         # look like this "(lat, lon), (lat, lon), ..."
        coord_text = request.form.get('coordinates') 
        print("coord_text", coord_text)
        # Step 1: Clean and parse coordinates from string
        coords = re.findall(r'\(([^)]+)\)', coord_text)
        coord_list = []
        for pair in coords:
            lat_str, lon_str = pair.split(',')
            lat = float(lat_str.strip())
            lon = float(lon_str.strip())
            coord_list.append((lat, lon)) 
        if coord_list[0] != coord_list[-1]:
            coord_list.append(coord_list[0])

        polygon = Polygon(coord_list)
        coordinates = polygon.wkt
        print("coordinatied :", coordinates)
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE zones SET title=%s, status=%s, coordinates=ST_GeomFromText(%s), alias=%s WHERE id=%s" , (name, status, coordinates, " ",id)
        )
        conn.commit()
        flash("Delivery zone updated successfully!", "success")
        return redirect(url_for('list_delivery_zone'))            

    cursor.close()
    conn.close()
    return render_template('edit-delivery-zone.html', zones=zones)


# Run app
if __name__ == "__main__":
    app.run(debug=True)
