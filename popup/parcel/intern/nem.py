from flask import Flask, render_template, request, flash, url_for, redirect,session
from flask_mysqldb import MySQL
from MySQLdb.cursors import DictCursor
from werkzeug.utils import secure_filename
import os, time
from datetime import datetime, date

app = Flask(__name__)
app.secret_key = 'r0sh@_Secr3t_Key_123!'

app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = 'Rosh@2006'
app.config['MYSQL_DB'] = 'newschema'


app.config['UPLOAD_FOLDER'] = 'static/images/category'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)



mysql = MySQL(app)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'laundryname' in session:
        return redirect(url_for('dashboard'))

    error = None

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        ltype = request.form['ltype']  # 'admin' or 'manager'

        
        cursor = mysql.connection.cursor()  # To return results as dict

        if ltype == 'admin':
            cursor.execute("SELECT * FROM admin WHERE username=%s AND password=%s", (username, password))
        else:
            cursor.execute("SELECT * FROM tbl_manager WHERE username=%s AND password=%s", (username, password))

        user = cursor.fetchone()

        if user:
            session['laundryname'] = user['name']
            session['login_session'] = username
            session['ltype'] = ltype

            # Now fetch zone_id for manager explicitly if it's not in the first query
            if ltype == 'manager':
                cursor.execute("SELECT zone_id FROM tbl_manager WHERE username=%s", (username,))
                zone = cursor.fetchone()
                if zone:
                    session['zone_id'] = zone['zone_id'] 
                    print(zone)
                    return redirect(url_for('manager_dashboard'))
                else:
                    error = "Zone ID not found for this manager."
                    cursor.close()
                    
                    return render_template("login.html", error=error, current_year=datetime.now().year)

            cursor.close()
            
            return redirect(url_for('dashboard'))

        else:
            error = "Invalid username or password!"
            cursor.close()
           

    return render_template("login.html", error=error, current_year=datetime.now().year)



@app.route('/')
def form():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT * FROM tbl_category")
    categories = cursor.fetchall()
    cursor.close()
    return render_template('list_cat_pop.html', categories=categories)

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

        cursor = mysql.connection.cursor()
        query = '''
        INSERT INTO tbl_category (cat_name, cat_status, cat_img)
            VALUES (%s, %s, %s)
              '''
        cursor.execute(query, (category_name, category_status, file_data))
        mysql.connection.commit()
        cursor.close()

        flash('Your category was added successfully!', 'success')
        return redirect(url_for('form'))
from flask import Response



# @app.route('/categories')
# def list_categories():
@app.route('/list-category')
def list_categories():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT * FROM tbl_category")
    categories = cursor.fetchall()
    cursor.close()
    return render_template('list_cat_pop.html', categories=categories)

@app.route('/edit-category/<int:id>', methods=['GET', 'POST'])
def edit_category(id):
    cursor = mysql.connection.cursor(DictCursor)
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
        mysql.connection.commit()
        cursor.close()

        flash("Category updated successfully!", "success")
        return redirect(url_for('list_categories'))

    cursor.close()
    return render_template('action.html', category=category)




@app.route('/dashboard')
def dashboard():
    if 'laundryname' not in session:
        return redirect(url_for('login'))
    dashboard_cards = [
        {"label": "Total Delivery Zones", "value": 9, "icon": "mdi mdi-motorbike"},
        {"label": "Total Category", "value": 4, "icon": "mdi mdi-format-list-bulleted"},
        {"label": "Total Coupon", "value": 2, "icon": "mdi mdi-tag-outline"},
        {"label": "Total Country Code", "value": 1, "icon": "mdi mdi-flag"},
        {"label": "Total Vehicle Type", "value": 0, "icon": "mdi mdi-car"},
        {"label": "Total Delivery Boy", "value": 0, "icon": "mdi mdi-bike"},
        {"label": "Total User List", "value": 2, "icon": "mdi mdi-account-group"},
        {"label": "Total Payment Gateway", "value": 9, "icon": "mdi mdi-credit-card-outline"},
        {"label": "Total Pending Order", "value": 6, "icon": "mdi mdi-cart-outline"},
        {"label": "Total Process Order", "value": 0, "icon": "mdi mdi-cart-arrow-down"},
        {"label": "Total On Route Order", "value": 1, "icon": "mdi mdi-map-marker-path"},
        {"label": "Total Complete Order", "value": 0, "icon": "mdi mdi-check-circle"},
        {"label": "Total Cancelled Order", "value": 0, "icon": "mdi mdi-close-circle"},
        {"label": "Total Sales", "value": "0.00 ₹", "icon": "mdi mdi-currency-inr"},
        {"label": "Total Earning (Rider)", "value": "0.00 ₹", "icon": "mdi mdi-cash"},
    ]
    return render_template("dashboard.html", dashboard_cards=dashboard_cards)

#add country code
@app.route('/add-code', methods=['POST'])
def add_code():
    if request.method=='POST':
        code=request.form.get('country_code')
        status=int(request.form.get('code_status', '0'))#uses because if not given it can default taken unpublish
        cursor = mysql.connection.cursor()#connecting to my sql
        
        cursor.execute("INSERT INTO  tbl_code(ccode, status) VALUES (%s, %s)", (code, status))
        mysql.connection.commit()#save the action
        cursor.close()#close the db
        flash('Your code was added successfully!', 'success')
    return redirect(url_for('list_code'))
      

#list code
@app.route('/list-code')
def list_code():
    cursor = mysql.connection.cursor(DictCursor)#stored values in dict format
    cursor.execute("SELECT * FROM tbl_code")
    code = cursor.fetchall()#getting everything
    cursor.close()
    return render_template('list_code_pop.html',code=code)#code is where we store the datas


#edit code(id getting from list code) 
@app.route('/edit-code/<int:id>', methods=['GET', 'POST'])
def edit_code(id):
    cursor = mysql.connection.cursor(DictCursor)#store the data in dict form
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
        mysql.connection.commit()

        flash("Country code updated successfully!", "success")
        return redirect(url_for('list_code'))#return to the function which store db in html file

    
    return render_template('edit-code.html', code=countrycode)

# ccode,status in db country_code _status in html file code,countrycode in html file 
# Configurations

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}  # Allowed image extensions

# Helper function to check if the file type is allowed
def allowed_file(filename):

    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS
import base64

@app.route('/add-coupon', methods=['GET','POST'])
def add_coupon():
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
            
            
       cursor = mysql.connection.cursor()#connecting to my sql

       query = '''
              INSERT INTO tbl_scoupon(c_img, cdate,c_desc,c_value,c_title,status,ctitle,min_amt,subtitle)
             VALUES ( %s, %s,%s,%s,%s,%s,%s,%s,%s)
          '''
       cursor.execute(query, (file_data,expired_date,description,value,title,status, ctitle,min_amt,subtitle))
       mysql.connection.commit()#save the action
       cursor.close()#close the db
       flash('Your code was added successfully!', 'success')
    return redirect(url_for('list_coupon'))

@app.route('/list-coupon',methods=['GET','POST'])
def list_coupon():
         cursor = mysql.connection.cursor()
         today = date.today()
         cursor = mysql.connection.cursor(DictCursor)
         cursor.execute("SELECT * FROM tbl_scoupon")
         coupons = cursor.fetchall()
         if coupons:
             cursor.execute("""UPDATE tbl_scoupon SET status = 0 WHERE cdate <= curdate() AND status != 0 """)
             mysql.connection.commit()
         cursor.close()
         return render_template('list_coupon.html', coupon=coupons)

@app.route('/edit-coupon/<int:id>', methods=['GET', 'POST'])
def edit_coupon_code(id):
    cursor = mysql.connection.cursor(DictCursor)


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

        mysql.connection.commit()
        flash("Coupon updated successfully!", "success")
        return redirect(url_for('list_coupon'))
    
    
    cursor.close()
    return render_template('list_coupon.html', coupon=coupon)



#logic:delete the coupon using id from table using delete from tablename 
# also delete the image which is stored in a static file
@app.route('/delete_coupon/<int:id>', methods=['GET'])
def delete_coupon(id):
    cursor = mysql.connection.cursor(DictCursor)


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
    
    mysql.connection.commit()
    cursor.close()
    flash("Coupon and its data deleted successfully!", "success")
    return redirect(url_for('list_coupon'))

    
    
    
    
# Helper: Get packer and movers order by Status
def get_packer_movers_order_status(status):
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT COUNT(*) as total FROM tbl_packer_mover WHERE status = %s", (status,))
    total = cursor.fetchone()['total']
    total_pages = (total + per_page - 1) // per_page
    cursor.execute("SELECT id, status, dzone FROM tbl_packer_mover WHERE status = %s LIMIT %s OFFSET %s", (status, per_page, offset))
    orders = cursor.fetchall()
    for i, order in enumerate(orders, start=offset + 1):
        order["sr_no"] = i
        order["status"] = status
    cursor.close()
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


    


@app.route('/add-vehicle', methods=['GET', 'POST'])
def add_vehicle():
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
        cursor=mysql.connection.cursor()
        try:
            cursor.execute("""
                INSERT INTO tbl_vehicle 
                (title, img, status, description, ukms, uprice, aprice, capcity, size, ttime) 
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (title, img_data, status, description, ukms, uprice, aprice, capcity, size, ttime))
            mysql.connection.commit()
            flash("Vehicle added successfully!", "success")
        except Exception as e:
            mysql.connection.rollback()
            flash(f"Error adding vehicle: {e}", "danger")
        finally:
            cursor.close()
            mysql.connection.close()

    return redirect(url_for('list_vehicles'))

@app.route('/list-vehicles')
def list_vehicles():
    cursor = mysql.connection.cursor(DictCursor)

    cursor.execute("SELECT * FROM tbl_vehicle")
    vehicles = cursor.fetchall()

    for vehicle in vehicles:
        if vehicle['img']:
            vehicle['img'] = base64.b64encode(vehicle['img']).decode('utf-8')

    cursor.close()
    mysql.connection.commit()

    return render_template('list_vehicle_popup.html', vehicles=vehicles)

@app.route('/edit-vehicle/<int:id>', methods=['GET', 'POST'])
def edit_vehicle(id):
    
    cursor = mysql.connection.cursor(DictCursor)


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
        mysql.connection.commit()

        flash("Vehicle updated successfully!", "success")
        return redirect(url_for('list_vehicles'))

    if vehicle['img']:
        vehicle['img'] = base64.b64encode(vehicle['img']).decode('utf-8')

    cursor.close()
    
    return render_template('list_vehicle_popup.html', vehicle=vehicle)

@app.route('/delete_vehicle/<int:id>', methods=['GET'])
def delete_vehicle(id):
    cursor = mysql.connection.cursor(DictCursor)


    cursor.execute("SELECT * FROM tbl_vehicle WHERE id = %s", (id,))
    vehicle = cursor.fetchone()
    
    if not vehicle:
        flash('vehicle not found!', 'danger')
        return redirect(url_for('list_vehicle'))

   #first it changes that c_img=0 by its id then it run delete command by this we can easily 
   # delete the img initially after that we can  delete that particular row
    if vehicle['img_data']:
        cursor.execute("UPDATE tbl_vehicle SET img_data = '' WHERE id = %s", (id,))

    # Delete table use id
    cursor.execute("DELETE FROM tbl_vehicle WHERE id = %s", (id,))
    
    mysql.connection.commit()
    cursor.close()
    flash("vehicle and its data deleted successfully!", "success")
    return redirect(url_for('list_vehicle'))

@app.route('/add-banner', methods=['GET', 'POST'])
def add_banner():
    if request.method == 'POST':
        status = int(request.form.get('status', '0'))
        file = request.files.get('img')

        if file and allowed_file(file.filename):
            # Read the file as binary data
            file_data = file.read()
        else:
            file_data = None

        # Save the binary data (BLOB) and other  data to the database
    
        cursor =mysql.connection.cursor(DictCursor)
        cursor.execute(
            "INSERT INTO tbl_banner (status, img) VALUES (%s, %s)",
            (status, file_data)  # Store binary data in 'banner_img'
        )
        mysql.connection.commit()
        
        cursor.close()
        

        flash('Your banner was added successfully!', 'success')
        return redirect(url_for('list_banner'))

    return render_template('banner_popup.html')

@app.route('/list-banner')
def list_banner():
    cursor = mysql.connection.cursor(DictCursor)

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
    cursor = mysql.connection.cursor(DictCursor)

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
        mysql.connection.commit()
        cursor.close()
        mysql.connection.close()

        flash('Your banner was updated successfully!', 'success')
        return redirect(url_for('list_banner'))

    # Convert the BLOB image data to base64 for embedding in HTML
    if banner['img']:
        banner['img'] = base64.b64encode(banner['img']).decode('utf-8')

    cursor.close()
   
    return render_template('banner_popup.html', banner=banner)




@app.route('/add-page', methods=['GET', 'POST'])
def add_page():
    if request.method == 'POST':
        title = request.form['page_title']
        description = request.form['page_description']
        status = request.form['page_status']
        
        # Insert the data into the database
       
        cursor = mysql.connection.cursor(DictCursor)
        cursor.execute("""
            INSERT INTO tbl_page (title, description, status)
            VALUES (%s, %s, %s)
        """, (title, description, status))
        mysql.connection.commit()
        

        flash('Page added successfully!', 'success')
        return redirect(url_for('list_pages'))

    return render_template('page_popup.html')

@app.route('/list-pages', methods=['GET'])
def list_pages():
    cursor = mysql.connection.cursor(DictCursor)

    cursor.execute("SELECT * FROM tbl_page")
    pages = cursor.fetchall()

    cursor.close()
   

    return render_template('page_popup.html', pages=pages)

@app.route('/edit-page/<int:id>', methods=['GET', 'POST'])
def edit_page(id):
    cursor = mysql.connection.cursor(DictCursor)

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

        mysql.connection.commit()
        

        flash('Page updated successfully!', 'success')
        return redirect(url_for('list_pages'))

    mysql.connection.close()
    
    return render_template('page_popup.html', page=page)
 #Zone Manager
@app.route('/add-manager', methods=['GET', 'POST'])

def add_manager():
    cursor = mysql.connection.cursor()
    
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
        mysql.connection.commit()
        
        flash('Zone Manager added successfully!', 'success')

        return redirect(url_for('list_manager'))

    # Fetch zones for dropdown
    
    
    cursor.execute("SELECT * FROM zones WHERE status = 1")
    zones = cursor.fetchall()
    

    return render_template('manager_popup.html', zones=zones)

# Route to edit an existing Zone Manager
@app.route('/edit-manager/<int:id>', methods=['GET', 'POST'])

def edit_manager(id):
    
    cursor = mysql.connection.cursor(DictCursor)
    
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

        mysql.connection.commit()
        
        flash('Manager updated successfully!', 'success')

        return redirect(url_for('list_manager', id=id))

    # Fetch zones for dropdown
    cursor.execute("SELECT * FROM zones WHERE status = 1")
    zones = cursor.fetchall()

    return render_template('manager_popup.html', manager=manager, zones=zones)

@app.route('/list-manager')

def list_manager():
    cursor = mysql.connection.cursor(DictCursor)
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


@app.route('/add-rider', methods=['GET', 'POST'])

def add_rider():
    cursor = mysql.connection.cursor(DictCursor)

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

        mysql.connection.commit()
        flash("Delivery Boy Added Successfully!!", "success")
        mysql.connection.rollback()
        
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
    
    cursor = mysql.connection.cursor()  # Use dict cursor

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
        mysql.connection.commit()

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
    cursor = mysql.connection.cursor()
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



@app.route('/manager-dashboard')

def manager_dashboard():
   
    cursor = mysql.connection.cursor()
    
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
    

    dashboard_cards = [
        {'label': 'Total Pending Order', 'value': pending, 'icon': 'fas fa-shopping-cart', 'bg': 'bg-info', 'url': '/pending-order'},
        {'label': 'Total Process Order', 'value': process, 'icon': 'fas fa-cogs', 'bg': 'bg-info', 'url': '/process-order'},
        {'label': 'Total On Route Order', 'value': onroute, 'icon': 'fas fa-route', 'bg': 'bg-warning', 'url': '/onroute-order'},
        {'label': 'Total Complete Order', 'value': completed, 'icon': 'fas fa-check-circle', 'bg': 'bg-success', 'url': '/completed-order'},
        {'label': 'Total Cancelled Order', 'value': canceled, 'icon': 'fas fa-times-circle', 'bg': 'bg-danger', 'url': '/cancel-order'},
    ]

    return render_template("dashboard.html", dashboard_cards=dashboard_cards)



#payement

@app.route('/payment-gateways')

def payment_gateways():
    
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT * FROM tbl_payment_list WHERE id != 5")
    records = cursor.fetchall()

    # Convert image BLOB to base64 string
    for row in records:
        if row['img']:
            row['img'] = base64.b64encode(row['img']).decode('utf-8')
        else:
            row['img'] = None

    cursor.close()
    

    return render_template('payement_gateway.html', payments=records)

@app.route('/edit-payment/<int:id>', methods=['GET', 'POST'])

def edit_payment(id):
    
    cursor = mysql.connection.cursor()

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
            mysql.connection.commit()
            flash('Payment gateway updated successfully.', 'success')
        except Exception as e:
            mysql.connection.rollback()
            flash(f'Error updating payment gateway: {e}', 'danger')
        finally:
            cursor.close()
            

        return redirect(url_for('payment_gateways'))

    # GET request – load existing data
    cursor.execute("SELECT * FROM tbl_payment_list WHERE id = %s", (id,))
    payment = cursor.fetchone()
    if payment and payment['img']:
        payment['img'] = base64.b64encode(payment['img']).decode('utf-8')

    cursor.close()
    
    return render_template('edit-payement.html', payment=payment)

@app.route('/payoutlist', methods=['GET', 'POST'])

def payout_list():
    
    cursor = mysql.connection.cursor()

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
        mysql.connection.commit()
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
    
    return render_template('payout-list.html',
                           payout_detail=payout_detail,
                           payout_settings=payout_settings,
                           riders=riders, setting = currency_settings)

    



#delivery zone

import re
from shapely.geometry import Polygon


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

            
            cursor = mysql.connection.cursor(DictCursor)
            cursor.execute(
                "INSERT INTO zones (title, status, coordinates, alias) VALUES (%s, %s, ST_GeomFromText(%s), %s)",
                (name, status, coordinates, " ")
            )
            mysql.connection.commit()
            cursor.close()
            

            flash('Your zone was added successfully!', 'success')
            return redirect(url_for('list_delivery_zone'))

        except Exception as e:
            return f"Error: {e}", 400

    return render_template('list-delivery-zone.html')

# List 
@app.route('/list-delivery-zone', methods=['GET'])
def list_delivery_zone():
    page = int(request.args.get("page", 1))
    per_page = 10
    offset = (page - 1) * per_page

  
    cursor = mysql.connection.cursor(DictCursor)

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
    
    cursor = mysql.connection.cursor(DictCursor)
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
        
        cursor = mysql.connection.cursor()
        cursor.execute(
            "UPDATE zones SET title=%s, status=%s, coordinates=ST_GeomFromText(%s), alias=%s WHERE id=%s",
            (name, status, coordinates, " ", id)
        )
        mysql.connection.commit()
        flash("Delivery zone updated successfully!", "success")
        return redirect(url_for('list_delivery_zone'))            

    cursor.close()
   
    return render_template('list-delivery-zone.html', zones=zones)




@app.route('/add-sub-category', methods=['GET', 'POST'])
def add_sub_category():
    
    cursor = mysql.connection.cursor(DictCursor)

    if request.method == 'POST':
        # Get the form data
        cat_id = request.form['cat_id']
        sub_category_name = request.form.get('sub_category_name')
        sub_category_status = int(request.form.get('status', '0'))

        # Insert the new subcategory into the database
        cursor.execute("""
            INSERT INTO tbl_subcat (title, status, cat_id)
            VALUES (%s, %s, %s)""", (sub_category_name, sub_category_status, cat_id))
        mysql.connection.commit()
        flash('Sub Category added successfully', 'success')

        return redirect(url_for('list_sub_categories'))

    # Get categories for the dropdown list
    cursor.execute("SELECT * FROM tbl_pcat")
    categories = cursor.fetchall()
    
    return render_template('sub_category_popup.htm', categories=categories)

@app.route('/list-sub-category')
def list_sub_categories():
    
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("""
        SELECT tbl_subcat.id, tbl_subcat.title, tbl_subcat.status, tbl_pcat.title AS category_name
        FROM tbl_subcat
        JOIN tbl_pcat ON tbl_subcat.cat_id = tbl_pcat.id
    """)
    sub_categories = cursor.fetchall()
    return render_template('sub_category_popup.htm', sub_categories=sub_categories)

@app.route('/edit-sub-category/<int:id>', methods=['GET', 'POST'])
def edit_sub_category(id):
    
    cursor = mysql.connection.cursor(DictCursor)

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
        mysql.connection.commit()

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

def get_subcat(cat_id):
    
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT * FROM tbl_subcat WHERE cat_id=%s", cat_id)
    sub_categories = cursor.fetchall()

    return sub_categories

def get_cat():
    
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT id, title FROM tbl_pcat")
    categories = cursor.fetchall()
    cursor.close()
    
    return categories


def get_subcat(cat_id):
    
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT id, title FROM tbl_subcat WHERE cat_id = %s", (cat_id,))
    sub_categories = cursor.fetchall()
    cursor.close()
    
    return sub_categories


 
@app.route('/add-product', methods=['GET', 'POST'])

def add_product():
    
    cursor = mysql.connection.cursor()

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
        mysql.connection.commit()
        
        flash("Product added successfully", "success")
        return redirect(url_for('list_product'))

    return render_template('product_popup.html', categories=categories, sub_categories=[], selected_cat_id=None, selected_status=selected_status)

# List categories
@app.route('/list-product')

def list_product():
    
    cursor = mysql.connection.cursor(DictCursor)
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
    

    return render_template('product_popup.html', products=display_details)

@app.route('/edit-product/<int:id>', methods=['GET', 'POST'])

def edit_product(id):
    
    cursor = mysql.connection.cursor(DictCursor)
    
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
        
        mysql.connection.commit()
        flash("Product updated successfully", "success")
        return redirect(url_for('list_product'))

    cursor.close()
    
    
    return render_template('product_popup.html', product=product, categories=categories, sub_categories=sub_categories, cat_title=cat_title, subcat_title=subcat_title)


   
if __name__ == '__main__':
    app.run(host='localhost', port=5000, debug=True)
    
    
    
    
    
    
    
   