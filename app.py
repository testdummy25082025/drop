from flask import Flask, render_template, request, session, redirect, url_for, flash, make_response, jsonify
from datetime import datetime, date
from functools import wraps
from werkzeug.utils import secure_filename
from shapely.geometry import Polygon
import re
import base64
import pytz
from mobile_app import mobile_bp
from de_api import db_bp
# DB config.py
from config import get_db_connection, get_config_class
import os
import logging
import time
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
app.register_blueprint(db_bp)
# Upload folder from config (fallback to static/images for compatibility)
app.config['UPLOAD_FOLDER'] = app.config.get('UPLOAD_FOLDER', 'static/images')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Configurations
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}  # Allowed image extensions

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
    conn = get_db_connection()
    cursor = conn.cursor()

    # Basic Counts
    def get_count(table):
        cursor.execute(f"SELECT COUNT(*) AS total FROM {table}")
        return cursor.fetchone()['total']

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

    # Sales
    def get_sales(query):
        cursor.execute(query)
        return cursor.fetchone()['total_sale'] or 0.0

    order_sales = get_sales("SELECT SUM(o_total) AS total_sale FROM tbl_order WHERE o_status = 'Completed'")
    logistics_sales = get_sales("SELECT SUM(total) AS total_sale FROM tbl_packer_mover WHERE status = 'Completed'")
    parcel_sales = get_sales("SELECT SUM(total) AS total_sale FROM tbl_parcel WHERE status = 'Completed'")
    total_sales = round(order_sales + logistics_sales + parcel_sales, 2)

    # Earnings
    def get_earning(query):
        cursor.execute(query)
        return cursor.fetchone()['commission'] or 0.0

    order_commission = get_earning("SELECT SUM(o_total * dcommission / 100) AS commission FROM tbl_order WHERE o_status = 'Completed'")
    logistics_commission = get_earning("SELECT SUM(total * dcommission / 100) AS commission FROM tbl_packer_mover WHERE status = 'Completed'")
    parcel_commission = get_earning("SELECT SUM(total * dcommission / 100) AS commission FROM tbl_parcel WHERE status = 'Completed'")
    total_earnings = round(order_commission + logistics_commission + parcel_commission, 2)

    cursor.execute("SELECT currency FROM tbl_setting LIMIT 1")
    currency = cursor.fetchone().get('currency', '₹')

    cursor.close()
    conn.close()

    dashboard_sections = [
        {
            'title': 'Overview',
            'cards': [
                {'label': 'Delivery Zones', 'value': counts['zones'], 'icon': 'fas fa-map-marked-alt', 'bg': 'bg-primary', 'url': '/list-delivery-zone'},
                {'label': 'Categories', 'value': counts['categories'], 'icon': 'fas fa-list', 'bg': 'bg-secondary', 'url': '/list-category'},
                {'label': 'Coupons', 'value': counts['coupons'], 'icon': 'fas fa-tags', 'bg': 'bg-info', 'url': '#'},
                {'label': 'Country Codes', 'value': counts['codes'], 'icon': 'fas fa-flag', 'bg': 'bg-dark', 'url': '/list-code'},
            ]
        },
        {
            'title': 'Orders Summary',
            'cards': [
                {'label': 'Pending Orders', 'value': statuses['pending'], 'icon': 'fas fa-clock', 'bg': 'bg-warning', 'url': '/pending-order'},
                {'label': 'Processing Orders', 'value': statuses['processing'], 'icon': 'fas fa-cogs', 'bg': 'bg-info', 'url': '/process-order'},
                {'label': 'On Route Orders', 'value': statuses['onroute'], 'icon': 'fas fa-truck-moving', 'bg': 'bg-primary', 'url': '/onroute-order'},
                {'label': 'Completed Orders', 'value': statuses['completed'], 'icon': 'fas fa-check-circle', 'bg': 'bg-success', 'url': '/completed-order'},
                {'label': 'Cancelled Orders', 'value': statuses['canceled'], 'icon': 'fas fa-times-circle', 'bg': 'bg-danger', 'url': '/cancel-order'},
            ]
        },
        {
            'title': 'User Stats',
            'cards': [
                {'label': 'Delivery Riders', 'value': counts['riders'], 'icon': 'fas fa-biking', 'bg': 'bg-success', 'url': '/list-rider'},
                {'label': 'Users', 'value': counts['users'], 'icon': 'fas fa-users', 'bg': 'bg-info', 'url': '/userlist'},
                {'label': 'Vehicles', 'value': counts['vehicles'], 'icon': 'fas fa-car', 'bg': 'bg-secondary', 'url': '/list-vehicles'},
                {'label': 'Payment Gateways', 'value': counts['payments'], 'icon': 'fas fa-credit-card', 'bg': 'bg-dark', 'url': '/payment-gateways'},
            ]
        },
        {
            'title': 'Renevne Overview',
            'cards': [
                {'label': 'Total Sales', 'value': f"{currency} {total_sales:.2f} ", 'icon': 'fas fa-rupee-sign', 'bg': 'bg-primary', 'url': '#'},
            ]
        },
        {
            'title': 'Expense Overview',
            'cards': [
                {'label': 'Rider Earnings', 'value': f"{currency} {total_earnings:.2f} ", 'icon': 'fas fa-wallet', 'bg': 'bg-success', 'url': '#'},
            ]
        }        
    ]

    return render_template('dashboard.html', dashboard_sections=dashboard_sections)

# Helper: Get Orders by Status
def get_order_status(status):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    logger.info(f"Fetching orders with status '{status}', page {page}, {per_page} items per page.")

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        logger.debug("Database connection established for order status retrieval.")

        # Get total count
        cursor.execute("SELECT COUNT(*) as total FROM tbl_order WHERE o_status = %s", (status,))
        total = cursor.fetchone()['total']
        total_pages = (total + per_page - 1) // per_page
        logger.debug(f"Total orders with status '{status}': {total}, total pages: {total_pages}")

        # Fetch paginated orders
        cursor.execute(
            "SELECT id, o_status, dzone FROM tbl_order WHERE o_status = %s LIMIT %s OFFSET %s",
            (status, per_page, offset)
        )
        orders = cursor.fetchall()
        logger.debug(f"Fetched {len(orders)} orders for page {page}.")

        # Add serial number and status
        for i, order in enumerate(orders, start=offset + 1):
            order["sr_no"] = i
            order["status"] = status
        logger.info(f"Order data prepared with serial numbers for page {page}.")

    except Exception as e:
        logger.error(f"Error fetching orders with status '{status}': {e}", exc_info=True)
        orders, page, total_pages = [], page, 0

    finally:
        cursor.close()
        conn.close()
        logger.debug("Database connection closed after fetching orders.")

    return orders, page, total_pages

# Order routes
@app.route("/pending-order")
@login_required
def pending_orders():
    orders, page, total_pages = get_order_status('Pending')
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/process-order")
@login_required
def process_orders():
    orders, page, total_pages = get_order_status('Processing')
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/onroute-order")
@login_required
def onroute_orders():
    orders, page, total_pages = get_order_status('On Route')
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/completed-order")
@login_required
def completed_orders():
    orders, page, total_pages = get_order_status('Completed')
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/cancel-order")
@login_required
def cancel_orders():
    orders, page, total_pages = get_order_status('Cancelled')
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

# preview
@app.route('/order-preview/<int:order_id>')
@login_required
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
    logger.info(f"Fetching packer/mover orders with status '{status}', page {page}, {per_page} items per page.")

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        logger.debug("Database connection established for packer/mover order status retrieval.")

        # Get total count
        cursor.execute("SELECT COUNT(*) as total FROM tbl_packer_mover WHERE status = %s", (status,))
        total = cursor.fetchone()['total']
        total_pages = (total + per_page - 1) // per_page
        logger.debug(f"Total packer/mover orders with status '{status}': {total}, total pages: {total_pages}")

        # Fetch paginated orders
        cursor.execute(
            "SELECT id, status, dzone FROM tbl_packer_mover WHERE status = %s LIMIT %s OFFSET %s",
            (status, per_page, offset)
        )
        orders = cursor.fetchall()
        logger.debug(f"Fetched {len(orders)} packer/mover orders for page {page}.")

        # Add serial number and status
        for i, order in enumerate(orders, start=offset + 1):
            order["sr_no"] = i
            order["status"] = status
        logger.info(f"Packer/mover order data prepared with serial numbers for page {page}.")

    except Exception as e:
        logger.error(f"Error fetching packer/mover orders with status '{status}': {e}", exc_info=True)
        orders, page, total_pages = [], page, 0

    finally:
        cursor.close()
        conn.close()
        logger.debug("Database connection closed after fetching packer/mover orders.")

    return orders, page, total_pages

# packer_mover oder routes
@app.route("/pending-packer-movers")
@login_required
def pending_packer_movers():
    orders, page, total_pages = get_packer_movers_order_status('Pending')
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/process-packer-movers")
@login_required
def process_packer_movers():
    orders, page, total_pages = get_packer_movers_order_status('Processing')
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/onroute-packer-movers")
@login_required
def onroute_packer_movers():
    orders, page, total_pages = get_packer_movers_order_status('On Route')
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/completed-packer-movers")
@login_required
def completed_packer_movers():
    orders, page, total_pages = get_packer_movers_order_status('Completed')
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/cancel-packer-movers")
@login_required
def cancel_packer_movers():
    orders, page, total_pages = get_packer_movers_order_status('Cancelled')
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

def get_parcel_order_status(status):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    logger.info(f"Fetching parcel orders with status '{status}', page {page}, {per_page} items per page.")

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        logger.debug("Database connection established for parcel order status retrieval.")

        # Get total count
        cursor.execute("SELECT COUNT(*) as total FROM tbl_parcel WHERE status = %s", (status,))
        total = cursor.fetchone()['total']
        total_pages = (total + per_page - 1) // per_page
        logger.debug(f"Total parcel orders with status '{status}': {total}, total pages: {total_pages}")

        # Fetch paginated orders
        cursor.execute(
            "SELECT id, status, dzone FROM tbl_parcel WHERE status = %s LIMIT %s OFFSET %s",
            (status, per_page, offset)
        )
        orders = cursor.fetchall()
        logger.debug(f"Fetched {len(orders)} parcel orders for page {page}.")

        # Add serial number and status
        for i, order in enumerate(orders, start=offset + 1):
            order["sr_no"] = i
            order["status"] = status
        logger.info(f"Parcel order data prepared with serial numbers for page {page}.")

    except Exception as e:
        logger.error(f"Error fetching parcel orders with status '{status}': {e}", exc_info=True)
        orders, page, total_pages = [], page, 0

    finally:
        cursor.close()
        conn.close()
        logger.debug("Database connection closed after fetching parcel orders.")

    return orders, page, total_pages

# parcel oder routes
@app.route("/pending-parcel")
@login_required
def pending_parcel():
    orders, page, total_pages = get_packer_movers_order_status('Pending')
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/process-parcel")
@login_required
def process_parcel():
    orders, page, total_pages = get_packer_movers_order_status('Processing')
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/onroute-parcel")
def onroute_parcel():
    orders, page, total_pages = get_packer_movers_order_status('On Route')
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/completed-parcel")
@login_required
def completed_parcel():
    orders, page, total_pages = get_packer_movers_order_status('Completed')
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/cancel-parcel")
@login_required
def cancel_parcel():
    orders, page, total_pages = get_packer_movers_order_status('Cancelled')
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

# Helper function to check if the file type is allowed
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# @app.route('/add-category', methods=['GET', 'POST'])
# @login_required
# def add_category():
#     if request.method == 'POST':
#         name = request.form.get('category_name')
#         status = int(request.form.get('category_status', '0'))
#         file = request.files.get('category_file')

#         if not name:
#             flash('Category name is required.', 'danger')
#             return render_template('add_category.html')

#         if file and allowed_file(file.filename):
#             # Read the file as binary data
#             file_data = file.read()
#         else:
#             file_data = None

#         # Save the binary data (BLOB) and other category data to the database
#         conn = get_db_connection()
#         cursor = conn.cursor()
#         cursor.execute(
#             "INSERT INTO tbl_category (cat_name, cat_status, cat_img) VALUES (%s, %s, %s)",
#             (name, status, file_data)  # Store binary data in 'cat_img'
#         )
#         conn.commit()
#         cursor.close()
#         conn.close()

#         flash('Your category was added successfully!', 'success')
#         return redirect(url_for('list_categories'))

#     return render_template('add_category.html')

# @app.route('/list-category')
# @login_required
# def list_categories():
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     cursor.execute("SELECT * FROM tbl_category")
#     categories = cursor.fetchall()

#     cursor.close()
#     conn.close()

#     # Convert BLOB data to base64 for embedding in HTML
#     for cat in categories:
#         if cat['cat_img']:  # Check if image data exists
#             cat['cat_img'] = base64.b64encode(cat['cat_img']).decode('utf-8')  # Convert to base64 string
    

#     return render_template('list_category.html', categories=categories)

# # Edit category
# @app.route('/edit-category/<int:id>', methods=['GET', 'POST'])
# @login_required
# def edit_category(id):
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     # Fetch the existing category data
#     cursor.execute("SELECT * FROM tbl_category WHERE id = %s", (id,))
#     category = cursor.fetchone()

#     if not category:
#         flash('Category not found!', 'danger')
#         return redirect(url_for('list_categories'))

#     # If form is submitted, update the category
#     if request.method == 'POST':
#         name = request.form.get('category_name')
#         status = int(request.form.get('category_status', '0'))
#         file = request.files.get('category_file')

#         if not name:
#             flash('Category name is required.', 'danger')
#             return render_template('edit-category.html', category=category)

#         if file and allowed_file(file.filename):
#             # Read the file as binary data
#             file_data = file.read()
#         else:
#             # If no new file, retain the old image (if any)
#             file_data = category['cat_img']

#         # Update the category in the database
#         cursor.execute("""
#             UPDATE tbl_category 
#             SET cat_name = %s, cat_status = %s, cat_img = %s 
#             WHERE id = %s
#         """, (name, status, file_data, id))
#         conn.commit()
#         cursor.close()
#         conn.close()

#         flash('Your category was updated successfully!', 'success')
#         return redirect(url_for('list_categories'))

#     # Convert the BLOB image data to base64 for embedding in HTML
#     if category['cat_img']:
#         category['cat_img'] = base64.b64encode(category['cat_img']).decode('utf-8')

#     cursor.close()
#     conn.close()
#     return render_template('edit-category.html', category=category)
# pop up added 8888888888888888888888888888888888

@app.route('/')
def form():
    conn = get_db_connection()
    cursor = conn.cursor()    
    cursor.execute("SELECT * FROM tbl_category")
    categories = cursor.fetchall()
    cursor.close()
    return render_template('list_cat_pop.html', categories=categories) #add

@app.route('/add-category', methods=['POST'])
def add_category():
    if request.method == 'POST':
        category_name = request.form.get('category_name')
        category_status = request.form.get('category_status')
        try:
            category_status = int(category_status)
        except (TypeError, ValueError):
            category_status = 0

        category_file = request.files.get('category_file')
        file_data = category_file.read() if category_file else None

        conn = get_db_connection()
        cursor = conn.cursor()
        query = '''
        INSERT INTO tbl_category (cat_name, cat_status, cat_img)
            VALUES (%s, %s, %s)
              '''
        cursor.execute(query, (category_name, category_status, file_data))
        conn.commit()
        cursor.close()

        flash('Your category was added successfully!', 'success')
        return redirect(url_for('form'))

# @app.route('/categories')
# def list_categories():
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

    cursor.close() 
    return render_template('list_cat_pop.html', categories=categories)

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
        category_name = request.form.get('category_name')
        category_status = int(request.form.get('category_status', '0'))

        file = request.files.get('cat_img')
        if file and file.filename:
            filename = secure_filename(file.filename)
            new_filename = f"{int(time.time())}_{filename}"
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], new_filename)
            file.save(file_path)
            db_img_path = f"images/category/{new_filename}"
        else:
            db_img_path = category['cat_img']

        cursor.execute("""
            UPDATE tbl_category SET cat_name=%s, cat_status=%s, cat_img=%s WHERE id=%s
        """, (category_name, category_status, db_img_path, id))
        conn.commit()
        cursor.close()

        flash("Category updated successfully!", "success")
        return redirect(url_for('list_categories'))

    cursor.close()
    return render_template('edit_category.html', category=category)# added edit_category
# pop up added88888888888888888888888888888888888888888

# Add Packer Category
@app.route('/add-packer-category', methods=['GET', 'POST'])
@login_required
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

# List Packer Categories
@app.route('/list-packer-category')
@login_required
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
@login_required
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
# added for popup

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
    
    return render_template('sub_category_popup.htm', categories=categories)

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
    return render_template('sub_category_popup.htm', sub_categories=sub_categories)

@app.route('/edit-sub-category/<int:id>', methods=['GET', 'POST'])
def edit_sub_category(id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch the subcategory you're editing
    cursor.execute("SELECT * FROM tbl_subcat WHERE id = %s", (id,))
    subcategory = cursor.fetchone()

    if not subcategory:
        flash('Subcategory not found!', 'danger')
        return redirect(url_for('list_sub_categories'))

    if request.method == 'POST':
        cat_id = request.form['cat_id']
        sub_category_name = request.form.get('sub_category_name')
        sub_category_status = int(request.form.get('sub_category_status', '0'))

        cursor.execute("""
            UPDATE tbl_subcat SET cat_id=%s, title=%s, status=%s WHERE id=%s
        """, (cat_id, sub_category_name, sub_category_status, id))
        conn.commit()

        flash("Subcategory updated successfully!", "success")
        return redirect(url_for('list_sub_categories'))

    # Fetch all parent categories
    cursor.execute("SELECT * FROM tbl_pcat")
    categories = cursor.fetchall()

    return render_template(
        'sub_category_popup.html',
        subcategory=subcategory,
        categories=categories
    )
#ended for popup

# @app.route('/add-sub-category', methods=['GET', 'POST'])
# @login_required
# def add_sub_category():
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     if request.method == 'POST':
#         # Get the form data
#         cat_id = request.form['cat_id']
#         sub_category_name = request.form.get('sub_category_name')
#         sub_category_status = int(request.form.get('status', '0'))

#         # Insert the new subcategory into the database
#         cursor.execute("""
#             INSERT INTO tbl_subcat (title, status, cat_id)
#             VALUES (%s, %s, %s)""", (sub_category_name, sub_category_status, cat_id))
#         conn.commit()
#         flash('Sub Category added successfully', 'success')

#         return redirect(url_for('list_sub_categories'))

#     # Get categories for the dropdown list
#     cursor.execute("SELECT * FROM tbl_pcat")
#     categories = cursor.fetchall()
    
#     return render_template('add_sub_categrory.html', categories=categories)

# @app.route('/list-sub-category')
# @login_required
# def list_sub_categories():
#     conn = get_db_connection()
#     cursor = conn.cursor()
#     cursor.execute("""
#         SELECT tbl_subcat.id, tbl_subcat.title, tbl_subcat.status, tbl_pcat.title AS category_name
#         FROM tbl_subcat
#         JOIN tbl_pcat ON tbl_subcat.cat_id = tbl_pcat.id
#     """)
#     sub_categories = cursor.fetchall()
#     return render_template('list-sub-category.html', sub_categories=sub_categories)

# @app.route('/edit-sub-category/<int:id>', methods=['GET', 'POST'])
# @login_required
# def edit_sub_category(id):
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     # Fetch the subcategory you're editing
#     cursor.execute("SELECT * FROM tbl_subcat WHERE id = %s", (id,))
#     subcategory = cursor.fetchone()

#     if not subcategory:
#         flash('Subcategory not found!', 'danger')
#         return redirect(url_for('list_sub_categories'))

#     if request.method == 'POST':
#         cat_id = request.form['cat_id']
#         sub_category_name = request.form.get('sub_category_name')
#         sub_category_status = int(request.form.get('sub_category_status', '0'))

#         cursor.execute("""
#             UPDATE tbl_subcat SET cat_id=%s, title=%s, status=%s WHERE id=%s
#         """, (cat_id, sub_category_name, sub_category_status, id))
#         conn.commit()

#         flash("Subcategory updated successfully!", "success")
#         return redirect(url_for('list_sub_categories'))

#     # Fetch all parent categories
#     cursor.execute("SELECT * FROM tbl_pcat")
#     categories = cursor.fetchall()

#     return render_template(
#         'edit-sub-category.html',
#         subcategory=subcategory,
#         categories=categories
#     )

def get_subcat(cat_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_subcat WHERE cat_id=%s", cat_id)
    sub_categories = cursor.fetchall()

    return sub_categories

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
@login_required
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
@login_required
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
@login_required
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

# @app.route('/add-delivery-zone', methods=['GET', 'POST'])
# @login_required
# def add_delivery_zone():
#     if request.method == 'POST':
#         name = request.form.get('zone_name')
#         status = int(request.form.get('zone_status'))
#          # look like this "(lat, lon), (lat, lon), ..."
#         coord_text = request.form.get('coordinates') 

#         try:
#             # Step 1: Clean and parse coordinates from string
#             coords = re.findall(r'\(([^)]+)\)', coord_text)
#             coord_list = []
#             for pair in coords:
#                 lat_str, lon_str = pair.split(',')
#                 lat = float(lat_str.strip())
#                 lon = float(lon_str.strip())
#                 coord_list.append((lon, lat)) 
#             if coord_list[0] != coord_list[-1]:
#                 coord_list.append(coord_list[0])

#             polygon = Polygon(coord_list)
#             coordinates = polygon.wkt

#             conn = get_db_connection()
#             cursor = conn.cursor()
#             cursor.execute(
#                 "INSERT INTO zones (title, status, coordinates, alias) VALUES (%s, %s, ST_GeomFromText(%s), %s)",
#                 (name, status, coordinates, " ")
#             )
#             conn.commit()
#             cursor.close()
#             conn.close()

#             flash('Your zone was added successfully!', 'success')
#             return redirect(url_for('list_delivery_zone'))

#         except Exception as e:
#             return f"Error: {e}", 400

#     return render_template('add-delivery-zone.html')

# # List categories
# @app.route('/list-delivery-zone', methods=['GET'])
# @login_required
# def list_delivery_zone():
#     page = int(request.args.get("page", 1))
#     per_page = 10
#     offset = (page - 1) * per_page

#     conn = get_db_connection()
#     cursor = conn.cursor()

#     # Get total number of zones
#     cursor.execute("SELECT COUNT(*) as total FROM zones")
#     total = cursor.fetchone()['total']
#     total_pages = (total + per_page - 1) // per_page

#     # Fetch paginated zones
#     cursor.execute("SELECT id, title, status, ST_AsText(coordinates) FROM zones LIMIT %s OFFSET %s", (per_page, offset))
#     delivery_zone = cursor.fetchall()
#     # Inside your list_delivery_zone function
#     for zone in delivery_zone:
#         # Process the WKT coordinates and clean them for display
#         coords_wkt = zone['ST_AsText(coordinates)']
#         coords_str = coords_wkt.replace("POLYGON((", "").replace("))", "")
#         coords_list = coords_str.split(",")
#         print(coords_list)
        
#         cleaned_coords = []
#         for coord in coords_list:
#             lat, lon = coord.split()
#             cleaned_coords.append(f"({lat.strip()}, {lon.strip()})")
        
#         zone['coordinates'] = ", ".join(cleaned_coords)
#         print(cleaned_coords)

#         print(delivery_zone)
#     # Add serial numbers
#     for i, cat in enumerate(delivery_zone, start=offset + 1):
#         cat["sr_no"] = i

#     cursor.close()
#     conn.close()

#     return render_template(
#         'list-delivery-zone.html',
#         delivery_zone=delivery_zone,
#         page=page,
#         total_pages=total_pages
#     )

# @app.route('/edit-delivery-zone/<int:id>', methods=['GET', 'POST'])
# @login_required
# def edit_delivery_zone(id):
#     conn = get_db_connection()
#     cursor = conn.cursor()
#     cursor.execute("SELECT * FROM zones WHERE id = %s", (id,))
#     zones = cursor.fetchone()
#     if not zones:
#         flash('zones not found!', 'danger')
#         return redirect(url_for('list-delivery-zone'))

#     if request.method == 'POST':
#         name = request.form.get('zone_name')
#         status = int(request.form.get('zone_status', '0'))
#          # look like this "(lat, lon), (lat, lon), ..."
#         coord_text = request.form.get('coordinates') 
#         print("coord_text", coord_text)
#         # Step 1: Clean and parse coordinates from string
#         coords = re.findall(r'\(([^)]+)\)', coord_text)
#         coord_list = []
#         for pair in coords:
#             lat_str, lon_str = pair.split(',')
#             lat = float(lat_str.strip())
#             lon = float(lon_str.strip())
#             coord_list.append((lat, lon)) 
#         if coord_list[0] != coord_list[-1]:
#             coord_list.append(coord_list[0])

#         polygon = Polygon(coord_list)
#         coordinates = polygon.wkt
#         print("coordinatied :", coordinates)
#         conn = get_db_connection()
#         cursor = conn.cursor()
#         cursor.execute(
#             "UPDATE zones SET title=%s, status=%s, coordinates=ST_GeomFromText(%s), alias=%s WHERE id=%s",
#             (name, status, coordinates, " ", id)
#         )
#         conn.commit()
#         flash("Delivery zone updated successfully!", "success")
#         return redirect(url_for('list_delivery_zone'))            

#     cursor.close()
#     conn.close()
#     return render_template('edit-delivery-zone.html', zones=zones)
# added for popup 88888888888888888

@app.route('/add-delivery-zone', methods=['GET', 'POST'])
def add_delivery_zone():
    conn = get_db_connection()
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

            
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO zones (title, status, coordinates, alias) VALUES (%s, %s, ST_GeomFromText(%s), %s)",
                (name, status, coordinates, " ")
            )
            conn.commit()
            cursor.close()
            

            flash('Your zone was added successfully!', 'success')
            return redirect(url_for('list_delivery_zone'))

        except Exception as e:
            return f"Error: {e}", 400

    return render_template('list-delivery-zone.html')

# List 
@app.route('/list-delivery-zone', methods=['GET'])
def list_delivery_zone():
    conn = get_db_connection()
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page

  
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
        status = int(request.form.get('zone_status', '0'))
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
        
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE zones SET title=%s, status=%s, coordinates=ST_GeomFromText(%s), alias=%s WHERE id=%s",
            (name, status, coordinates, " ", id)
        )
        conn.commit()
        flash("Delivery zone updated successfully!", "success")
        return redirect(url_for('list_delivery_zone'))            

    cursor.close()
   
    return render_template('list-delivery-zone.html', zones=zones)

# ended for popup88888888888888888888888888888888888888
# # Zone Manager
# @app.route('/add-manager', methods=['GET', 'POST'])
# @login_required
# def add_manager():
#     conn = get_db_connection()
#     cursor = conn.cursor()
    
#     if request.method == 'POST':
#         name = request.form['name']
#         status = request.form['status']
#         mobile = request.form['mobile']
#         email = request.form['email']
#         username = request.form['username']
#         password = request.form['password']
#         dzone = request.form['dzone']
#         image_file = request.files.get('profileimg')
#         # Check if email is unique
#         cursor.execute("SELECT email FROM tbl_manager WHERE email = %s", (email,))
#         if cursor.fetchone():
#             flash('Email is already in use!', 'error')
#             return redirect(url_for('add_manager'))


#         # Handle image upload
#         # image_file = None
#         if image_file and allowed_file(image_file.filename):
#             # Read the file as binary data
#             file_data = image_file.read()
#         else:
#             file_data = None

#         # Insert new manager into the database
#         cursor.execute("""
#             INSERT INTO tbl_manager (name, profileimg, status, mobile, email, username, password, zone_id) 
#             VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
#         """, (name, file_data, status, mobile, email, username, password, dzone))
#         conn.commit()
#         conn.close()
#         flash('Zone Manager added successfully!', 'success')

#         return redirect(url_for('list_manager'))

#     # Fetch zones for dropdown
#     conn = get_db_connection()
#     cursor = conn.cursor()
#     cursor.execute("SELECT * FROM zones WHERE status = 1")
#     zones = cursor.fetchall()
#     conn.close()

#     return render_template('add-manager.html', zones=zones)

# # Route to edit an existing Zone Manager
# @app.route('/edit-manager/<int:id>', methods=['GET', 'POST'])
# @login_required
# def edit_manager(id):
#     conn = get_db_connection()
#     cursor = conn.cursor()
    
#     # Fetch manager data
#     cursor.execute("SELECT * FROM tbl_manager WHERE id = %s", (id,))
#     manager = cursor.fetchone()
#     if not manager:
#         flash('Manager not found!', 'error')
#         return redirect(url_for('add_manager'))

#     # Handle form submission
#     if request.method == 'POST':
#         name = request.form['name']
#         status = request.form['status']
#         mobile = request.form['mobile']
#         email = request.form['email']
#         password = request.form['password']
#         dzone = request.form['zone_id']
#         image_file = request.files.get('profileimg')

#         # Handle image upload
#         file_data = None
#         if image_file and allowed_file(image_file.filename):
#             # Read the file as binary data
#             file_data = image_file.read()

#         # Update manager data
#         if file_data:
#             cursor.execute("""
#                 UPDATE tbl_manager 
#                 SET name = %s, status = %s, mobile = %s, email = %s, password = %s, zone_id = %s, img = %s 
#                 WHERE id = %s
#             """, (name, status, mobile, email, password, dzone, file_data, id))
#         else:
#             cursor.execute("""
#                 UPDATE tbl_manager 
#                 SET name = %s, status = %s, mobile = %s, email = %s, password = %s, zone_id = %s 
#                 WHERE id = %s
#             """, (name, status, mobile, email, password, dzone, id))

#         conn.commit()
#         conn.close()
#         flash('Manager updated successfully!', 'success')

#         return redirect(url_for('list_manager', id=id))

#     # Fetch zones for dropdown
#     cursor.execute("SELECT * FROM zones WHERE status = 1")
#     zones = cursor.fetchall()

#     return render_template('edit-delivery-manager.html', manager=manager, zones=zones)

# @app.route('/list-manager')
# @login_required
# def list_manager():
#     conn = get_db_connection()
#     cursor = conn.cursor()
#     display_details = []
#     cursor.execute("SELECT * FROM tbl_manager")
#     managers = cursor.fetchall()

#     # Fetch categories and subcategories
#     for manager in managers:
#         zone_id = manager.get('zone_id')
#         cursor.execute("SELECT title FROM zones WHERE id=%s", (zone_id,))
#         zone = cursor.fetchone()
#         zone_title = zone.get('title') if zone else ""

#         # Convert image from binary to base64 for displaying in frontend
#         if manager['profileimg']:
#             manager['profileimg'] = base64.b64encode(manager['profileimg']).decode('utf-8')
#         else:
#             manager['profileimg'] = None

#         display_details.append({
#             "zone_title": zone_title,
#             "name": manager.get('name'),
#             "status": manager.get('status'),
#             "profileimg": manager.get('profileimg'),
#             "id": manager.get('id')
#         })

#     cursor.close()
#     conn.close()

#     return render_template('list-delivery-manager.html', managers=display_details)
# added for popup 

 #Zone Manager
@app.route('/add-manager', methods=['GET', 'POST'])

def add_manager():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if request.method == 'POST':
        name = request.form['name']
        status = request.form['status']
        mobile = request.form['mobile']
        email = request.form['email']
        username = request.form['username']
        password = request.form['password']
        dzone = request.form['dzone']
        image_file = request.files.get('profileimg')
        # Check if email is unique
        cursor.execute("SELECT email FROM tbl_manager WHERE email = %s", (email,))
        if cursor.fetchone():
          flash('Email is already in use!', 'error')
          return redirect(url_for('list_manager'))  # not add_manager


        # Handle image upload
        # image_file = None
        if image_file and allowed_file(image_file.filename):
            # Read the file as binary data
            file_data = image_file.read()
        else:
            file_data = None

        # Insert new manager into the database
        cursor.execute("""
            INSERT INTO tbl_manager (name, profileimg, status, mobile, email, username, password, zone_id) 
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (name, file_data, status, mobile, email, username, password, dzone))
        conn.commit()
        
        flash('Zone Manager added successfully!', 'success')

        return redirect(url_for('list_manager'))

    # Fetch zones for dropdown
    
    
    cursor.execute("SELECT * FROM zones WHERE status = 1")
    zones = cursor.fetchall()
    

    return render_template('manager_popup.html', zones=zones)

# Route to edit an existing Zone Manager
@app.route('/edit-manager/<int:id>', methods=['GET', 'POST'])
def edit_manager(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Fetch manager data
    cursor.execute("SELECT * FROM tbl_manager WHERE id = %s", (id,))
    manager = cursor.fetchone()
    if not manager:
        flash('Manager not found!', 'error')
        return redirect(url_for('list_manager'))

    # Handle form submission
    if request.method == 'POST':
        name = request.form['name']
        status = request.form['status']
        mobile = request.form['mobile']
        email = request.form['email']
        password = request.form['password']
        dzone = request.form['zone_id']
        image_file = request.files.get('profileimg')

        # Handle image upload
        file_data = None
        if image_file and allowed_file(image_file.filename):
            # Read the file as binary data
            file_data = image_file.read()

        # Update manager data
        if file_data:
            cursor.execute("""
                UPDATE tbl_manager 
                SET name = %s, status = %s, mobile = %s, email = %s, password = %s, zone_id = %s, img = %s 
                WHERE id = %s
            """, (name, status, mobile, email, password, dzone, file_data, id))
        else:
            cursor.execute("""
                UPDATE tbl_manager 
                SET name = %s, status = %s, mobile = %s, email = %s, password = %s, zone_id = %s 
                WHERE id = %s
            """, (name, status, mobile, email, password, dzone, id))

        conn.commit()
        
        flash('Manager updated successfully!', 'success')

        return redirect(url_for('list_manager', id=id))

    # Fetch zones for dropdown
    cursor.execute("SELECT * FROM zones WHERE status = 1")
    zones = cursor.fetchall()

    return render_template('manager_popup.html', manager=manager, zones=zones)

@app.route('/list-manager')
def list_manager():
    conn = get_db_connection()
    cursor = conn.cursor()
    display_details = []
    cursor.execute("SELECT * FROM tbl_manager")
    managers = cursor.fetchall()

    # Fetch categories and subcategories
    for manager in managers:
        zone_id = manager.get('zone_id')
        cursor.execute("SELECT title FROM zones WHERE id=%s", (zone_id,))
        zone = cursor.fetchone()
        zone_title = zone.get('title') if zone else ""

        # Convert image from binary to base64 for displaying in frontend
        if manager['profileimg']:
            manager['profileimg'] = base64.b64encode(manager['profileimg']).decode('utf-8')
        else:
            manager['profileimg'] = None

        display_details.append({
            "zone_title": zone_title,
            "name": manager.get('name'),
            "status": manager.get('status'),
            "profileimg": manager.get('profileimg'),
            "id": manager.get('id')
        })

    cursor.close()
    

    return render_template('manager_popup.html', managers=display_details)
# ended popup
# @app.route('/add-banner', methods=['GET', 'POST'])
# @login_required
# def add_banner():
#     if request.method == 'POST':
#         status = int(request.form.get('status', '0'))
#         file = request.files.get('img')

#         if file and allowed_file(file.filename):
#             # Read the file as binary data
#             file_data = file.read()
#         else:
#             file_data = None

#         # Save the binary data (BLOB) and other  data to the database
#         conn = get_db_connection()
#         cursor = conn.cursor()
#         cursor.execute(
#             "INSERT INTO tbl_banner (status, img) VALUES (%s, %s)",
#             (status, file_data)  # Store binary data in 'banner_img'
#         )
#         conn.commit()
#         cursor.close()
#         conn.close()

#         flash('Your banner was added successfully!', 'success')
#         return redirect(url_for('list_banner'))

#     return render_template('add-banner.html')

# @app.route('/list-banner')
# @login_required
# def list_banner():
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     cursor.execute("SELECT * FROM tbl_banner")
#     banners = cursor.fetchall()

#     cursor.close()
#     conn.close()

#     # Convert BLOB data to base64 for embedding in HTML
#     for banner in banners:
#         if banner['img']:  # Check if image data exists
#             banner['img'] = base64.b64encode(banner['img']).decode('utf-8')  # Convert to base64 string

#     return render_template('list-banner.html', banners=banners)

# # Edit category
# @app.route('/edit-banner/<int:id>', methods=['GET', 'POST'])
# @login_required
# def edit_banner(id):
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     # Fetch the existing category data
#     cursor.execute("SELECT * FROM tbl_banner WHERE id = %s", (id,))
#     banner = cursor.fetchone()

#     if not banner:
#         flash('Banner not found!', 'danger')
#         return redirect(url_for('list_banner'))

#     # If form is submitted, update the category
#     if request.method == 'POST':
#         status = int(request.form.get('status', '0'))
#         file = request.files.get('banner_file')

#         if file and allowed_file(file.filename):
#             # Read the file as binary data
#             file_data = file.read()
#         else:
#             # If no new file, retain the old image (if any)
#             file_data = banner['img']

#         # Update the category in the database
#         cursor.execute("""
#             UPDATE tbl_banner
#             SET status = %s, img = %s 
#             WHERE id = %s
#         """, (status, file_data, id))
#         conn.commit()
#         cursor.close()
#         conn.close()

#         flash('Your banner was updated successfully!', 'success')
#         return redirect(url_for('list_banner'))

#     # Convert the BLOB image data to base64 for embedding in HTML
#     if banner['img']:
#         banner['img'] = base64.b64encode(banner['img']).decode('utf-8')

#     cursor.close()
#     conn.close()
#     return render_template('edit-banner.html', banner=banner)
#added for banner88888888888888888888888
@app.route('/add-banner', methods=['GET', 'POST'])
def add_banner():
    conn = get_db_connection()
    if request.method == 'POST':
        status = int(request.form.get('status', '0'))
        file = request.files.get('img')

        if file and allowed_file(file.filename):
            # Read the file as binary data
            file_data = file.read()
        else:
            file_data = None

        # Save the binary data (BLOB) and other  data to the database
    
        cursor =conn.cursor()
        cursor.execute(
            "INSERT INTO tbl_banner (status, img) VALUES (%s, %s)",
            (status, file_data)  # Store binary data in 'banner_img'
        )
        conn.commit()
        
        cursor.close()
        

        flash('Your banner was added successfully!', 'success')
        return redirect(url_for('list_banner'))

    return render_template('banner_popup.html')

@app.route('/list-banner')
def list_banner():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM tbl_banner")
    banners = cursor.fetchall()

    cursor.close()
   
    # Convert BLOB data to base64 for embedding in HTML
    for banner in banners:
        if banner['img']:  # Check if image data exists
            banner['img'] = base64.b64encode(banner['img']).decode('utf-8')  # Convert to base64 string

    return render_template('banner_popup.html', banners=banners)

# Edit category
@app.route('/edit-banner/<int:id>', methods=['GET', 'POST'])
def edit_banner(id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch the existing category data
    cursor.execute("SELECT * FROM tbl_banner WHERE id = %s", (id,))
    banner = cursor.fetchone()

    if not banner:
        flash('Banner not found!', 'danger')
        return redirect(url_for('list_banner'))

    # If form is submitted, update the category
    if request.method == 'POST':
        status = int(request.form.get('status', '0'))
        file = request.files.get('banner_file')

        if file and allowed_file(file.filename):
            # Read the file as binary data
            file_data = file.read()
        else:
            # If no new file, retain the old image (if any)
            file_data = banner['img']

        # Update the category in the database
        cursor.execute("""
            UPDATE tbl_banner
            SET status = %s, img = %s 
            WHERE id = %s
        """, (status, file_data, id))
        conn.commit()
        cursor.close()
        conn.close()

        flash('Your banner was updated successfully!', 'success')
        return redirect(url_for('list_banner'))

    # Convert the BLOB image data to base64 for embedding in HTML
    if banner['img']:
        banner['img'] = base64.b64encode(banner['img']).decode('utf-8')

    cursor.close()
   
    return render_template('banner_popup.html', banner=banner)
# ended 8888888888888888888888888 

# @app.route('/add-page', methods=['GET', 'POST'])
# @login_required
# def add_page():
#     if request.method == 'POST':
#         title = request.form['page_title']
#         description = request.form['page_description']
#         status = request.form['page_status']
        
#         # Insert the data into the database
#         conn = get_db_connection()
#         cursor = conn.cursor()
#         cursor.execute("""
#             INSERT INTO tbl_page (title, description, status)
#             VALUES (%s, %s, %s)
#         """, (title, description, status))
#         conn.commit()
#         conn.close()

#         flash('Page added successfully!', 'success')
#         return redirect(url_for('list_pages'))

#     return render_template('add-page.html')

# @app.route('/list-pages', methods=['GET'])
# @login_required
# def list_pages():
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     cursor.execute("SELECT * FROM tbl_page")
#     pages = cursor.fetchall()

#     cursor.close()
#     conn.close()

#     return render_template('list-page.html', pages=pages)

# @app.route('/edit-page/<int:id>', methods=['GET', 'POST'])
# @login_required
# def edit_page(id):
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     # Fetch the page details based on ID (ensure id is passed as a tuple)
#     cursor.execute("SELECT * FROM tbl_page WHERE id = %s", (id,))
#     page = cursor.fetchone()

#     if page is None:
#         flash('Page not found!', 'danger')
#         return redirect(url_for('list_pages'))

#     if request.method == 'POST':
#         title = request.form['page_title']
#         description = request.form['page_description']
#         status = request.form['page_status']
        
#         # Update the page in the database
#         cursor.execute("""
#             UPDATE tbl_page 
#             SET title = %s, description = %s, status = %s
#             WHERE id = %s
#         """, (title, description, status, id))

#         conn.commit()
#         conn.close()

#         flash('Page updated successfully!', 'success')
#         return redirect(url_for('list_pages'))

#     conn.close()
    
#     return render_template('edit-page.html', page=page)
#added for popup 
@app.route('/add-page', methods=['GET', 'POST'])
def add_page():
    conn = get_db_connection()
    if request.method == 'POST':
        title = request.form['page_title']
        description = request.form['page_description']
        status = request.form['page_status']
        
        # Insert the data into the database
       
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO tbl_page (title, description, status)
            VALUES (%s, %s, %s)
        """, (title, description, status))
        conn.commit()
        

        flash('Page added successfully!', 'success')
        return redirect(url_for('list_pages'))

    return render_template('page_popup.html')

@app.route('/list-pages', methods=['GET'])
def list_pages():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM tbl_page")
    pages = cursor.fetchall()

    cursor.close()
   

    return render_template('page_popup.html', pages=pages)

@app.route('/edit-page/<int:id>', methods=['GET', 'POST'])
def edit_page(id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch the page details based on ID (ensure id is passed as a tuple)
    cursor.execute("SELECT * FROM tbl_page WHERE id = %s", (id,))
    page = cursor.fetchone()

    if page is None:
        flash('Page not found!', 'danger')
        return redirect(url_for('list_pages'))

    if request.method == 'POST':
        title = request.form['page_title']
        description = request.form['page_description']
        status = request.form['page_status']
        
        # Update the page in the database
        cursor.execute("""
            UPDATE tbl_page 
            SET title = %s, description = %s, status = %s
            WHERE id = %s
        """, (title, description, status, id))

        conn.commit()
        

        flash('Page updated successfully!', 'success')
        return redirect(url_for('list_pages'))

    conn.close()
    
    return render_template('page_popup.html', page=page)

# ended 888888888888888888888
@app.route('/userlist')
@login_required
def userlist():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_user ORDER BY id DESC")
    users = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('userlist.html', users=users)

@app.route('/toggle-user-status/<int:id>/<int:status>')
@login_required
def toggle_user_status(id, status):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE tbl_user SET status = %s WHERE id = %s", (status, id))
        conn.commit()
        conn.close()
        flash('User status updated successfully!', 'success')
    except Exception as e:
        flash('Operation failed: ' + str(e), 'danger')
    return redirect(url_for('userlist'))

# #add country code
# @app.route('/add-code', methods=['GET','POST'])
# @login_required
# def add_code():
#     conn = get_db_connection()
#     cursor = conn.cursor()
#     if request.method=='POST':
#         code=request.form.get('code')
#         status=request.form.get('status', '0')

#         test = cursor.execute("""INSERT INTO tbl_code(ccode, status) VALUES (%s, %s)""", (code, status))
#         print(test)
#         conn.commit()
#         cursor.close()
#         flash('Your code was added successfully!', 'success')
#         return redirect(url_for('list_code'))

#     return render_template('add_countrycode.html')
      
# #list code
# @app.route('/list-code')
# @login_required
# def list_code():
#     conn = get_db_connection()
#     cursor = conn.cursor()    
#     cursor.execute("SELECT * FROM tbl_code")
#     code = cursor.fetchall()
#     print(code)
#     cursor.close()
#     return render_template('list_code.html',code=code)
  
# #edit code
# @app.route('/edit-code/<int:id>', methods=['GET', 'POST'])
# @login_required
# def edit_code(id):
#     conn = get_db_connection()
#     cursor = conn.cursor() 
#     cursor.execute("SELECT * FROM tbl_code WHERE id = %s", (id,))#id taken from list code and that can be loop to list code
#     countrycode = cursor.fetchone()#fetch that id contain data

#     if not countrycode:
#         flash('Country code not found!', 'danger')
#         return redirect(url_for('list_code'))

#     if request.method == 'POST':
#         code = request.form.get('country_code')
#         status = int(request.form.get('status', '0'))


#         cursor.execute("""
#             UPDATE tbl_code SET ccode = %s, status = %s WHERE id = %s
#         """, (code, status, id))
#         conn.commit()

#         flash("Country code updated successfully!", "success")
#         return redirect(url_for('list_code'))#return to the function which store db in html file

    
#     return render_template('edit-code.html', code=countrycode)
# add for popup888888888888888888888888888888888888888
#add country code
@app.route('/add-code', methods=['POST'])
@login_required
def add_code():
    if request.method=='POST':
        conn = get_db_connection()
        code=request.form.get('country_code')
        status=int(request.form.get('code_status', '0'))#uses because if not given it can default taken unpublish
        cursor = conn.cursor()#connecting to my sql
        
        cursor.execute("INSERT INTO  tbl_code(ccode, status) VALUES (%s, %s)", (code, status))
        conn.commit()#save the action
        cursor.close()#close the db
        flash('Your code was added successfully!', 'success')
    return redirect(url_for('list_code'))

#list code
@app.route('/list-code')
@login_required
def list_code():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_code")
    code = cursor.fetchall()#getting everything
    cursor.close()
    return render_template('list_code_pop.html',code=code)#code is where we store the datas


#edit code(id getting from list code) 
@app.route('/edit-code/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_code(id):
    conn = get_db_connection()
    cursor = conn.cursor()#store the data in dict form
    cursor.execute("SELECT * FROM tbl_code WHERE id = %s", (id,))#id taken from list code and that can be loop to list code
    countrycode = cursor.fetchone()#fetch that id contain data

    if not countrycode:
        flash('Country code not found!', 'danger')
        return redirect(url_for('list_code'))

    if request.method == 'POST':
        code = request.form.get('country_code')
        status = int(request.form.get('status', '0'))


        cursor.execute("""
            UPDATE tbl_code SET ccode = %s, status = %s WHERE id = %s
        """, (code, status, id))
        conn.commit()

        flash("Country code updated successfully!", "success")
        return redirect(url_for('list_code'))#return to the function which store db in html file

    
    return render_template('edit-code.html', code=countrycode)

# added for popup88888888888888888888888888888888888888
# @app.route('/add-vehicle', methods=['GET', 'POST'])
# @login_required
# def add_vehicle():
#     conn = get_db_connection()
#     if request.method == 'POST':
#         title = request.form.get('vtitle')
#         img_file = request.files.get('cat_img')  # image file
#         ukms = request.form.get('ukms')
#         uprice = request.form.get('uprice')
#         aprice = request.form.get('aprice')
#         ttime = request.form.get('ttime')
#         status =  int(request.form.get('status', '0'))
#         capcity = request.form.get('capcity')
#         size = request.form.get('size')
#         description = request.form.get('cdesc')

#         # Read the file as binary (BLOB)
#         img_data = img_file.read() if img_file and img_file.filename else None
#         cursor=conn.cursor()
#         try:
#             cursor.execute("""
#                 INSERT INTO tbl_vehicle 
#                 (title, img, status, description, ukms, uprice, aprice, capcity, size, ttime) 
#                 VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
#             """, (title, img_data, status, description, ukms, uprice, aprice, capcity, size, ttime))
#             conn.commit()
#             flash("Vehicle added successfully!", "success")
#         except Exception as e:
#             conn.rollback()
#             flash(f"Error adding vehicle: {e}", "danger")
#         finally:
#             cursor.close()
#             conn.close()

#     return redirect(url_for('list_vehicles'))

# @app.route('/list-vehicles')
# def list_vehicles():
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     cursor.execute("SELECT * FROM tbl_vehicle")
#     vehicles = cursor.fetchall()

#     for vehicle in vehicles:
#         if vehicle['img']:
#             vehicle['img'] = base64.b64encode(vehicle['img']).decode('utf-8')

#     cursor.close()
#     conn.commit()

#     return render_template('list_vehicle_popup.html', vehicles=vehicles)

# @app.route('/edit-vehicle/<int:id>', methods=['GET', 'POST'])
# def edit_vehicle(id):
#     conn = get_db_connection()
#     cursor = conn.cursor()
#     cursor.execute("SELECT * FROM tbl_vehicle WHERE id = %s", (id,))
#     vehicle = cursor.fetchone()
#     if not vehicle:
#         flash("Vehicle not found!", "danger")
#         return redirect(url_for('list_vehicles'))

#     if request.method == 'POST':
#         title = request.form.get('vtitle')
#         ukms = request.form.get('ukms')
#         uprice = request.form.get('uprice')
#         aprice = request.form.get('aprice')
#         ttime = request.form.get('ttime')
#         status = int(request.form.get('status', '0'))
#         capcity = request.form.get('capcity')
#         size = request.form.get('size')
#         description = request.form.get('cdesc')
#         img_file = request.files.get('cat_img')

#         if img_file and img_file.filename:
#             img_data = img_file.read()
#         else:
#             img_data = vehicle['img']

#         cursor.execute("""
#             UPDATE tbl_vehicle 
#             SET title = %s, img = %s, status = %s, description = %s, ukms = %s,
#                 uprice = %s, aprice = %s, capcity = %s, size = %s, ttime = %s
#             WHERE id = %s
#         """, (title, img_data, status, description, ukms, uprice, aprice, capcity, size, ttime, id))
#         conn.commit()

#         flash("Vehicle updated successfully!", "success")
#         return redirect(url_for('list_vehicles'))

#     if vehicle['img']:
#         vehicle['img'] = base64.b64encode(vehicle['img']).decode('utf-8')

#     cursor.close()
    
#     return render_template('list_vehicle_popup.html', vehicle=vehicle)

# @app.route('/delete_vehicle/<int:id>', methods=['GET'])
# def delete_vehicle(id):
#     conn = get_db_connection()
#     cursor = conn.cursor()
#     cursor.execute("SELECT * FROM tbl_vehicle WHERE id = %s", (id,))
#     vehicle = cursor.fetchone()
#     if not vehicle:
#         flash('vehicle not found!', 'danger')
#         return redirect(url_for('list_vehicle'))
#     if vehicle['img_data']:
#         cursor.execute("UPDATE tbl_vehicle SET img_data = '' WHERE id = %s", (id,))

#     # Delete table use id
#     cursor.execute("DELETE FROM tbl_vehicle WHERE id = %s", (id,))
    
#     conn.commit()
#     cursor.close()
#     flash("vehicle and its data deleted successfully!", "success")
#     return redirect(url_for('list_vehicle'))
@app.route('/add-vehicle', methods=['GET', 'POST'])
@login_required
def add_vehicle():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        title = request.form.get('vtitle')
        img_file = request.files.get('cat_img')  # image file
        ukms = request.form.get('ukms')
        uprice = request.form.get('uprice')
        aprice = request.form.get('aprice')
        ttime = request.form.get('ttime')
        status =  int(request.form.get('status', '0'))
        capcity = request.form.get('capcity')
        size = request.form.get('size')
        description = request.form.get('cdesc')

        # Read the file as binary (BLOB)
        img_data = img_file.read() if img_file and img_file.filename else None

        try:
            cursor.execute("""
                INSERT INTO tbl_vehicle 
                (title, img, status, description, ukms, uprice, aprice, capcity, size, ttime) 
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (title, img_data, status, description, ukms, uprice, aprice, capcity, size, ttime))
            conn.commit()
            flash("Vehicle added successfully!", "success")
        except Exception as e:
            conn.rollback()
            flash(f"Error adding vehicle: {e}", "danger")
        finally:
            cursor.close()
            conn.close()

        return redirect(url_for('list_vehicles'))

    return render_template('add-vehicle.html')

@app.route('/list-vehicles')
@login_required
def list_vehicles():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM tbl_vehicle")
    vehicles = cursor.fetchall()

    for vehicle in vehicles:
        if vehicle['img']:
            vehicle['img'] = base64.b64encode(vehicle['img']).decode('utf-8')

    cursor.close()
    conn.close()

    return render_template('list-vehicle.html', vehicles=vehicles)

@app.route('/edit-vehicle/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_vehicle(id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM tbl_vehicle WHERE id = %s", (id,))
    vehicle = cursor.fetchone()

    if not vehicle:
        flash("Vehicle not found!", "danger")
        return redirect(url_for('list_vehicles'))

    if request.method == 'POST':
        title = request.form.get('vtitle')
        ukms = request.form.get('ukms')
        uprice = request.form.get('uprice')
        aprice = request.form.get('aprice')
        ttime = request.form.get('ttime')
        status = int(request.form.get('status', '0'))
        capcity = request.form.get('capcity')
        size = request.form.get('size')
        description = request.form.get('cdesc')
        img_file = request.files.get('cat_img')

        if img_file and img_file.filename:
            img_data = img_file.read()
        else:
            img_data = vehicle['img']

        cursor.execute("""
            UPDATE tbl_vehicle 
            SET title = %s, img = %s, status = %s, description = %s, ukms = %s,
                uprice = %s, aprice = %s, capcity = %s, size = %s, ttime = %s
            WHERE id = %s
        """, (title, img_data, status, description, ukms, uprice, aprice, capcity, size, ttime, id))
        conn.commit()

        flash("Vehicle updated successfully!", "success")
        return redirect(url_for('list_vehicles'))

    if vehicle['img']:
        vehicle['img'] = base64.b64encode(vehicle['img']).decode('utf-8')

    cursor.close()
    conn.close()
    return render_template('edit-vehicle.html', vehicle=vehicle)

@app.route('/payment-gateways')
@login_required
def payment_gateways():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_payment_list WHERE id != 5")
    records = cursor.fetchall()

    # Convert image BLOB to base64 string
    for row in records:
        if row['img']:
            row['img'] = base64.b64encode(row['img']).decode('utf-8')
        else:
            row['img'] = None

    cursor.close()
    conn.close()

    return render_template('payment-gateway.html', payments=records)

@app.route('/edit-payment/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_payment(id):
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        title = request.form.get('title')
        subtitle = request.form.get('subtitle')
        status = int(request.form.get('status', 0))
        p_show = int(request.form.get('p_show', 0))
        img_file = request.files.get('img')

        img_data = img_file.read() if img_file and img_file.filename else None

        try:
            if img_data:
                # Update with image
                cursor.execute("""
                    UPDATE tbl_payment_list 
                    SET title=%s, subtitle=%s, status=%s, p_show=%s, img=%s
                    WHERE id=%s
                """, (title, subtitle, status, p_show, img_data, id))
            else:
                # Update without image
                cursor.execute("""
                    UPDATE tbl_payment_list 
                    SET title=%s, subtitle=%s, status=%s, p_show=%s
                    WHERE id=%s
                """, (title, subtitle, status, p_show, id))
            conn.commit()
            flash('Payment gateway updated successfully.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error updating payment gateway: {e}', 'danger')
        finally:
            cursor.close()
            conn.close()

        return redirect(url_for('payment_gateways'))

    # GET request – load existing data
    cursor.execute("SELECT * FROM tbl_payment_list WHERE id = %s", (id,))
    payment = cursor.fetchone()
    if payment and payment['img']:
        payment['img'] = base64.b64encode(payment['img']).decode('utf-8')

    cursor.close()
    conn.close()
    return render_template('edit-payment.html', payment=payment)

@app.route('/payoutlist', methods=['GET', 'POST'])
@login_required
def payout_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST' and 'mark_com' in request.form:
        payout_id = request.form.get('request_id')
        payout_method = request.form.get('pby')
        file = request.files['p_proof']

        file_data = file.read() if file and file.filename else None
        update_query = """
            UPDATE payout_setting
            SET proof = %s, p_by = %s, status = %s
            WHERE id = %s
        """
        cursor.execute(update_query, (file_data, payout_method, 'completed', payout_id))
        conn.commit()
        flash('Payout Sent Successfully!!', 'success')
        return redirect(url_for('payout_list'))

    payout_id = request.args.get('payout')
    payout_detail = None

    if payout_id:
        cursor.execute("SELECT * FROM payout_setting WHERE id = %s", (payout_id,))
        payout_detail = cursor.fetchone()

    cursor.execute("SELECT * FROM payout_setting")
    payout_settings = cursor.fetchall()

    riders = {}
    for p in payout_settings:
        cursor.execute("SELECT * FROM tbl_rider WHERE id = %s", (p['vid'],))
        riders[p['id']] = cursor.fetchone()
    
    currency_settings = cursor.execute("SELECT currency FROM tbl_setting")
    conn.close()
    return render_template('payout-list.html',
                           payout_detail=payout_detail,
                           payout_settings=payout_settings,
                           riders=riders, setting = currency_settings)

# @app.route('/add-rider', methods=['GET', 'POST'])
# @login_required
# def add_rider():
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     if request.method == 'POST':
#         form = request.form
#         title = form.get('cname')
#         vehicle_number = form.get('vehicle_id')  
#         vehicle_type = form.get('vehicle_type')  
#         vehicle_subtype = form.get('vehicle_subtype') 
#         dzone = form.get('dzone')
#         status = int(form.get('status', 0))
#         rate = form.get('arate')
#         lcode = form.get('lcode')
#         full_address = form.get('FullAddress')
#         pincode = form.get('pincode')
#         landmark = form.get('landmark')
#         commission = form.get('commission')
#         bank_name = form.get('bname')
#         ifsc = form.get('ifsc')
#         receipt_name = form.get('rname')
#         acc_number = form.get('ano')
#         paypal_id = form.get('paypal')
#         upi_id = form.get('upi')
#         email = form.get('email')
#         password = form.get('password')
#         mobile = form.get('mobile')

#         img_file = request.files.get('cat_img')
#         doc_file = request.files.get('driver_doc') 
#         insurance_file = request.files.get('insurance_doc')
#         vehicle_doc = request.files.get('vehicle_doc')

#         # Check for duplicate email
#         cursor.execute("SELECT id FROM tbl_rider WHERE email = %s", (email,))
#         if cursor.fetchone():
#             flash("Delivery Boy Email Already Used!!", "error")
#             return redirect(url_for('add_rider'))

#         # Read image file
#         img_data = img_file.read() if img_file and img_file.filename else None

#         # Save driver document PDF
#         driver_doc_path = None
#         if doc_file and doc_file.filename.endswith('.pdf'):
#             filename = f"{vehicle_number}_{title.replace(' ', '_')}_driver.pdf"
#             driver_doc_path = os.path.join('static', 'driver_doc', filename)
#             os.makedirs(os.path.dirname(driver_doc_path), exist_ok=True)
#             doc_file.save(driver_doc_path)

#         # Save insurance document PDF
#         insurance_doc_path = None
#         if insurance_file and insurance_file.filename.endswith('.pdf'):
#             filename = f"{vehicle_number}_{title.replace(' ', '_')}_insurance.pdf"
#             insurance_doc_path = os.path.join('static', 'insurance_doc', filename)
#             os.makedirs(os.path.dirname(insurance_doc_path), exist_ok=True)
#             insurance_file.save(insurance_doc_path)

#         # Save vehicle document PDF
#         vehicle_doc_path = None
#         if vehicle_doc and vehicle_doc.filename.endswith('.pdf'):
#             filename = f"{vehicle_number}_{title.replace(' ', '_')}_vehicle.pdf"
#             vehicle_doc_path = os.path.join('static', 'vehicle_doc', filename)
#             os.makedirs(os.path.dirname(vehicle_doc_path), exist_ok=True)
#             vehicle_doc.save(vehicle_doc_path)        

#         try:
#             cursor.execute("""
#                 INSERT INTO tbl_rider 
#                 (vehicle_id, vehicle_type, subtitle, dzone, rimg, status, title, rate, lcode, full_address,
#                  pincode, landmark, commission, bank_name, ifsc, receipt_name, acc_number, paypal_id, upi_id, email, 
#                  password, mobile, driver_doc, insurance_doc, vehicle_doc)
#                 VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,%s,%s,%s) 
#             """, (
#                 vehicle_number, vehicle_type, vehicle_subtype, dzone, img_data, status, title, rate, lcode, full_address,
#                 pincode, landmark, commission, bank_name, ifsc, receipt_name, acc_number, paypal_id, upi_id, email, 
#                 password, mobile, driver_doc_path, insurance_doc_path, vehicle_doc_path
#             ))

#             conn.commit()
#             flash("Delivery Boy Added Successfully!!", "success")
#         except Exception as e:
#             conn.rollback()
#             flash(f"Error adding Delivery Boy: {e}", "danger")
#         finally:
#             cursor.close()
#             conn.close()

#         return redirect(url_for('list_riders'))

#     # Fetch required data for form
#     cursor.execute("SELECT * FROM tbl_vehicle WHERE status=1")
#     vehicles = cursor.fetchall()
#     cursor.execute("SELECT * FROM zones WHERE status=1")
#     zones = cursor.fetchall()
#     cursor.close()
#     conn.close()

#     return render_template('add-rider.html', vehicles=vehicles, zones=zones, edit_mode=False)

# @app.route('/edit-rider/<int:id>', methods=['GET', 'POST'])
# @login_required
# def edit_rider(id):
#     conn = get_db_connection()
#     cursor = conn.cursor()  # Use dict cursor

#     # --- GET: fetch existing rider details ---
#     cursor.execute("SELECT * FROM tbl_rider WHERE id=%s", (id,))
#     data = cursor.fetchone()
#     if not data:
#         flash("Rider not found", "danger")
#         return redirect(url_for("list_rider"))

#     if request.method == 'POST':
#         form = request.form
#         files = request.files

#         # collect form fields
#         update_fields = (
#             form['vehicle_type'], form['vehicle_id'], form['vehicle_subtype'],
#             form['dzone'], form['status'], form['cname'], form['arate'], form['lcode'], 
#             form['FullAddress'], form['pincode'], form['landmark'], form['commission'], 
#             form['bname'], form['ifsc'], form['rname'], form['ano'], form['paypal'], 
#             form['upi'], form['email'], form['password'], form['mobile']
#         )

#         # --- Email validation ---
#         if form['email'] != data['email']:
#             cursor.execute("SELECT id FROM tbl_rider WHERE email=%s", (form['email'],))
#             if cursor.fetchone():
#                 flash("Delivery Boy Email Already Used!!", "error")
#                 return redirect(url_for('edit_rider', id=id))

#         # --- Handle file uploads ---
#         upload_map = {
#             "cat_img": "rimg",
#             "driver_doc": "driver_doc",
#             "vehicle_doc": "vehicle_doc",
#             "insurance_doc": "insurance_doc"
#         }
#         uploaded_files = {}
#         for field, db_col in upload_map.items():
#             file = files.get(field)
#             if file and file.filename != "" and allowed_file(file.filename):
#                 filename = str(int(time.time())) + "_" + secure_filename(file.filename)
#                 filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
#                 file.save(filepath)
#                 uploaded_files[db_col] = filepath
#         if data and data['rimg']:
#             data['rimg_base64'] = base64.b64encode(data['rimg']).decode('utf-8')
#         else:
#             data['rimg_base64'] = None

#         # --- Build query dynamically depending on uploaded files ---
#         set_clauses = """
#             vehicle_type=%s, vehicle_id=%s, subtitle=%s,
#             dzone=%s, status=%s, title=%s, rate=%s, lcode=%s,
#             full_address=%s, pincode=%s, landmark=%s, commission=%s,
#             bank_name=%s, ifsc=%s, receipt_name=%s, acc_number=%s,
#             paypal_id=%s, upi_id=%s, email=%s, password=%s, mobile=%s
#         """
#         values = list(update_fields)

#         # add uploaded docs
#         for db_col, filepath in uploaded_files.items():
#             set_clauses += f", {db_col}=%s"
#             values.append(filepath)

#         query = f"UPDATE tbl_rider SET {set_clauses} WHERE id=%s"
#         values.append(id)

#         cursor.execute(query, tuple(values))
#         conn.commit()

#         flash('Delivery Boy Updated Successfully!!', 'success')
#         return redirect(url_for('list_riders'))

#     # --- GET response: render edit form ---
#     cursor.execute("SELECT * FROM tbl_vehicle WHERE status=1")
#     vehicles = cursor.fetchall()
#     cursor.execute("SELECT * FROM zones WHERE status=1")
#     zones = cursor.fetchall()

#     cursor.close()
#     conn.close()

#     return render_template('edit-rider.html', data=data, vehicles=vehicles, zones=zones, edit_mode=True)

# @app.route('/list-rider')
# @login_required
# def list_riders():
#     conn = get_db_connection()
#     cursor = conn.cursor()
#     cursor.execute("SELECT * FROM tbl_rider")
#     riders = cursor.fetchall()

#     cursor.close()
#     conn.close()

#     # Convert image BLOB to Base64 string
#     for delivery_boy in riders:
#         if delivery_boy['rimg']:
#             delivery_boy['rimg'] = 'data:image/png;base64,' + base64.b64encode(delivery_boy['rimg']).decode('utf-8')
#         else:
#             delivery_boy['rimg'] = None

#     return render_template('list-rider.html', riders=riders)
# added for popup 
@app.route('/add-rider', methods=['GET', 'POST'])
def add_rider():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        form = request.form
        title = form.get('cname')
        vehicle_number = form.get('vehicle_id')  
        vehicle_type = form.get('vehicle_type')  
        vehicle_subtype = form.get('vehicle_subtype') 
        dzone = form.get('dzone')
        status = int(form.get('status', 0))
        rate = form.get('arate')
        lcode = form.get('lcode')
        full_address = form.get('FullAddress')
        pincode = form.get('pincode')
        landmark = form.get('landmark')
        commission = form.get('commission')
        bank_name = form.get('bname')
        ifsc = form.get('ifsc')
        receipt_name = form.get('rname')
        acc_number = form.get('ano')
        paypal_id = form.get('paypal')
        upi_id = form.get('upi')
        email = form.get('email')
        password = form.get('password')
        mobile = form.get('mobile')

        img_file = request.files.get('cat_img')
        doc_file = request.files.get('driver_doc') 
        insurance_file = request.files.get('insurance_doc')
        vehicle_doc = request.files.get('vehicle_doc')

        # Check for duplicate email
        cursor.execute("""
                INSERT INTO tbl_rider 
                (vehicle_id, vehicle_type, subtitle, dzone, rimg, status, title, rate, lcode, full_address,
                 pincode, landmark, commission, bank_name, ifsc, receipt_name, acc_number, paypal_id, upi_id, email, 
                 password, mobile, driver_doc, insurance_doc, vehicle_doc)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,%s,%s,%s) 
            """, (
                vehicle_number, vehicle_type, vehicle_subtype, dzone, img_data, status, title, rate, lcode, full_address,
                pincode, landmark, commission, bank_name, ifsc, receipt_name, acc_number, paypal_id, upi_id, email, 
                password, mobile, driver_doc_path, insurance_doc_path, vehicle_doc_path
            ))

        conn.commit()
        flash("Delivery Boy Added Successfully!!", "success")
        conn.rollback()
        
        cursor.close()
            

        return redirect(url_for('list_riders'))

    # Fetch required data for form
    #cursor.execute("SELECT * FROM tbl_vehicle WHERE status=1")
    #vehicles = cursor.fetchall()
    #cursor.execute("SELECT * FROM zones WHERE status=1")
    #zones = cursor.fetchall()
    #cursor.close()
    

    return render_template('list_rider_popup.html', vehicles=vehicles, zones=zones, edit_mode=False)

@app.route('/edit-rider/<int:id>', methods=['GET', 'POST'])
def edit_rider(id):
    conn = get_db_connection()
    cursor = conn.cursor()  # Use dict cursor

    # --- GET: fetch existing rider details ---
    cursor.execute("SELECT * FROM tbl_rider WHERE id=%s", (id,))
    data = cursor.fetchone()
    if not data:
        flash("Rider not found", "danger")
        return redirect(url_for("list_rider"))

    if request.method == 'POST':
        form = request.form
        files = request.files

        # collect form fields
        update_fields = (
            form['vehicle_type'], form['vehicle_id'], form['vehicle_subtype'],
            form['dzone'], form['status'], form['cname'], form['arate'], form['lcode'], 
            form['FullAddress'], form['pincode'], form['landmark'], form['commission'], 
            form['bname'], form['ifsc'], form['rname'], form['ano'], form['paypal'], 
            form['upi'], form['email'], form['password'], form['mobile']
        )

        # --- Email validation ---
        if form['email'] != data['email']:
            cursor.execute("SELECT id FROM tbl_rider WHERE email=%s", (form['email'],))
            if cursor.fetchone():
                flash("Delivery Boy Email Already Used!!", "error")
                return redirect(url_for('edit_rider', id=id))

        # --- Handle file uploads ---
        upload_map = {
            "cat_img": "rimg",
            "driver_doc": "driver_doc",
            "vehicle_doc": "vehicle_doc",
            "insurance_doc": "insurance_doc"
        }
        uploaded_files = {}
        for field, db_col in upload_map.items():
            file = files.get(field)
            if file and file.filename != "" and allowed_file(file.filename):
                filename = str(int(time.time())) + "_" + secure_filename(file.filename)
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(filepath)
                uploaded_files[db_col] = filepath
        if data and data['rimg']:
            data['rimg_base64'] = base64.b64encode(data['rimg']).decode('utf-8')
        else:
            data['rimg_base64'] = None

        # --- Build query dynamically depending on uploaded files ---
        set_clauses = """
            vehicle_type=%s, vehicle_id=%s, subtitle=%s,
            dzone=%s, status=%s, title=%s, rate=%s, lcode=%s,
            full_address=%s, pincode=%s, landmark=%s, commission=%s,
            bank_name=%s, ifsc=%s, receipt_name=%s, acc_number=%s,
            paypal_id=%s, upi_id=%s, email=%s, password=%s, mobile=%s
        """
        values = list(update_fields)

        # add uploaded docs
        for db_col, filepath in uploaded_files.items():
            set_clauses += f", {db_col}=%s"
            values.append(filepath)

        query = f"UPDATE tbl_rider SET {set_clauses} WHERE id=%s"
        values.append(id)

        cursor.execute(query, tuple(values))
        conn.commit()

        flash('Delivery Boy Updated Successfully!!', 'success')
        return redirect(url_for('list_riders'))

    # --- GET response: render edit form ---
    cursor.execute("SELECT * FROM tbl_vehicle WHERE status=1")
    vehicles = cursor.fetchall()
    cursor.execute("SELECT * FROM zones WHERE status=1")
    zones = cursor.fetchall()

    cursor.close()
   

    return render_template('list_rider_popup.html', data=data, vehicles=vehicles, zones=zones, edit_mode=True)

@app.route('/list-rider')
def list_riders():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_rider")
    riders = cursor.fetchall()

    cursor.close()
   

    # Convert image BLOB to Base64 string
    for delivery_boy in riders:
        if delivery_boy['rimg']:
            delivery_boy['rimg'] = 'data:image/png;base64,' + base64.b64encode(delivery_boy['rimg']).decode('utf-8')
        else:
            delivery_boy['rimg'] = None

    return render_template('list_rider_popup.html', riders=riders)

# ended popup 888888888888888888
@app.route('/manage_cash/<int:cid>', methods=['GET', 'POST'])
@login_required
def manage_cash(cid):
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        remain = float(request.form['remain'])
        rcash = float(request.form['rcash'])
        message = request.form['message']

        if remain == 0:
            flash("Remain amount is zero. Cannot collect cash.", "error")
            return redirect(url_for('list_riders'))

        if rcash > remain:
            flash("Received amount cannot be greater than remaining.", "error")
            return redirect(url_for('list_riders'))

        cursor.execute("INSERT INTO tbl_cash (rid, message, amt, pdate) VALUES (%s, %s, %s, %s)",
                       (cid, message, rcash, datetime.now()))
        conn.commit()
        flash("Cash added successfully!", "success")
        return redirect(url_for('list_riders'))

    # Calculate remaining balance
    cursor.execute("SELECT COALESCE(SUM(o_total), 0) as full_total FROM tbl_order WHERE o_status='Completed' AND p_method_id=2 AND rid=%s", (cid,))
    order_total = cursor.fetchone()['full_total']

    cursor.execute("SELECT COALESCE(SUM(total), 0) as full_total FROM tbl_packer_mover WHERE status='Completed' AND p_method_id=2 AND rid=%s", (cid,))
    logistics_total = cursor.fetchone()['full_total']

    cursor.execute("SELECT COALESCE(SUM(total), 0) as full_total FROM tbl_parcel WHERE status='Completed' AND p_method_id=2 AND rid=%s", (cid,))
    parcel_total = cursor.fetchone()['full_total']

    cursor.execute("SELECT COALESCE(SUM(amt), 0) as full_payouts FROM tbl_cash WHERE rid=%s", (cid,))
    paid_out = cursor.fetchone()['full_payouts']

    remaining_cash = round((order_total + logistics_total + parcel_total) - paid_out, 2)

    return render_template('manage-cash.html', cid=cid, remaining_cash=remaining_cash)

@app.route('/cash_log/<int:hid>')
@login_required
def cash_log(hid):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_rider WHERE id=%s", (hid,))
    rider = cursor.fetchone()

    cursor.execute("SELECT * FROM tbl_cash WHERE rid=%s", (hid,))
    cash_logs = cursor.fetchall()

    return render_template('cash-log.html', rider=rider, cash_logs=cash_logs)

@app.route('/list-settings')
@login_required
def list_settings():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_setting")
    setting_details = cursor.fetchall()

    cursor.close()
    conn.close()

    # Convert image BLOB to Base64 string
    for setting in setting_details:
        if setting['weblogo']:
            setting['weblogo'] = 'data:image/png;base64,' + base64.b64encode(setting['weblogo']).decode('utf-8')
        else:
            setting['weblogo'] = None

    return render_template('list-settings.html', setting=setting)

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if request.method == 'POST':
        # Get form data
        webname = request.form.get('webname')
        currency = request.form.get('currency')
        timezone = request.form.get('timezone')
        smobile = request.form.get('smobile')
        semail = request.form.get('semail')
        gkey = request.form.get('gkey')
        vehiid = request.form.get('vehiid')
        couvid = request.form.get('couvid')
        kglimit = request.form.get('kglimit')
        kgprice = request.form.get('kgprice')
        pdboy = request.form.get('pdboy')
        one_key = request.form.get('one_key')
        one_hash = request.form.get('one_hash')
        d_key = request.form.get('d_key')
        d_hash = request.form.get('d_hash')
        scredit = request.form.get('scredit')
        rcredit = request.form.get('rcredit')
        sms_type = request.form.get('sms_type')
        auth_key = request.form.get('auth_key')
        otp_id = request.form.get('otp_id')
        acc_id = request.form.get('acc_id')
        auth_token = request.form.get('auth_token')
        twilio_number = request.form.get('twilio_number')
        otp_auth = request.form.get('otp_auth')

        # Handle file upload
        weblogo = request.files.get('weblogo')
        file_data = None
        if weblogo and allowed_file(weblogo.filename):
            file_data = weblogo.read()
        else:
            file_data = None
        # Update SQL and values
        if file_data:
            sql = """
            UPDATE tbl_setting SET webname=%s, currency=%s, timezone=%s, smobile=%s, semail=%s, gkey=%s,
                vehiid=%s, couvid=%s, kglimit=%s, kgprice=%s, pdboy=%s, one_key=%s, one_hash=%s,
                d_key=%s, d_hash=%s, scredit=%s, rcredit=%s, sms_type=%s, auth_key=%s, otp_id=%s,
                acc_id=%s, auth_token=%s, twilio_number=%s, otp_auth=%s, weblogo=%s
            WHERE id=1
            """
            values = [
                webname, currency, timezone, smobile, semail, gkey, vehiid, couvid, kglimit,
                kgprice, pdboy, one_key, one_hash, d_key, d_hash, scredit, rcredit, sms_type,
                auth_key, otp_id, acc_id, auth_token, twilio_number, otp_auth, file_data
            ]
        else:
            sql = """
            UPDATE tbl_setting SET webname=%s, currency=%s, timezone=%s, smobile=%s, semail=%s, gkey=%s,
                vehiid=%s, couvid=%s, kglimit=%s, kgprice=%s, pdboy=%s, one_key=%s, one_hash=%s,
                d_key=%s, d_hash=%s, scredit=%s, rcredit=%s, sms_type=%s, auth_key=%s, otp_id=%s,
                acc_id=%s, auth_token=%s, twilio_number=%s, otp_auth=%s
            WHERE id=1
            """
            values = [
                webname, currency, timezone, smobile, semail, gkey, vehiid, couvid, kglimit,
                kgprice, pdboy, one_key, one_hash, d_key, d_hash, scredit, rcredit, sms_type,
                auth_key, otp_id, acc_id, auth_token, twilio_number, otp_auth
            ]

        cursor.execute(sql, values)
        conn.commit()
        flash('Settings updated successfully!', 'success')
        return redirect(url_for('dashboard'))

    # GET data
    cursor.execute("SELECT * FROM tbl_setting WHERE id = 1")
    data = cursor.fetchone()
        # Convert weblogo to base64 if it exists
    if data and data['weblogo']:
        data['logo_base64'] = base64.b64encode(data['weblogo']).decode('utf-8')
    else:
        data['logo_base64'] = None
    cursor.execute("SELECT id, title FROM tbl_vehicle WHERE status = 1")
    vehicles = cursor.fetchall()
    timezones = [tz for tz in pytz.all_timezones]

    return render_template('settings.html', settings=data, vehicles=vehicles, timezones=timezones)

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        cursor.execute("UPDATE admin SET username=%s, password=%s WHERE id=1", (username, password))
        conn.commit()
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('dashboard'))

    cursor.execute("SELECT * FROM admin WHERE id=1")
    data = cursor.fetchone()
    conn.close()
    return render_template('profile.html', data=data)

def web_logo():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT weblogo FROM tbl_setting WHERE id = 1")
    row = cursor.fetchone()
    conn.close()
    if row and row['weblogo']:
        return base64.b64encode(row['weblogo']).decode('utf-8')
    return None

# Register the function globally in Jinja
@app.context_processor
def inject_logo():
    return dict(web_logo=web_logo)

@app.route('/logistic-details', methods=['POST'])
@login_required
def logistic_details():
    pid = request.form.get('pid')
    conn = get_db_connection()

    # Fetch logistics data
    c = conn.execute('SELECT * FROM tbl_packer_mover WHERE id = ?', (pid,)).fetchone()
    udata = conn.execute('SELECT * FROM tbl_user WHERE id = ?', (c['uid'],)).fetchone()
    pdata = conn.execute('SELECT * FROM tbl_payment_list WHERE id = ?', (c['p_method_id'],)).fetchone()
    vdata = conn.execute('SELECT * FROM tbl_vehicle WHERE id = ?', (c['vehicleid'],)).fetchone()
    rdata = None
    if c['rid'] != 0:
        rdata = conn.execute('SELECT * FROM tbl_rider WHERE id = ?', (c['rid'],)).fetchone()

    # Optional config or currency symbol
    set_config = {'currency': '₹'}  # or fetch from DB/config file

    return render_template('logistic-details.html', pid=pid, c=c, udata=udata, pdata=pdata, vdata=vdata, rdata=rdata, set=set_config)

@app.route('/order-details', methods=['POST'])
@login_required
def order_details():
    pid = request.form.get('pid')
    connection = get_db_connection()
    
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM tbl_packer_mover WHERE id=%s", (pid,))
            c = cursor.fetchone()

            cursor.execute("SELECT * FROM tbl_user WHERE id=%s", (c['uid'],))
            udata = cursor.fetchone()

            cursor.execute("SELECT * FROM tbl_payment_list WHERE id=%s", (c['p_method_id'],))
            pdata = cursor.fetchone()

            cursor.execute("SELECT * FROM tbl_vehicle WHERE id=%s", (c['vehicleid'],))
            vdata = cursor.fetchone()

            rdata = {}
            if c['rid'] != 0:
                cursor.execute("SELECT * FROM tbl_rider WHERE id=%s", (c['rid'],))
                rdata = cursor.fetchone()

        return render_template(
            'order-details.html',
            pid=pid,
            c=c,
            udata=udata,
            pdata=pdata,
            vdata=vdata,
            rdata=rdata,
            currency="₹"  # replace with actual currency from your settings
        )

    finally:
        connection.close()

################ZONE MANAGER#############
def get_order_status_zoneid(status, zone_id):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT COUNT(*) as total FROM tbl_order WHERE dzone = %s AND o_status = %s",
        (zone_id, status)
    )
    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page

    cursor.execute(
        "SELECT id, o_status, dzone FROM tbl_order WHERE dzone = %s AND o_status = %s LIMIT %s OFFSET %s",
        (zone_id, status, per_page, offset)
    )
    orders = cursor.fetchall()

    for i, order in enumerate(orders, start=offset + 1):
        order["sr_no"] = i
        order["status"] = status

    cursor.close()
    conn.close()
    return orders, page, total_pages

@app.route("/zone-pending-order")
@login_required
def pending_orders_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400
        orders, page, total_pages = get_order_status_zoneid('Pending', zone_id)
    else:
        orders, page, total_pages = get_order_status_zoneid('Pending', None)

    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-process-order")
@login_required
def process_orders_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400
        orders, page, total_pages = get_order_status_zoneid('Processing', zone_id)
    else:
        # If admin, optionally allow viewing all pending orders across zones
        orders, page, total_pages = get_order_status_zoneid('Processing', None)    
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-onroute-order")
@login_required
def onroute_orders_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400
        orders, page, total_pages = get_order_status_zoneid('On Route', zone_id)
    else:
        # If admin, optionally allow viewing all pending orders across zones
        orders, page, total_pages = get_order_status_zoneid('On Route', None)    
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-completed-order")
@login_required
def completed_orders_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400
        orders, page, total_pages = get_order_status_zoneid('Completed', zone_id)
    else:
        # If admin, optionally allow viewing all pending orders across zones
        orders, page, total_pages = get_order_status_zoneid('Completed', None)     
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-cancel-order")
@login_required
def cancel_orders_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400
        orders, page, total_pages = get_order_status_zoneid('Cancelled', zone_id)
    else:
        # If admin, optionally allow viewing all pending orders across zones
        orders, page, total_pages = get_order_status_zoneid('Cancelled', None)  
    
    return render_template("pending_order.html", orders=orders, page=page, total_pages=total_pages)

# Helper: Get packer and movers order by Status
def get_packer_movers_order_status_zone(status, zone_id):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as total FROM tbl_packer_mover WHERE dzone = %s AND status = %s ", (zone_id, status,))
    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page
    cursor.execute("SELECT id, status, dzone FROM tbl_packer_mover WHERE dzone = %s AND status = %s LIMIT %s OFFSET %s", (zone_id, status, per_page, offset))
    orders = cursor.fetchall()
    for i, order in enumerate(orders, start=offset + 1):
        order["sr_no"] = i
        order["status"] = status
    cursor.close()
    conn.close()
    return orders, page, total_pages

# packer_mover oder routes
@app.route("/zone-pending-packer-movers")
@login_required
def pending_packer_movers_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400    
    orders, page, total_pages = get_packer_movers_order_status_zone('Pending', zone_id)
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-process-packer-movers")
@login_required
def process_packer_movers_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400    
    orders, page, total_pages = get_packer_movers_order_status_zone('Processing', zone_id)
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-onroute-packer-movers")
@login_required
def onroute_packer_movers_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400    
    orders, page, total_pages = get_packer_movers_order_status_zone('On Route', zone_id)
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-completed-packer-movers")
@login_required
def completed_packer_movers_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400    
    orders, page, total_pages = get_packer_movers_order_status_zone('Completed', zone_id)
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-cancel-packer-movers")
@login_required
def cancel_packer_movers_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400    
    orders, page, total_pages = get_packer_movers_order_status_zone('Cancelled', zone_id)
    return render_template("packer_movers.html", orders=orders, page=page, total_pages=total_pages)

# Helper: Get parcel order by Status
def get_parcel_order_status_zone(status, zone_id):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as total FROM tbl_parcel WHERE dzone = %s status = %s", (zone_id, status,))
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
@app.route("/zone-pending-parcel")
@login_required
def pending_parcel_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400    
    orders, page, total_pages = get_packer_movers_order_status_zone('Pending', zone_id)
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-process-parcel")
@login_required
def process_parcel_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400
    orders, page, total_pages = get_packer_movers_order_status_zone('Processing', zone_id)
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-onroute-parcel")
@login_required
def onroute_parcel_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400    
    orders, page, total_pages = get_packer_movers_order_status_zone('On Route', zone_id)
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-completed-parcel")
@login_required
def completed_parcel_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400    
    orders, page, total_pages = get_packer_movers_order_status_zone('Completed', zone_id)
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/zone-cancel-parcel")
@login_required
def cancel_parcel_zone():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400    
    orders, page, total_pages = get_packer_movers_order_status_zone('Cancelled', zone_id)
    return render_template("parcel.html", orders=orders, page=page, total_pages=total_pages)

@app.route('/manager-dashboard')
@login_required
def manager_dashboard():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    if session['ltype'] == 'manager':
        zone_id = session.get('zone_id')
        if not zone_id:
            return "Zone ID not found for manager.", 400

    # Corrected SQL with parameter substitution
    sql = """
        SELECT
            SUM(status = 'Pending') AS total_pending,
            SUM(status = 'Processing') AS total_process,
            SUM(status = 'Completed') AS total_completed,
            SUM(status = 'Cancelled') AS total_canceled,
            SUM(status = 'On Route') AS total_onroute
        FROM (
            SELECT o_status AS status FROM tbl_order WHERE dzone = %s
            UNION ALL
            SELECT status FROM tbl_packer_mover WHERE dzone = %s
            UNION ALL
            SELECT status FROM tbl_parcel WHERE dzone = %s
        ) AS all_statuses
    """
    cursor.execute(sql, (zone_id, zone_id, zone_id))
    result = cursor.fetchone()

    pending = result['total_pending'] or 0
    process = result['total_process'] or 0
    completed = result['total_completed'] or 0
    canceled = result['total_canceled'] or 0
    onroute = result['total_onroute'] or 0

    cursor.close()
    conn.close()

    dashboard_cards = [
        {'label': 'Total Pending Order', 'value': pending, 'icon': 'fas fa-shopping-cart', 'bg': 'bg-info', 'url': '/pending-order'},
        {'label': 'Total Process Order', 'value': process, 'icon': 'fas fa-cogs', 'bg': 'bg-info', 'url': '/process-order'},
        {'label': 'Total On Route Order', 'value': onroute, 'icon': 'fas fa-route', 'bg': 'bg-warning', 'url': '/onroute-order'},
        {'label': 'Total Complete Order', 'value': completed, 'icon': 'fas fa-check-circle', 'bg': 'bg-success', 'url': '/completed-order'},
        {'label': 'Total Cancelled Order', 'value': canceled, 'icon': 'fas fa-times-circle', 'bg': 'bg-danger', 'url': '/cancel-order'},
    ]

    return render_template("dashboard.html", dashboard_cards=dashboard_cards)

@app.route("/assign-delivery/<int:order_id>")
@login_required
def assign_delivery(order_id):
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    conn = get_db_connection()
    cursor = conn.cursor()

    user_type = session.get('ltype')
    zone_id = session.get('zone_id')

    # Use status = 1 (int) instead of 'Completed'
    if user_type == 'admin':
        cursor.execute("SELECT id, title FROM tbl_rider WHERE status = %s", (1,))
    elif user_type == 'manager' and zone_id:
        cursor.execute("SELECT id, title FROM tbl_rider WHERE status = %s AND dzone = %s", (1, zone_id))
    else:
        return "Invalid session data", 400

    riders = cursor.fetchall()

    cursor.execute("SELECT * FROM tbl_order WHERE id = %s", (order_id,))
    order = cursor.fetchone()
    
    cursor.close()
    conn.close()

    if not order:
        return "Order not found", 404

    return render_template("assign-order.html", riders=riders, order=order)

@app.route("/assign-rider", methods=["POST"])
@login_required
def assign_rider():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    order_id = request.form.get("order_id")
    rider_id = request.form.get("rider_id")

    if not order_id or not rider_id:
        return "Missing data", 400

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # Update order o_status to 'Processing' and assign rider_id
        cursor.execute("""
            UPDATE tbl_order 
            SET o_status = %s, rider_id = %s 
            WHERE id = %s
        """, ("Processing", rider_id, order_id))

        # Set rider's rstatus to 0 (assigned/unavailable)
        cursor.execute("""
            UPDATE tbl_rider 
            SET rstatus = %s 
            WHERE id = %s
        """, (0, rider_id))

        conn.commit()

    except Exception as e:
        conn.rollback()
        return f"Error occurred: {e}", 500

    finally:
        cursor.close()
        conn.close()

    return redirect(url_for('process_orders_zone')) 

@app.route("/assign-delivery-post", methods=["POST"])
@login_required
def assign_delivery_post():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    order_id = request.form.get("order_id")
    rider_id = request.form.get("rider_id")

    if not order_id or not rider_id:
        return "Missing data", 400

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # Change order o_status to 'Processing'
        cursor.execute("UPDATE tbl_order SET o_status = %s WHERE id = %s", ("Processing", order_id))

        # Change rider rstatus to 0 (unavailable)
        cursor.execute("UPDATE tbl_rider SET rstatus = %s WHERE id = %s", (0, rider_id))

        conn.commit()

    except Exception as e:
        conn.rollback()
        return f"Error: {e}", 500

    finally:
        cursor.close()
        conn.close()

    # Redirect back to the previous page or dashboard
    return redirect(url_for("dashboard"))  # Change to your actual previous page route

def get_order_status_zoneid_cat(status, zone_id, all_status):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db_connection()
    cursor = conn.cursor()

    # Count query
    if zone_id:
        if all_status:
            cursor.execute(
                "SELECT COUNT(*) as total FROM tbl_cab WHERE dzone = %s",
                (zone_id,)
            )
        else:
            cursor.execute(
                "SELECT COUNT(*) as total FROM tbl_cab WHERE dzone = %s AND ord_status = %s",
                (zone_id, status)
            )
    else:
        if all_status:
            cursor.execute("SELECT COUNT(*) as total FROM tbl_cab")
        else:
            cursor.execute(
                "SELECT COUNT(*) as total FROM tbl_cab WHERE ord_status = %s",
                (status)
            )

    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page

    # Data query
    if zone_id:
        if all_status:
            cursor.execute(
                "SELECT id, ord_status, dzone, uid FROM tbl_cab WHERE dzone = %s LIMIT %s OFFSET %s",
                (zone_id, per_page, offset)
            )
        else:
            cursor.execute(
                "SELECT id, ord_status, dzone, uid FROM tbl_cab WHERE dzone = %s AND ord_status = %s LIMIT %s OFFSET %s",
                (zone_id, status, per_page, offset)
            )
    else:
        if all_status:
            cursor.execute(
                "SELECT id, ord_status, dzone, uid FROM tbl_cab LIMIT %s OFFSET %s",
                (per_page, offset)
            )
        else:
            cursor.execute(
                "SELECT id, ord_status, dzone, uid FROM tbl_cab WHERE ord_status = %s LIMIT %s OFFSET %s",
                (status, per_page, offset)
            )

    orders = cursor.fetchall()

    for i, order in enumerate(orders, start=offset + 1):
        order["sr_no"] = i
        order["status"] = order["ord_status"]
        # order["customer_name"] = get_customer_name(order["uid"])  # Optional

    cursor.close()
    conn.close()
    return orders, page, total_pages

@app.route("/all-cab-orders")
@login_required
def all_cab_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session.get('ltype') == 'manager' else None
    selected_status = request.args.get('status', '')  # get status from query param

    # if no status selected, show all
    if selected_status:
        orders, page, total_pages = get_order_status_zoneid_cat(selected_status, zone_id, all_status=False)
    else:
        orders, page, total_pages = get_order_status_zoneid_cat(None, zone_id, all_status=True)

    print("orders",orders)

    return render_template("cab-order.html", orders=orders, page=page, total_pages=total_pages, selected_status=selected_status)

@app.route("/pending-cab")
@login_required
def pending_cab_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    orders, page, total_pages = get_order_status_zoneid_cat('Pending', zone_id, all_status=False)
    return render_template("cab-pending-order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/process-cab")
@login_required
def processing_cab_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    orders, page, total_pages = get_order_status_zoneid_cat('Processing', zone_id, all_status=False)
    return render_template("cab-pending-order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/onroute-cab")
@login_required
def onroute_cab_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    orders, page, total_pages = get_order_status_zoneid_cat('On Route', zone_id, all_status=False)
    return render_template("cab-pending-order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/completed-cab")
@login_required
def completed_cab_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    orders, page, total_pages = get_order_status_zoneid_cat('Completed', zone_id, all_status=False)
    return render_template("cab-pending-order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/cancel-cab")
@login_required
def cancelled_cab_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    orders, page, total_pages = get_order_status_zoneid_cat('Cancelled', zone_id, all_status=False)
    return render_template("cab-pending-order.html", orders=orders, page=page, total_pages=total_pages)

# Helper: ad-campaigns
def get_ad_campaigns_by_status_zone(status, zone_id, all_status):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db_connection()
    cursor = conn.cursor()

    # Count query
    if zone_id:
        if all_status:
            cursor.execute("SELECT COUNT(*) as total FROM tbl_ad_campaign WHERE zone_id = %s", (zone_id,))
        else:
            cursor.execute("SELECT COUNT(*) as total FROM tbl_ad_campaign WHERE zone_id = %s AND campaign_status = %s", (zone_id, status))
    else:
        if all_status:
            cursor.execute("SELECT COUNT(*) as total FROM tbl_ad_campaign")
        else:
            cursor.execute("SELECT COUNT(*) as total FROM tbl_ad_campaign WHERE campaign_status = %s", (status,))

    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page

    # Data query
    if zone_id:
        if all_status:
            cursor.execute("SELECT * FROM tbl_ad_campaign WHERE zone_id = %s LIMIT %s OFFSET %s", (zone_id, per_page, offset))
        else:
            cursor.execute("SELECT * FROM tbl_ad_campaign WHERE zone_id = %s AND campaign_status = %s LIMIT %s OFFSET %s", (zone_id, status, per_page, offset))
    else:
        if all_status:
            cursor.execute("SELECT * FROM tbl_ad_campaign LIMIT %s OFFSET %s", (per_page, offset))
        else:
            cursor.execute("SELECT * FROM tbl_ad_campaign WHERE campaign_status = %s LIMIT %s OFFSET %s", (status, per_page, offset))

    campaigns = cursor.fetchall()

    for i, camp in enumerate(campaigns, start=offset + 1):
        camp["sr_no"] = i

    cursor.close()
    conn.close()
    return campaigns, page, total_pages

@app.route("/all-ad-campaigns")
@login_required
def all_ad_campaigns():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session.get('ltype') == 'manager' else None
    selected_status = request.args.get('status', '')  # from query param

    if selected_status:
        campaigns, page, total_pages = get_ad_campaigns_by_status_zone(selected_status, zone_id, all_status=False)
    else:
        campaigns, page, total_pages = get_ad_campaigns_by_status_zone(None, zone_id, all_status=True)

    return render_template("ad-campaigns.html", campaigns=campaigns, page=page, total_pages=total_pages, selected_status=selected_status)

@app.route("/pending-campaigns")
@login_required
def pending_ad_campaigns():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    campaigns, page, total_pages = get_ad_campaigns_by_status_zone('pending', zone_id, all_status=False)
    return render_template("ad-campaign-status.html", campaigns=campaigns, page=page, total_pages=total_pages)

@app.route("/processing-campaigns")
@login_required
def processing_ad_campaigns():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    campaigns, page, total_pages = get_ad_campaigns_by_status_zone('Processing', zone_id, all_status=False)
    return render_template("ad-campaign-status.html", campaigns=campaigns, page=page, total_pages=total_pages)

@app.route("/onroute-campaigns")
@login_required
def onroute_ad_campaigns():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    campaigns, page, total_pages = get_ad_campaigns_by_status_zone('On Route', zone_id, all_status=False)
    return render_template("ad-campaign-status.html", campaigns=campaigns, page=page, total_pages=total_pages)

@app.route("/completed-campaigns")
@login_required
def completed_ad_campaigns():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    campaigns, page, total_pages = get_ad_campaigns_by_status_zone('Completed', zone_id, all_status=False)
    return render_template("ad-campaign-status.html", campaigns=campaigns, page=page, total_pages=total_pages)

@app.route("/cancelled-campaigns")
@login_required
def cancelled_ad_campaigns():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    campaigns, page, total_pages = get_ad_campaigns_by_status_zone('Cancelled', zone_id, all_status=False)
    return render_template("ad-campaign-status.html", campaigns=campaigns, page=page, total_pages=total_pages)

# coupon
#Added for popup 88888888888888888888888888
@app.route('/add-coupon', methods=['GET','POST'])
def add_coupon():
    conn = get_db_connection()
    if request.method=='POST':
       file = request.files.get('coupon_image')
       if file and allowed_file(file.filename):
             # Read the file as binary data
              file_data = file.read()
       else:
              file_data = None
       description = request.form.get('coupon_desc')
       value = request.form.get('coupon_value')
       title = request.form.get('coupon_title')
       status = int(request.form.get('coupon_code_status', '0'))
       ctitle = request.form.get('coupon_ctitle')
       min_amt = request.form.get('coupon_min_amount')
       subtitle = request.form.get('coupon_subtitle')
       expired_date = request.form.get('coupon_expired_date') 
            
            
       cursor = conn.cursor()#connecting to my sql

       query = '''
              INSERT INTO tbl_scoupon(c_img, cdate,c_desc,c_value,c_title,status,ctitle,min_amt,subtitle)
             VALUES ( %s, %s,%s,%s,%s,%s,%s,%s,%s)
          '''
       cursor.execute(query, (file_data,expired_date,description,value,title,status, ctitle,min_amt,subtitle))
       conn.commit()#save the action
       cursor.close()#close the db
       flash('Your code was added successfully!', 'success')
    return redirect(url_for('list_coupon'))

@app.route('/list-coupon',methods=['GET','POST'])
def list_coupon():
         conn = get_db_connection()
         cursor = conn.cursor()
         today = date.today()
         cursor = conn.cursor()
         cursor.execute("SELECT * FROM tbl_scoupon")
         coupons = cursor.fetchall()
         if coupons:
             cursor.execute("""UPDATE tbl_scoupon SET status = 0 WHERE cdate <= curdate() AND status != 0 """)
             conn.commit()
         cursor.close()
         return render_template('list_coupon.html', coupon=coupons)

@app.route('/edit-coupon/<int:id>', methods=['GET', 'POST'])
def edit_coupon_code(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_scoupon WHERE id = %s", (id,))
    coupon = cursor.fetchone()

    if not coupon:
        flash('Coupon not found!', 'danger')
        return redirect(url_for('list_coupon'))

    if request.method == 'POST':
        file = request.files.get('coupon_image')
        description = request.form.get('coupon_desc')
        value = request.form.get('coupon_value')
        title = request.form.get('coupon_title')
        status = int(request.form.get('coupon_code_status', '0'))
        ctitle = request.form.get('coupon_ctitle')
        min_amt = request.form.get('coupon_min_amount')
        subtitle = request.form.get('coupon_subtitle')
        expired_date = request.form.get('coupon_expired_date')
        if file:
            
       
         cursor.execute("""
            UPDATE tbl_scoupon SET c_img=%s, cdate=%s, c_desc=%s, c_value=%s, c_title=%s,status=%s, ctitle=%s, min_amt=%s, subtitle=%s
            WHERE id=%s
            
        """, (
            file, expired_date, description, value, title,
            status, ctitle, min_amt, subtitle, id
        ))
        else:
            cursor.execute("""
            UPDATE tbl_scoupon SET  cdate=%s, c_desc=%s, c_value=%s, c_title=%s,status=%s, ctitle=%s, min_amt=%s, subtitle=%s
            WHERE id=%s
            
        """, (
            expired_date, description, value, title,
            status, ctitle, min_amt, subtitle, id
        ))

        conn.commit()
        flash("Coupon updated successfully!", "success")
        return redirect(url_for('list_coupon'))
    
    
    cursor.close()
    return render_template('list_coupon.html', coupon=coupon)

@app.route('/delete_coupon/<int:id>', methods=['GET'])
def delete_coupon(id):
    conn = get_db_connection()
    cursor = conn.cursor()


    cursor.execute("SELECT * FROM tbl_scoupon WHERE id = %s", (id,))
    coupon = cursor.fetchone()
    
    if not coupon:
        flash('Coupon not found!', 'danger')
        return redirect(url_for('list_coupon'))

   #first it changes that c_img=0 by its id then it run delete command by this we can easily 
   # delete the img initially after that we can  delete that particular row
    if coupon['c_img']:
        cursor.execute("UPDATE tbl_scoupon SET c_img = '' WHERE id = %s", (id,))

    # Delete table use id
    cursor.execute("DELETE FROM tbl_scoupon WHERE id = %s", (id,))
    
    conn.commit()
    cursor.close()
    flash("Coupon and its data deleted successfully!", "success")
    return redirect(url_for('list_coupon'))

# ended 8888888888888888888888888888888888  
#  # packer_mover oder routes

def get_ambulance_status_zoneid(status, zone_id, all_status):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    conn = get_db_connection()
    cursor = conn.cursor()

    # Count query
    if zone_id:
        if all_status:
            cursor.execute(
                "SELECT COUNT(*) as total FROM tbl_ambulance WHERE dzone = %s",
                (zone_id,)
            )
        else:
            cursor.execute(
                "SELECT COUNT(*) as total FROM tbl_ambulance WHERE dzone = %s AND ord_status = %s",
                (zone_id, status)
            )
    else:
        if all_status:
            cursor.execute("SELECT COUNT(*) as total FROM tbl_ambulance")
        else:
            cursor.execute(
                "SELECT COUNT(*) as total FROM tbl_ambulance WHERE o_status = %s",
                (status)
            )

    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page

    # Data query
    if zone_id:
        if all_status:
            cursor.execute(
                "SELECT id, o_status, dzone, uid FROM tbl_ambulance WHERE dzone = %s LIMIT %s OFFSET %s",
                (zone_id, per_page, offset)
            )
        else:
            cursor.execute(
                "SELECT id, o_status, dzone, uid FROM tbl_ambulance WHERE dzone = %s AND o_status = %s LIMIT %s OFFSET %s",
                (zone_id, status, per_page, offset)
            )
    else:
        if all_status:
            cursor.execute(
                "SELECT id, o_status, dzone, uid FROM tbl_ambulance LIMIT %s OFFSET %s",
                (per_page, offset)
            )
        else:
            cursor.execute(
                "SELECT id, o_status, dzone, uid FROM tbl_ambulance WHERE o_status = %s LIMIT %s OFFSET %s",
                (status, per_page, offset)
            )

    orders = cursor.fetchall()

    for i, order in enumerate(orders, start=offset + 1):
        order["sr_no"] = i
        order["status"] = order["o_status"]
        # order["customer_name"] = get_customer_name(order["uid"])  # Optional

    cursor.close()
    conn.close()
    return orders, page, total_pages

@app.route("/all-ambulance-orders")
@login_required
def all_ambulance_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session.get('ltype') == 'manager' else None
    selected_status = request.args.get('status', '')  # get status from query param

    # if no status selected, show all
    if selected_status:
        orders, page, total_pages = get_ambulance_status_zoneid(selected_status, zone_id, all_status=False)
    else:
        orders, page, total_pages = get_ambulance_status_zoneid(None, zone_id, all_status=True)

    print("orders",orders)

    return render_template("all-ambulance.html", orders=orders, page=page, total_pages=total_pages, selected_status=selected_status)

@app.route("/pending-ambulance")
@login_required
def pending_ambulance_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    orders, page, total_pages = get_ambulance_status_zoneid('Pending', zone_id, all_status=False)
    return render_template("ambulance-order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/process-ambulance")
@login_required
def processing_ambulance_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    orders, page, total_pages = get_ambulance_status_zoneid('Processing', zone_id, all_status=False)
    return render_template("ambulance-order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/onroute-ambulance")
@login_required
def onroute_ambulance_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    orders, page, total_pages = get_ambulance_status_zoneid('On Route', zone_id, all_status=False)
    return render_template("ambulance-order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/completed-ambulance")
@login_required
def completed_ambulance_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    orders, page, total_pages = get_ambulance_status_zoneid('Completed', zone_id, all_status=False)
    return render_template("ambulance-order.html", orders=orders, page=page, total_pages=total_pages)

@app.route("/cancel-ambulance")
@login_required
def cancelled_ambulance_orders():
    if 'laundryname' not in session:
        return redirect(url_for('login'))

    zone_id = session.get('zone_id') if session['ltype'] == 'manager' else None
    orders, page, total_pages = get_ambulance_status_zoneid('Cancelled', zone_id, all_status=False)
    return render_template("ambulance-order.html", orders=orders, page=page, total_pages=total_pages)

# Run app
if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG") == "1"
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=debug)