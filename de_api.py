from flask import Blueprint, request, jsonify
from datetime import datetime, date
import hashlib
import random
import string
import json
import base64
# import requests
import logging
import os
from config import get_db_connection, get_config_class
db_bp = Blueprint('de_api', __name__, url_prefix='/app')

# Create logs directory if it doesn't exist
log_dir = 'logs'
os.makedirs(log_dir, exist_ok=True)
today_str = datetime.now().strftime('%Y-%m-%d')
log_file = os.path.join(log_dir, f'{today_str}-data.log')
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)  
# StreamHandler for console output
console_handler = logging.StreamHandler()
console_formatter = logging.Formatter('[%(asctime)s] %(levelname)s in %(module)s: %(message)s')
console_handler.setFormatter(console_formatter)
file_handler = logging.FileHandler(log_file)
file_formatter = logging.Formatter('[%(asctime)s] %(levelname)s in %(module)s: %(message)s')
file_handler.setFormatter(file_formatter)
if not logger.handlers:
    logger.addHandler(console_handler)
    logger.addHandler(file_handler)
    
def row_to_dict(cursor, row):
    # cursor.column_names provides column names
    logger.info("row_to_dict method called")
    return dict(zip(cursor.column_names, row))

@db_bp.route('/dboy_appstatus', methods=['POST'])
def update_rider_status():
    try:
        data = request.get_json() or {}
        rid = data.get('rid')
        status = data.get('status')

        # Validate input
        if not rid or not status:
            logging.warning(f"Invalid input received: rid={rid}, status={status}")
            return jsonify({
                "ResponseCode": "401",
                "Result": False,
                "ResponseMsg": "Something went wrong, try again!"
            }), 400

        # Update database
        conn = get_db_connection()
        cursor = conn.cursor()
        query = "UPDATE tbl_rider SET rstatus = %s WHERE id = %s"
        cursor.execute(query, (status, rid))
        conn.commit()
        cursor.close()
        conn.close()

        logging.info(f"Rider status updated successfully: rid={rid}, status={status}")

        return jsonify({
            "ResponseCode": "200",
            "Result": True,
            "ResponseMsg": "Status Changed Successfully!"
        })

    except Exception as e:
        logging.error(f"Error updating rider status: rid={rid}, status={status}, error={str(e)}")
        return jsonify({
            "ResponseCode": "500",
            "Result": False,
            "ResponseMsg": f"An error occurred: {str(e)}"
        }), 500
    
@db_bp.route('/dboy_login', methods=['POST'])
def rider_login():
    try:
        data = request.get_json() or {}
        mobile = data.get('mobile')
        password = data.get('password')

        if not mobile or not password:
            logging.warning(f"Empty mobile or password received: mobile={mobile}")
            return jsonify({
                "ResponseCode": "401",
                "Result": False,
                "ResponseMsg": "Something Went Wrong!"
            }), 400

        conn = get_db_connection()
        cursor = conn.cursor()

        # Check if any rider is active
        cursor.execute("SELECT COUNT(*) FROM tbl_rider WHERE status = 1")
        active_count = cursor.fetchone()[0]

        if active_count == 0:
            logging.info(f"No active riders found for login attempt: mobile={mobile}")
            return jsonify({
                "ResponseCode": "401",
                "Result": False,
                "ResponseMsg": "Your Status Deactivate!!!"
            }), 401

        # Check credentials
        cursor.execute(
            "SELECT * FROM tbl_rider WHERE (mobile=%s OR email=%s) AND password=%s AND status=1",
            (mobile, mobile, password)
        )
        user = cursor.fetchone()

        if not user:
            logging.warning(f"Invalid login attempt: mobile={mobile}")
            return jsonify({
                "ResponseCode": "401",
                "Result": False,
                "ResponseMsg": "Invalid Email/Mobile No or Password!!!"
            }), 401

        # Fetch currency
        cursor.execute("SELECT currency FROM tbl_setting LIMIT 1")
        currency = cursor.fetchone()[0]

        logging.info(f"Rider logged in successfully: mobile={mobile}")

        return jsonify({
            "dboydata": dict(zip([desc[0] for desc in cursor.description], user)),
            "currency": currency,
            "ResponseCode": "200",
            "Result": True,
            "ResponseMsg": "Login successfully!"
        })

    except Exception as e:
        logging.error(f"Error in rider login: mobile={data.get('mobile')}, error={str(e)}")
        return jsonify({
            "ResponseCode": "500",
            "Result": False,
            "ResponseMsg": f"An error occurred: {str(e)}"
        }), 500

    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()


@db_bp.route('/log_status_change', methods=['POST'])
def send_notification(user_id, title, message, image_url, order_id, one_key, one_hash):
    payload = {
        "app_id": one_key,
        "included_segments": ["Active Users"],
        "data": {"order_id": order_id},
        "filters": [{"field": "tag", "key": "userid", "relation": "=", "value": user_id}],
        "contents": {"en": message},
        "headings": {"en": title},
        "big_picture": image_url
    }
    headers = {
        'Content-Type': 'application/json; charset=utf-8',
        'Authorization': f'Basic {one_hash}'
    }
    try:
        # response = requests.post("https://onesignal.com/api/v1/notifications", json=payload, headers=headers)
        # logging.info(f"Notification sent to user {user_id}: {response.text}")
        logging.info(f"Notification sent to user currently one singal is commted")

    except Exception as e:
        logging.error(f"Failed to send notification to user {user_id}: {str(e)}")

@db_bp.route('/logistics/update_status', methods=['POST'])
def update_logistics_status():
    try:
        data = request.get_json() or {}
        oid = data.get('oid')
        rid = data.get('rid')
        status = data.get('status')
        lats = data.get('lats')
        longs = data.get('longs')

        if not oid or not rid or not status:
            logging.warning(f"Invalid input: {data}")
            return jsonify({"ResponseCode": "401", "Result": False, "ResponseMsg": "Something Went wrong, try again!"}), 400

        conn = get_db_connection()
        cursor = conn.cursor()

        # Fetch OneSignal keys
        cursor.execute("SELECT one_key, one_hash FROM tbl_setting LIMIT 1")
        setting = cursor.fetchone()
        one_key, one_hash = setting

        # Fetch order and user
        cursor.execute("SELECT * FROM tbl_logistics WHERE id=%s", (oid,))
        order = cursor.fetchone()
        if not order:
            logging.warning(f"Order not found: oid={oid}")
            return jsonify({"ResponseCode": "404", "Result": False, "ResponseMsg": "Order not found!"}), 404

        uid = order[1]  # assuming uid is second column
        cursor.execute("SELECT * FROM tbl_user WHERE id=%s", (uid,))
        user = cursor.fetchone()
        username = user[1]  # assuming name is second column

        # Fetch rider
        cursor.execute("SELECT * FROM tbl_rider WHERE id=%s", (rid,))
        rider = cursor.fetchone()
        rider_accept = rider[2]  # accept count
        rider_reject = rider[3]  # reject count
        rider_complete = rider[4]  # complete count
        rider_commission = rider[5]  # commission

        if status == "accept":
            if order[3] != 0:  # rid column
                return jsonify({"ResponseCode": "401", "Result": False, "ResponseMsg": "Other Rider Already Accepted Order!"})
            # Update logistics
            cursor.execute("UPDATE tbl_logistics SET status='Processing', rlats=%s, rlongs=%s, dcommission=%s, rid=%s WHERE id=%s",
                           (lats, longs, rider_commission, rid, oid))
            # Update rider accept count
            cursor.execute("UPDATE tbl_rider SET accept=%s WHERE id=%s", (rider_accept+1, rid))
            conn.commit()
            send_notification(uid, "Logistics Order Processed!!",
                              f"{username}, Your Logistics Order #{oid} Has Been Processed.",
                              f"https://yourdomain.com/parcel/order_process_img/process.png",
                              oid, one_key, one_hash)
            logging.info(f"Order accepted: oid={oid}, rid={rid}")
            return jsonify({"ResponseCode": "200", "Result": True, "ResponseMsg": "Logistics Order Accepted Successfully!", "Next_step": "pickup"})

        elif status == "pickup":
            cursor.execute("UPDATE tbl_logistics SET status='On Route', rlats=%s, rlongs=%s WHERE id=%s", (lats, longs, oid))
            conn.commit()
            send_notification(uid, "Logistics Order On Route!!",
                              f"{username}, Your Logistics Order #{oid} Out For Delivery.",
                              f"https://yourdomain.com/parcel/order_process_img/onroute.png",
                              oid, one_key, one_hash)
            logging.info(f"Order picked up: oid={oid}, rid={rid}")
            return jsonify({"ResponseCode": "200", "Result": True, "ResponseMsg": "Logistics Order Pickup Successfully!", "Next_step": "Delivery"})

        elif status == "reject":
            cursor.execute("UPDATE tbl_logistics SET rid=0 WHERE id=%s", (oid,))
            cursor.execute("UPDATE tbl_rider SET reject=%s WHERE id=%s", (rider_reject+1, rid))
            conn.commit()
            logging.info(f"Order rejected: oid={oid}, rid={rid}")
            return jsonify({"ResponseCode": "200", "Result": False, "ResponseMsg": "Logistics Order Rejected Successfully!"})

        elif status == "complete":
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute("UPDATE tbl_logistics SET status='Completed', delivertime=%s WHERE id=%s", (timestamp, oid))
            cursor.execute("UPDATE tbl_rider SET complete=%s WHERE id=%s", (rider_complete+1, rid))
            conn.commit()
            send_notification(uid, "Logistics Order Delivered!!",
                              f"{username}, Your Logistics Order #{oid} Has Been Delivered.",
                              f"https://yourdomain.com/parcel/order_process_img/complete.png",
                              oid, one_key, one_hash)
            logging.info(f"Order completed: oid={oid}, rid={rid}")
            return jsonify({"ResponseCode": "200", "Result": True, "ResponseMsg": "Logistics Order Delivered Successfully!", "Next_step": "Done"})

        else:
            logging.warning(f"Invalid status received: {status}")
            return jsonify({"ResponseCode": "401", "Result": False, "ResponseMsg": "Something Went wrong, try again!"})

    except Exception as e:
        logging.error(f"Error updating logistics order: {str(e)}")
        return jsonify({"ResponseCode": "500", "Result": False, "ResponseMsg": f"An error occurred: {str(e)}"}), 500

    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()

@db_bp.route('/logistics', methods=['POST'])
def get_logistics():
    data = request.json
    logger.info(f"Received request data: {data}")

    if not data.get('rid'):
        logger.warning("RID is missing in the request.")
        return jsonify({"ResponseCode": "401", "Result": "false", "ResponseMsg": "Something Went Wrong!"})

    rid = data['rid']
    vid = data.get('vid')
    selvid = 1  # Replace with your config/session value
    status = data.get('status')
    dzone = data.get('dzone')

    logger.info(f"Processing request for RID: {rid}, Vehicle ID: {vid}, Status: {status}, DZone: {dzone}")

    if selvid != vid:
        logger.info(f"Selected vehicle ({selvid}) does not match request vehicle ({vid}). Returning empty history.")
        return jsonify({"LogisticHistory": [], "ResponseCode": "200", "Result": "true", "ResponseMsg": "Logistic Order Information Get Successfully!!!"})

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Determine query based on status
        if status == 'New':
            query = f"SELECT * FROM tbl_logistics WHERE rid=0 AND status='Pending' AND vehicleid={selvid} AND dzone={dzone} ORDER BY id DESC"
        elif status == 'Ongoing':
            query = f"SELECT * FROM tbl_logistics WHERE rid={rid} AND (status='Processing' OR status='On Route') AND vehicleid={selvid} AND dzone={dzone} ORDER BY id DESC"
        else:  # Completed
            query = f"SELECT * FROM tbl_logistics WHERE rid={rid} AND status='Completed' AND vehicleid={selvid} AND dzone={dzone} ORDER BY id DESC"

        logger.info(f"Executing query: {query}")
        cursor.execute(query)
        logistics = cursor.fetchall()

        logistic_history = []
        for order in logistics:
            cursor.execute(f"SELECT * FROM tbl_payment_list WHERE id={order['p_method_id']}")
            payment = cursor.fetchone()
            logistic_history.append({
                "package_number": f"MOVERS#{order['id']}",
                "orderid": order['id'],
                "pick_address": order['pickup_address'],
                "drop_address": order['drop_address'],
                "logistic_date": str(order['logistic_date']),
                "total": order['total'],
                "p_method_name": payment['title'] if payment else "",
                "p_method_img": payment['img'] if payment else "",
                "status": order['status']
            })

        logger.info(f"Returning {len(logistic_history)} logistic records for RID: {rid}")

    except Exception as e:
        logger.error(f"Error fetching logistics: {e}")
        return jsonify({"ResponseCode": "500", "Result": "false", "ResponseMsg": "Internal Server Error"})

    finally:
        if conn:
            conn.close()
            logger.info("Database connection closed.")

    return jsonify({
        "LogisticHistory": logistic_history,
        "ResponseCode": "200",
        "Result": "true",
        "ResponseMsg": "Logistic Order Information Get Successfully!!!"
    })
# logistic_history
@db_bp.route('/logistic_history', methods=['POST'])
def get_logistic_history():
    logger.info("Received /get_logistic_history request")
    try:
        data = request.get_json(force=True)

        rid = data.get("rid")
        vid = data.get("vid")
        dzone = data.get("dzone")
        status = data.get("status")

        if not rid:
            logger.warning("Missing required field: rid")
            return jsonify({
                "ResponseCode": "401",
                "Result": "false",
                "ResponseMsg": "Something Went Wrong!"
            })

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # Example placeholder: Vehicle ID loaded from config or system setting
        selvid = 1

        if int(selvid) != int(vid):
            logger.info(f"Vehicle ID mismatch: expected={selvid}, got={vid}")
            return jsonify({
                "LogisticHistory": [],
                "ResponseCode": "200",
                "Result": "true",
                "ResponseMsg": "Logistic Order Information Get Successfully!!!"
            })
        if status == "New":
            query = """SELECT * FROM tbl_logistics 
                       WHERE rid=0 AND status='Pending' 
                       AND vehicleid=%s AND dzone=%s 
                       ORDER BY id DESC"""
            params = (selvid, dzone)
        elif status == "Ongoing":
            query = """SELECT * FROM tbl_logistics 
                       WHERE rid=%s AND (status='Processing' OR status='On Route') 
                       AND vehicleid=%s AND dzone=%s 
                       ORDER BY id DESC"""
            params = (rid, selvid, dzone)
        else:
            query = """SELECT * FROM tbl_logistics 
                       WHERE rid=%s AND status='Completed' 
                       AND vehicleid=%s AND dzone=%s 
                       ORDER BY id DESC"""
            params = (rid, selvid, dzone)

        logger.debug(f"Executing query: {query} with params {params}")
        cursor.execute(query, params)
        records = cursor.fetchall()

        logistics = []
        for row in records:
            cursor.execute("SELECT title, img FROM tbl_payment_list WHERE id=%s", (row["p_method_id"],))
            payment = cursor.fetchone() or {}

            logistics.append({
                "package_number": f"MOVERS#{row['id']}",
                "orderid": row["id"],
                "pick_address": row["pickup_address"],
                "drop_address": row["drop_address"],
                "logistic_date": row["logistic_date"],
                "total": row["total"],
                "p_method_name": payment.get("title", ""),
                "p_method_img": payment.get("img", ""),
                "status": row["status"]
            })

        cursor.close()
        conn.close()

        logger.info(f"Fetched {len(logistics)} logistics records for rider {rid}")
        return jsonify({
            "LogisticHistory": logistics,
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Logistic Order Information Get Successfully!!!"
        })

    except Exception as e:
        logger.error(f"Unhandled exception: {str(e)}")
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": "Internal Server Error"
        })

# logistic_information
@db_bp.route('/logistic_information', methods=['POST'])
def get_logistic_info():
    logger.info("Received request: /get_logistic_info")
    try:
        data = request.get_json(force=True)
        rid = data.get("rid")
        order_id = data.get("order_id")

        # ----------- Input Validation ------------
        if not rid or not order_id:
            logger.warning("Missing required fields (rid/order_id) in request")
            return jsonify({
                "ResponseCode": "401",
                "Result": "false",
                "ResponseMsg": "Something Went Wrong!"
            })

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # ----------- Fetch logistics order ------------
        logger.debug(f"Fetching logistics order id={order_id}")
        cursor.execute("SELECT * FROM tbl_logistics WHERE id=%s", (order_id,))
        olists = cursor.fetchone()

        if not olists:
            logger.warning(f"No logistics record found for order_id={order_id}")
            return jsonify({
                "ResponseCode": "404",
                "Result": "false",
                "ResponseMsg": "Order not found"
            })

        # If already assigned to a rider, validate rider match
        if olists["rid"] != 0:
            cursor.execute("SELECT * FROM tbl_logistics WHERE id=%s AND rid=%s", (order_id, rid))
            olist = cursor.fetchone()
            if not olist:
                logger.warning(f"Order {order_id} does not belong to rider {rid}")
                return jsonify({
                    "ResponseCode": "403",
                    "Result": "false",
                    "ResponseMsg": "Order not assigned to this rider"
                })
        else:
            olist = olists

        # ----------- Fetch user details ------------
        cursor.execute("SELECT ccode, mobile, name FROM tbl_user WHERE id=%s", (olist["uid"],))
        udata = cursor.fetchone() or {"ccode": "", "mobile": "", "name": ""}

        # ----------- Build logistics data ------------
        logger.debug(f"Building logistics data for order_id={order_id}")
        pol = {
            "package_number": f"MOVERS#{olist['id']}",
            "orderid": olist["id"],
            "pick_address": olist["pickup_address"],
            "pick_lat": olist["pick_lat"],
            "pick_lng": olist["pick_long"],
            "pick_name": udata["name"],
            "pick_mobile": f"{udata['ccode']}{udata['mobile']}",
            "drop_address": olist["drop_address"],
            "drop_lat": olist["drop_lat"],
            "drop_long": olist["drop_long"],
            "pick_has_lift": olist["pick_has_lift"],
            "drop_has_lift": olist["drop_has_lift"],
            "pick_floor_no": olist["pick_floor_no"],
            "drop_floor_no": olist["drop_floor_no"],
            "logistic_date": olist["logistic_date"],
            "total": olist["total"],
            "status": olist["status"],
            "transaction_id": olist["transaction_id"]
        }

        # ----------- Payment Method Info ------------
        cursor.execute("SELECT title, img FROM tbl_payment_list WHERE id=%s", (olist["p_method_id"],))
        payment = cursor.fetchone() or {}
        pol["p_method_name"] = payment.get("title", "")
        pol["p_method_img"] = payment.get("img", "")

        # ----------- Fetch Product List ------------
        logger.debug(f"Fetching products for order_id={order_id}")
        cursor.execute("SELECT * FROM tbl_logistics_product WHERE oid=%s", (olist["id"],))
        products = cursor.fetchall()

        pol["productdata"] = [
            {
                "id": p["id"],
                "product_name": p["product_name"],
                "quantity": p["quantity"],
                "price": p["price"],
                "total": p["total"]
            } for p in products
        ]

        cursor.close()
        conn.close()

        logger.info(f"Successfully fetched logistics info for order_id={order_id}, rider={rid}")
        return jsonify({
            "LogisticInfo": pol,
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Logistic Order Information Get Successfully!!!"
        })

    except Exception as e:
        logger.error(f"Unhandled exception: {str(e)}")
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": "Internal Server Error"
        })
 

@db_bp.route('/noti', methods=['POST'])
def get_notifications():
    try:
        data = request.get_json(force=True)
        uid = data.get('uid')

        if not uid:
            logger.warning("UID missing in request payload.")
            return jsonify({
                "ResponseCode": "401",
                "Result": "false",
                "ResponseMsg": "Something went wrong, try again!"
            }), 400

        conn = get_db_connection()
        if not conn:
            return jsonify({
                "ResponseCode": "500",
                "Result": "false",
                "ResponseMsg": "Database connection error."
            }), 500

        cursor = conn.cursor(dictionary=True)
        query = "SELECT * FROM tbl_rnoti WHERE rid = %s ORDER BY id DESC"
        cursor.execute(query, (uid,))
        rows = cursor.fetchall()

        if rows:
            logger.info(f"Notifications fetched successfully for uid={uid}")
            return jsonify({
                "data": rows,
                "ResponseCode": "200",
                "Result": "true",
                "ResponseMsg": "Notification list found!"
            }), 200
        else:
            logger.info(f"No notifications found for uid={uid}")
            return jsonify({
                "ResponseCode": "401",
                "Result": "false",
                "ResponseMsg": "Notification not found!"
            }), 404

    except Exception as e:
        logger.exception(f"Error while processing request: {e}")
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": "Internal Server Error"
        }), 500

    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals() and conn.is_connected():
            conn.close()

# @db_bp.route('/order_status_change', methods=['POST'])
