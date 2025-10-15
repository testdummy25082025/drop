from flask import Blueprint, request, jsonify
from datetime import datetime, date
import hashlib
import random
import string
import json
import base64
import logging
from flask import Blueprint, request, jsonify
from datetime import datetime
import logging
import os

# Import DB connection helper from config.py
from config import get_db_connection

mobile_bp = Blueprint('mobile_app', __name__, url_prefix='/app')

# Use shared logger from root, or create fallback if needed
logger = logging.getLogger(__name__)
if not logger.handlers:  # Prevent duplicate handlers
    log_dir = 'logs'
    os.makedirs(log_dir, exist_ok=True)
    today_str = datetime.now().strftime('%Y-%m-%d')
    log_file = os.path.join(log_dir, f'{today_str}-data.log')

    console_handler = logging.StreamHandler()
    console_formatter = logging.Formatter('[%(asctime)s] %(levelname)s in %(module)s: %(message)s')
    console_handler.setFormatter(console_formatter)

    file_handler = logging.FileHandler(log_file)
    file_formatter = logging.Formatter('[%(asctime)s] %(levelname)s in %(module)s: %(message)s')
    file_handler.setFormatter(file_formatter)

    logger.setLevel(logging.DEBUG)
    logger.addHandler(console_handler)
    logger.addHandler(file_handler)


def row_to_dict(cursor, row):
    """Convert DB row tuple into dictionary using cursor column names"""
    logger.debug("row_to_dict method called")
    return dict(zip(cursor.column_names, row))


def success_response(data=None, message="Success"):
    payload = {
        "ResponseCode": "200",
        "Result": True,
        "ResponseMsg": message,
    }
    if data is not None:
        payload.update(data)
    return jsonify(payload), 200


def error_response(message="An error occurred", code="500", codelist=None):
    payload = {
        "ResponseCode": code,
        "Result": False,
        "ResponseMsg": message,
        "Codelist": codelist if codelist is not None else []
    }
    return jsonify(payload), int(code) if code.isdigit() else 500


# countrycode.php equivalent
@mobile_bp.route('/listcode', methods=['POST'])
def listcode():
    logger.info("Entered listcode endpoint")
    try:
        data = request.get_json() or {}
        status = data.get('status', '1')
        logger.debug(f"Incoming request payload: {data}")
        logger.debug(f"Using status filter: {status}")

        conn = get_db_connection()
        cursor = conn.cursor()
        logger.info("Database connection established successfully")

        query = "SELECT * FROM tbl_code WHERE status = %s"
        logger.debug(f"Executing query: {query} with status={status}")
        cursor.execute(query, (status,))
        code_list = cursor.fetchall()
        logger.debug(f"Query returned {len(code_list)} records")

        cursor.close()
        conn.close()
        logger.info("Database connection closed successfully")

        response = {
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Country Code List Get Successfully!!!",
            "Codelist": code_list
        }
        logger.debug(f"Response prepared: {response}")

        return jsonify(response), 200

    except Exception as e:
        logger.error(f"Exception in listcode method: {str(e)}", exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": str(e),
            "Codelist": []
        }), 500

@mobile_bp.route("/reg_user", methods=["POST"])
def reg_user():
    """
    Expected fields in JSON:
    - name, email, mobile, password
    This endpoint will insert a new row into tbl_users and return JSON similar to the PHP code.
    """
    logger.info("Entered reg_user method")

    data = request.get_json() or {}
    logger.debug(f"Incoming request payload: {data}")

    name = data.get("name")
    mobile = data.get("mobile")
    password = data.get("password")
    email = data.get("email")

    if not mobile or not password:
        logger.warning("Validation failed: 'mobile' or 'password' missing in request")
        return error_response("mobile and password are required")

    # hash password
    hashed = hashlib.sha256(password.encode()).hexdigest()
    logger.debug(f"Password hashed successfully for mobile={mobile}")

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        logger.info("Database connection established successfully")

        query = "INSERT INTO tbl_users (name, email, mobile, password) VALUES (%s, %s, %s, %s)"
        logger.debug(f"Executing query: {query} with values: (name={name}, email={email}, mobile={mobile}, password=HASHED)")
        cursor.execute(query, (name, email, mobile, hashed))
        uid = cursor.lastrowid
        logger.debug(f"Insert successful, generated user id: {uid}")

        conn.commit()
        cursor.close()
        conn.close()
        logger.info("Database connection closed successfully")

        response = {"userid": uid}
        logger.debug(f"Response prepared: {response}")
        return success_response(response, message="User registered successfully")

    except Exception as e:
        logger.error(f"Exception in reg_user method: {str(e)}", exc_info=True)
        return error_response(str(e))
    
@mobile_bp.route("/mobile_check", methods=["POST"])
def check_mobile():
    logger.info("Entered check_mobile method")

    data = request.get_json() or {}
    logger.debug(f"Incoming request payload: {data}")

    mobile = data.get("mobile", "").strip()
    ccode = data.get("ccode", "").strip()

    # Input validation
    if not mobile or not ccode:
        logger.warning("Validation failed: 'mobile' or 'ccode' missing in request")
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went Wrong!"
        }), 400

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        logger.info("Database connection established successfully")

        query = "SELECT COUNT(*) AS count FROM tbl_user WHERE mobile=%s AND ccode=%s"
        logger.debug(f"Executing query: {query} with values: (mobile={mobile}, ccode={ccode})")
        cursor.execute(query, (mobile, ccode))

        result = cursor.fetchone()
        logger.debug(f"Query result: {result}")
        count = result["count"]

        cursor.close()
        conn.close()
        logger.info("Database connection closed successfully")

        if count != 0:
            logger.info(f"Mobile already exists in DB: mobile={mobile}, ccode={ccode}")
            return jsonify({
                "ResponseCode": "401",
                "Result": "false",
                "ResponseMsg": "Already Exist Mobile Number!"
            }), 200
        else:
            logger.info(f"Mobile is new: mobile={mobile}, ccode={ccode}")
            return jsonify({
                "ResponseCode": "200",
                "Result": "true",
                "ResponseMsg": "New Number!"
            }), 200

    except Exception as e:
        logger.error(f"Exception in check_mobile method: {str(e)}", exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": str(e)
        }), 500

@mobile_bp.route("/user_login", methods=["POST"])
def user_login():
    logger.info("Entered user_login method")

    data = request.get_json(force=True)
    logger.debug(f"Incoming request payload: {data}")

    mobile = (data.get("mobile") or "").strip()
    password = (data.get("password") or "").strip()
    ccode = (data.get("ccode") or "").strip()

    # Input validation
    if not mobile or not password or not ccode:
        logger.warning("Validation failed: 'mobile', 'password', or 'ccode' missing")
        return jsonify({
            "ResponseCode": "401",
            "Result": False,
            "ResponseMsg": "Something Went Wrong!"
        }), 400

    conn = get_db_connection()
    logger.info("Database connection established")

    try:
        with conn.cursor() as cursor:
            # Check if any active users exist
            logger.debug("Checking for any active users")
            cursor.execute("SELECT 1 FROM tbl_user WHERE status = 1 LIMIT 1")
            if cursor.fetchone() is None:
                logger.info("No active users found")
                return jsonify({
                    "ResponseCode": "401",
                    "Result": False,
                    "ResponseMsg": "Your Status Deactivate!!!"
                }), 403

            # Check login credentials
            logger.debug(f"Checking login credentials for mobile/email={mobile} and ccode={ccode}")
            cursor.execute("""
                SELECT * FROM tbl_user 
                WHERE (mobile=%s OR email=%s) 
                  AND status = 1 
                  AND password=%s 
                  AND ccode=%s
                LIMIT 1
            """, (mobile, mobile, password, ccode))

            user = cursor.fetchone()
            if user:
                logger.info(f"User logged in successfully: user_id={user['id']}, mobile={mobile}")
                return jsonify({
                    "UserLogin": user,
                    "ResponseCode": "200",
                    "Result": True,
                    "ResponseMsg": "Logged in successfully!"
                })
            else:
                logger.warning(f"Invalid login attempt: mobile/email={mobile}, ccode={ccode}")
                return jsonify({
                    "ResponseCode": "401",
                    "Result": False,
                    "ResponseMsg": "Invalid Email/Mobile No or Password!!!"
                }), 401
    except Exception as e:
        logger.error(f"Exception in user_login method: {str(e)}", exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": False,
            "ResponseMsg": str(e)
        }), 500
    finally:
        conn.close()
        logger.info("Database connection closed")

@mobile_bp.route("/send_otp", methods=["POST"])
def send_otp():
    logger.info("Entered send_otp method")

    data = request.get_json() or {}
    logger.debug(f"Incoming request payload: {data}")

    mobile = data.get("mobile")
    if not mobile:
        logger.warning("Validation failed: 'mobile' is missing")
        return error_response("mobile required")

    # Generate OTP
    otp = ''.join(random.choices(string.digits, k=4))
    logger.debug(f"Generated OTP for mobile {mobile}: {otp}")

    try:
        conn = get_db_connection()
        logger.info("Database connection established for storing OTP")
        cursor = conn.cursor()
        cursor.execute("INSERT INTO tbl_otp (mobile, otp) VALUES (%s, %s)", (mobile, otp))
        cursor.close()
        conn.close()
        logger.info(f"OTP stored successfully in DB for mobile {mobile}")
        return success_response({"otp": otp}, message="OTP sent")
    except Exception as e:
        logger.error(f"Exception in send_otp method: {str(e)}", exc_info=True)
        return error_response(str(e))
    
# @mobile_bp.route("/getzone", methods=["POST"])
# def get_zone():
#     data = request.get_json()

#     if not data or not data.get("uid"):
#         return jsonify({
#             "ResponseCode": "401",
#             "Result": "false",
#             "ResponseMsg": "Something Went Wrong!"
#         }), 401

#     uid = data["uid"]

#     try:
#         conn = get_db_connection()
#         cursor = conn.cursor()

#         # Zones with coordinates
#         cursor.execute("SELECT ST_AsGeoJSON(`coordinates`) AS geojson, "
#                        "ST_AsText(ST_Centroid(`coordinates`)) AS center "
#                        "FROM `zones` WHERE status=1")
#         zones = cursor.fetchall()
#         js = []
#         for zone in zones:
#             coords_data = json.loads(zone["geojson"])
#             rows = coords_data["coordinates"][0]
#             for row in rows:
#                 js.append({"lat": row[1], "lng": row[0]})

#         # Main data: currency
#         cursor.execute("SELECT currency FROM tbl_setting")
#         main_data = cursor.fetchone() or {}
#         # Banner list
#         banners = []
#         cursor.execute("SELECT img FROM tbl_banner WHERE status=1")
#         for row in cursor.fetchall():
#             if row['img']:
#                 img_str = base64.b64encode(row['img']).decode('utf-8')
#                 banners.append(img_str)                       

#         # Last order for UID
#         cursor.execute("SELECT * FROM tbl_order WHERE uid=%s ORDER BY id LIMIT 1", (uid,))
#         orders = cursor.fetchall()

#         pols = []
#         for olist in orders:
#             pol = {
#                 "package_number": f"Package{olist['id']}",
#                 "orderid": olist['id'],
#                 "pick_address": olist['pick_address'],
#                 "pick_lat": olist['pick_lat'],
#                 "pick_lng": olist['pick_lng'],
#                 "p_total": olist['o_total'],
#                 "date_time": olist['odate'],
#                 "order_status": olist['o_status'],
#                 "transaction_id": olist['trans_id'],
#                 "wall_amt": olist['wall_amt'],
#                 "cou_amt": olist['cou_amt'],
#                 "subtotal": olist['subtotal']
#             }
#             print("pol", pol)

#             # Payment method
#             cursor.execute("SELECT * FROM tbl_payment_list WHERE id=%s", (olist['p_method_id'],))
#             pmethod = cursor.fetchone() or {}
#             pol["p_method_name"] = pmethod.get("title", "")
#             if pmethod.get("img"):
#                 pol["p_method_img"] = base64.b64encode(pmethod["img"]).decode("utf-8")
#             else:
#                 pol["p_method_img"] = ""
#             # Drop points
#             cursor.execute("SELECT * FROM tbl_drop_points WHERE order_id=%s AND uid=%s", (olist['id'], olist['uid']))
#             drop_points = []
#             for dp in cursor.fetchall():
#                 drop_points.append({
#                     "id": dp['id'],
#                     "drop_point_address": dp['drop_address'],
#                     "drop_point_lat": dp['drop_lat'],
#                     "drop_point_lng": dp['drop_lng'],
#                     "drop_point_mobile": dp['drop_mobile']
#                 })
#             pol["parceldata"] = drop_points
#             print("droppoint", drop_points)
#                 # Vehicle
#             cursor.execute("SELECT * FROM tbl_vehicle WHERE id=%s", (olist['vehicleid'],))
#             vdata = cursor.fetchone() or {}
#             pol["v_type"] = vdata.get("title", "")
#             if vdata.get("img"):
#                 pol["v_img"] = base64.b64encode(vdata["img"]).decode("utf-8")
#             else:
#                 pol["v_img"] = ""

#             # Rider info
#             if olist['rid'] == 0:
#                 pol["rider_name"] = ""
#                 pol["rider_img"] = ""
#             else:
#                 cursor.execute("SELECT * FROM tbl_rider WHERE id=%s", (olist['rid'],))
#                 rdata = cursor.fetchone() or {}
#                 pol["rider_name"] = rdata.get("title", "")
#                 if rdata.get("rimg"):
#                     pol["rider_img"] = base64.b64encode(rdata["rimg"]).decode("utf-8")
#                 else:
#                     pol["rider_img"] = ""

#             # Category
#             cursor.execute("SELECT * FROM tbl_category WHERE id=%s", (olist['cat_id'],))
#             cdata = cursor.fetchone() or {}
#             if cdata.get("cat_img"):
#                 pol["cat_img"] = base64.b64encode(cdata["cat_img"]).decode("utf-8")
#             else:
#                 pol["cat_img"] = ""
#             pol["cat_name"] = cdata.get("cat_name", "")
#             pols.append(pol)

#         response = {
#             "Zone": js,
#             "Main_data": main_data,
#             "BannerList": banners if banners else [],
#             "Historyinfo": pols if pols else []
#         }

#         return jsonify(response)

#     except Exception as e:
#         return jsonify({
#             "ResponseCode": "500",
#             "Result": False,
#             "ResponseMsg": str(e),
#             "Codelist": []
#         }), 500

#     finally:
#         cursor.close()
#         conn.close()

@mobile_bp.route("/getzone", methods=["POST"])
def get_zone():
    data = request.get_json()
    logger.debug("Received request data: %s", data)

    if not data or not data.get("uid"):
        logger.warning("Missing UID in request payload")
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went Wrong!"
        }), 401

    uid = data["uid"]
    logger.info("Processing get_zone request for uid=%s", uid)

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Fetch zones
        cursor.execute(
            "SELECT ST_AsGeoJSON(`coordinates`) AS geojson, "
            "ST_AsText(ST_Centroid(`coordinates`)) AS center "
            "FROM `zones` WHERE status=1"
        )
        zones = cursor.fetchall()
        logger.debug("Fetched %d zones from DB", len(zones))

        js = []
        for zone in zones:
            coords_data = json.loads(zone["geojson"])
            rows = coords_data["coordinates"][0]
            for row in rows:
                js.append({"lat": row[1], "lng": row[0]})
        logger.debug("Processed zone coordinates for response")

        # Fetch main settings
        cursor.execute("SELECT currency FROM tbl_setting")
        main_data = cursor.fetchone() or {}
        logger.debug("Fetched main settings: %s", main_data)

        # Fetch banners
        banners = []
        cursor.execute("SELECT img FROM tbl_banner WHERE status=1")
        for row in cursor.fetchall():
            if row['img']:
                img_str = base64.b64encode(row['img']).decode('utf-8')
                banners.append(img_str)
        logger.debug("Fetched %d banners", len(banners))

        # Fetch last orders
        cursor.execute("SELECT * FROM tbl_order WHERE uid=%s ORDER BY id LIMIT 1", (uid,))
        orders = cursor.fetchall()
        logger.debug("Fetched %d orders for uid=%s", len(orders), uid)

        pols = []
        for olist in orders:
            pol = {
                "package_number": f"Package{olist['id']}",
                "orderid": olist['id'],
                "pick_address": olist['pick_address'],
                "pick_lat": olist['pick_lat'],
                "pick_lng": olist['pick_lng'],
                "p_total": olist['o_total'],
                "date_time": olist['odate'],
                "order_status": olist['o_status'],
                "transaction_id": olist['trans_id'],
                "wall_amt": olist['wall_amt'],
                "cou_amt": olist['cou_amt'],
                "subtotal": olist['subtotal']
            }
            logger.debug("Order summary: %s", pol)

            # Payment method
            cursor.execute("SELECT * FROM tbl_payment_list WHERE id=%s", (olist['p_method_id'],))
            pmethod = cursor.fetchone() or {}
            pol["p_method_name"] = pmethod.get("title", "")
            pol["p_method_img"] = base64.b64encode(pmethod["img"]).decode("utf-8") if pmethod.get("img") else ""
            logger.debug("Payment info: %s", pol)

            # Drop points
            cursor.execute("SELECT * FROM tbl_drop_points WHERE order_id=%s AND uid=%s", (olist['id'], olist['uid']))
            drop_points = []
            for dp in cursor.fetchall():
                drop_points.append({
                    "id": dp['id'],
                    "drop_point_address": dp['drop_address'],
                    "drop_point_lat": dp['drop_lat'],
                    "drop_point_lng": dp['drop_lng'],
                    "drop_point_mobile": dp['drop_mobile']
                })
            pol["parceldata"] = drop_points
            logger.debug("Drop points for order %s: %s", olist['id'], drop_points)

            # Vehicle info
            cursor.execute("SELECT * FROM tbl_vehicle WHERE id=%s", (olist['vehicleid'],))
            vdata = cursor.fetchone() or {}
            pol["v_type"] = vdata.get("title", "")
            pol["v_img"] = base64.b64encode(vdata["img"]).decode("utf-8") if vdata.get("img") else ""
            logger.debug("Vehicle info: %s", pol)

            # Rider info
            if olist['rid'] == 0:
                pol["rider_name"] = ""
                pol["rider_img"] = ""
            else:
                cursor.execute("SELECT * FROM tbl_rider WHERE id=%s", (olist['rid'],))
                rdata = cursor.fetchone() or {}
                pol["rider_name"] = rdata.get("title", "")
                pol["rider_img"] = base64.b64encode(rdata["rimg"]).decode("utf-8") if rdata.get("rimg") else ""
            logger.debug("Rider info: %s", pol)

            # Category info
            cursor.execute("SELECT * FROM tbl_category WHERE id=%s", (olist['cat_id'],))
            cdata = cursor.fetchone() or {}
            pol["cat_name"] = cdata.get("cat_name", "")
            pol["cat_img"] = base64.b64encode(cdata["cat_img"]).decode("utf-8") if cdata.get("cat_img") else ""

            pols.append(pol)
            logger.debug("Complete order info added to response: %s", pol)

        response = {
            "Zone": js,
            "Main_data": main_data,
            "BannerList": banners if banners else [],
            "Historyinfo": pols if pols else []
        }

        logger.info("Prepared get_zone response for uid=%s", uid)
        return jsonify(response)

    except Exception as e:
        logger.error("Exception in get_zone: %s", str(e), exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": False,
            "ResponseMsg": str(e),
            "Codelist": []
        }), 500

    finally:
        cursor.close()
        conn.close()
        logger.debug("Database connection closed in get_zone")

# @mobile_bp.route("/vehiclelist", methods=["POST"])
# def vehicle_list():
#     data = request.get_json() or {}
#     # Example: select vehicles for a vendor/zone
#     try:
#         conn = get_db_connection()
#         cursor = conn.cursor()
#         cursor.execute("SELECT * FROM tbl_vehicle WHERE status=1")
#         rows = cursor.fetchall()
#         vehicles = [row_to_dict(cursor, r) for r in rows]
#         cursor.close()
#         conn.close()
#         return success_response({"vehicles": vehicles}, message="Vehicle list fetched")
#     except Exception as e:
#         return error_response(str(e))
    
@mobile_bp.route("/forget_password", methods=["POST"])
def forget_password():
    # read JSON body
    data = request.get_json(force=True, silent=True) or {}
    logger.debug("Received forget_password request data: %s", data)

    mobile = (data.get("mobile") or "").strip()
    password = (data.get("password") or "").strip()

    # input validation
    if mobile == "" or password == "":
        logger.warning("Missing mobile or password in request")
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went wrong try again!"
        }), 401

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            # check if mobile exists
            logger.info("Checking if mobile exists: %s", mobile)
            cursor.execute("SELECT 1 FROM tbl_user WHERE mobile = %s LIMIT 1", (mobile,))
            exists = cursor.fetchone()
            if not exists:
                logger.warning("Mobile not found in DB: %s", mobile)
                return jsonify({
                    "ResponseCode": "401",
                    "Result": "false",
                    "ResponseMsg": "Mobile Not Matched!"
                }), 401

            # update password
            logger.info("Updating password for mobile: %s", mobile)
            cursor.execute("UPDATE tbl_user SET password = %s WHERE mobile = %s", (password, mobile))
            logger.debug("Password update executed for mobile: %s", mobile)

            return jsonify({
                "ResponseCode": "200",
                "Result": "true",
                "ResponseMsg": "Password Changed Successfully!"
            }), 200

    except Exception as e:
        logger.error("Error in forget_password for mobile %s: %s", mobile, str(e), exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": "Something Went wrong try again!"
        }), 500
    finally:
        conn.close()
        logger.debug("Database connection closed in forget_password")

#couponlist.php
@mobile_bp.route("/couponlist", methods=["POST"])
def coupon_list():
    logger.info("coupon_list method called")
    conn = get_db_connection()
    today_str = datetime.now().strftime("%Y-%m-%d")
    logger.debug("Today's date: %s", today_str)
    coupons = []

    try:
        with conn.cursor() as cursor:
            logger.info("Fetching all active coupons from tbl_scoupon")
            cursor.execute("SELECT * FROM tbl_scoupon WHERE status = 1")
            rows = cursor.fetchall()
            logger.debug("Fetched %d coupons", len(rows))

            for row in rows:
                logger.debug("Processing coupon: %s", row)
                if row["cdate"] < today_str:
                    logger.info("Coupon expired: id=%s, marking as inactive", row["id"])
                    cursor.execute("UPDATE tbl_scoupon SET status = 0 WHERE id = %s", (row["id"],))
                else:
                    coupons.append({
                        "id": row["id"],
                        "c_img": row["c_img"],
                        "cdate": row["cdate"],
                        "c_desc": row["c_desc"],
                        "c_value": row["c_value"],
                        "coupon_code": row["c_title"],
                        "coupon_title": row["ctitle"],
                        "min_amt": row["min_amt"]
                    })

            logger.info("Total active coupons after processing: %d", len(coupons))

        if not coupons:
            logger.warning("No active coupons found")
            return jsonify({
                "couponlist": coupons,
                "ResponseCode": "200",
                "Result": "false",
                "ResponseMsg": "Coupon Not Founded!"
            })
        else:
            logger.info("Returning coupon list successfully")
            return jsonify({
                "couponlist": coupons,
                "ResponseCode": "200",
                "Result": "true",
                "ResponseMsg": "Coupon List Founded!"
            })

    finally:
        conn.close()
        logger.debug("Database connection closed in coupon_list")

@mobile_bp.route("/check_coupon", methods=["POST"])
def check_coupon():
    logger.info("check_coupon method called")
    data = request.get_json(force=True)
    logger.debug("Incoming request data: %s", data)

    uid = (data.get("uid") or "").strip()
    cid = (data.get("cid") or "").strip()
    logger.debug("UID: %s, CID: %s", uid, cid)

    if not uid or not cid:
        logger.warning("Missing UID or CID in request")
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went Wrong!"
        }), 400

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            logger.info("Checking if coupon exists in tbl_scoupon with id=%s", cid)
            cursor.execute("SELECT id FROM tbl_scoupon WHERE id = %s", (cid,))
            coupon = cursor.fetchone()
            if coupon:
                logger.info("Coupon id=%s found for uid=%s", cid, uid)
                return jsonify({
                    "ResponseCode": "200",
                    "Result": "true",
                    "ResponseMsg": "Coupon Applied Successfully!!"
                })
            else:
                logger.warning("Coupon id=%s not found for uid=%s", cid, uid)
                return jsonify({
                    "ResponseCode": "401",
                    "Result": "false",
                    "ResponseMsg": "Coupon Not Exist!!"
                }), 404
    finally:
        conn.close()
        logger.debug("Database connection closed in check_coupon")

# cancel.php
@mobile_bp.route("/cancel_order", methods=["POST"])
def cancel_order():
    logger.info("cancel_order method called")
    data = request.get_json()
    logger.debug("Incoming request data: %s", data)

    # Validation
    if not data or not data.get("uid") or not data.get("order_id"):
        logger.warning("Missing uid or order_id in request")
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went Wrong!"
        }), 401

    uid = data["uid"]
    order_id = data["order_id"]
    logger.debug("Processing cancel request for uid=%s, order_id=%s", uid, order_id)

    try:
        conn = get_db_connection()
        with conn.cursor() as cursor:
            sql = """
                UPDATE tbl_order 
                SET o_status = %s 
                WHERE uid = %s AND id = %s
            """
            logger.info("Executing SQL to cancel order: %s", sql)
            cursor.execute(sql, ("Cancelled", uid, order_id))
            conn.commit()
            logger.info("Order id=%s cancelled successfully for uid=%s", order_id, uid)

        return jsonify({
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Order Cancelled successfully!"
        })

    except Exception as e:
        logger.error("Error cancelling order id=%s for uid=%s: %s", order_id, uid, str(e), exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": str(e)
        }), 500

    finally:
        conn.close()
        logger.debug("Database connection closed in cancel_order")

# check_coupoen.php
@mobile_bp.route("/apply_coupon", methods=["POST"])
def apply_coupon():
    logger.info("apply_coupon method called")
    data = request.get_json()
    logger.debug("Incoming request data: %s", data)

    # Validation
    if not data or not data.get("uid") or not data.get("cid"):
        logger.warning("Missing uid or cid in request")
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went Wrong!"
        }), 401

    uid = data["uid"]
    cid = data["cid"]
    logger.debug("Processing coupon application for uid=%s, cid=%s", uid, cid)

    try:
        conn = get_db_connection()
        with conn.cursor() as cursor:
            sql = "SELECT * FROM tbl_scoupon WHERE id = %s"
            logger.info("Executing SQL query to fetch coupon: %s", sql)
            cursor.execute(sql, (cid,))
            cinfo = cursor.fetchone()
            logger.debug("Fetched coupon info: %s", cinfo)

        if cinfo:
            logger.info("Coupon id=%s applied successfully for uid=%s", cid, uid)
            return jsonify({
                "ResponseCode": "200",
                "Result": "true",
                "ResponseMsg": "Coupon Applied Successfully!!"
            })
        else:
            logger.warning("Coupon id=%s does not exist for uid=%s", cid, uid)
            return jsonify({
                "ResponseCode": "401",
                "Result": "false",
                "ResponseMsg": "Coupon Not Exist!!"
            }), 401

    except Exception as e:
        logger.error("Error applying coupon id=%s for uid=%s: %s", cid, uid, str(e), exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": str(e)
        }), 500

    finally:
        conn.close()
        logger.debug("Database connection closed in apply_coupon")

#  coupenlist
@mobile_bp.route("/get_coupons", methods=["GET"])
def get_coupons():
    logger.info("get_coupons method called")
    today = date.today().strftime("%Y-%m-%d")
    logger.debug("Today's date: %s", today)
    coupons = []

    try:
        conn = get_db_connection()
        logger.debug("Database connection established")
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM tbl_scoupon WHERE status=1")
            rows = cursor.fetchall()
            logger.debug("Fetched %d active coupons from database", len(rows))

            for row in rows:
                if row["cdate"] < today:
                    logger.info("Marking coupon id=%s as expired", row["id"])
                    cursor.execute(
                        "UPDATE tbl_scoupon SET status=0 WHERE id=%s",
                        (row["id"],)
                    )
                    conn.commit()
                    logger.debug("Coupon id=%s status updated to 0", row["id"])
                else:
                    coupon = {
                        "id": row["id"],
                        "c_img": row["c_img"],
                        "cdate": row["cdate"],
                        "c_desc": row["c_desc"],
                        "c_value": row["c_value"],
                        "coupon_code": row["c_title"],
                        "coupon_title": row["ctitle"],
                        "min_amt": row["min_amt"]
                    }
                    coupons.append(coupon)
                    logger.debug("Added coupon to list: %s", coupon)

        if not coupons:
            logger.info("No valid coupons found")
            response = {
                "couponlist": [],
                "ResponseCode": "200",
                "Result": "false",
                "ResponseMsg": "Coupon Not Founded!"
            }
        else:
            logger.info("Returning %d valid coupons", len(coupons))
            response = {
                "couponlist": coupons,
                "ResponseCode": "200",
                "Result": "true",
                "ResponseMsg": "Coupon List Founded!"
            }

        return jsonify(response)

    except Exception as e:
        logger.error("Error fetching coupons: %s", str(e), exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": str(e)
        }), 500

    finally:
        conn.close()
        logger.debug("Database connection closed in get_coupons")

#getdata.php
@mobile_bp.route("/getdata", methods=["POST"])
def get_wallet():
    logger.info("get_wallet method called")
    data = request.get_json() or {}
    logger.debug("Incoming request data: %s", data)

    uid = data.get("uid")
    if not uid:
        logger.warning("Missing UID in request")
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went wrong try again !"
        }), 401

    try:
        conn = get_db_connection()
        logger.debug("Database connection established")
        with conn.cursor() as cursor:
            # Check if user exists
            cursor.execute("SELECT * FROM tbl_user WHERE id=%s", (uid,))
            user = cursor.fetchone()
            if not user:
                logger.info("User with uid=%s does not exist", uid)
                return jsonify({
                    "ResponseCode": "401",
                    "Result": "false",
                    "ResponseMsg": "Not Exist User!"
                }), 401
            logger.debug("User data fetched: %s", user)

            # Get signup & referral credits
            cursor.execute("SELECT scredit, rcredit, smobile, semail FROM tbl_setting LIMIT 1")
            settings = cursor.fetchone() or {}
            logger.debug("Settings fetched: %s", settings)

            # Get active pages
            cursor.execute("SELECT title, description FROM tbl_page WHERE status=1")
            pages = cursor.fetchall()
            logger.debug("Active pages fetched: %d", len(pages))

            response = {
                "ResponseCode": "200",
                "Result": "true",
                "ResponseMsg": "Wallet Balance Get Successfully!",
                "code": user.get("code", ""),
                "signupcredit": settings.get("scredit", 0),
                "refercredit": settings.get("rcredit", 0),
                "mobile": settings.get("smobile", ""),
                "email": settings.get("semail", ""),
                "pagelist": pages
            }
            logger.info("Response prepared successfully for uid=%s", uid)
            return jsonify(response)

    except Exception as e:
        logger.error("Error in get_wallet: %s", str(e), exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": str(e)
        }), 500

    finally:
        conn.close()
        logger.debug("Database connection closed in get_wallet")

#getquote get teh set data from somewhere
@mobile_bp.route("/getquote", methods=["GET"])
def get_vehicle_data():
    logger.info("get_vehicle_data method called")
    try:
        conn = get_db_connection()
        logger.debug("Database connection established")
        cursor = conn.cursor()

        # Fetch vehicle data securely with parameterized query
        logger.debug("Executing query to fetch vehicle data for couvid=%s", set_config.get("couvid"))
        cursor.execute(
            "SELECT ukms, uprice, aprice FROM tbl_vehicle WHERE id = %s",
            (set_config["couvid"],)
        )
        vehicle_data = cursor.fetchone()
        logger.debug("Vehicle data fetched: %s", vehicle_data)

        # Build response
        response = {
            "MAXLIMIT": set_config.get("kglimit", 0),
            "KGPRICE": set_config.get("kgprice", 0),
            "vehicle_Data": vehicle_data if vehicle_data else {},
            "ResponseCode": 200,
            "Result": True,
            "ResponseMsg": "Data Get Successfully!"
        }
        logger.info("Response prepared successfully for vehicle id=%s", set_config.get("couvid"))

    except Exception as err:
        logger.error("Error in get_vehicle_data: %s", str(err), exc_info=True)
        response = {
            "ResponseCode": 500,
            "Result": False,
            "ResponseMsg": f"Database error: {err}"
        }

    finally:
        try:
            cursor.close()
            conn.close()
            logger.debug("Database connection closed in get_vehicle_data")
        except Exception as e:
            logger.warning("Error closing database connection: %s", str(e))

    return jsonify(response)

#logistic_history.php
@mobile_bp.route("/logistic_history", methods=["POST"])
def get_logistics():
    logger.info("get_logistics method called")
    data = request.get_json()
    logger.debug("Incoming request data: %s", data)

    if not data or 'uid' not in data or data['uid'] == '':
        logger.warning("Missing UID in request")
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went Wrong!"
        }), 401

    uid = data['uid']
    try:
        conn = get_db_connection()
        logger.debug("Database connection established for uid=%s", uid)
        cursor = conn.cursor()

        # Get logistic orders
        logger.debug("Fetching logistic orders for uid=%s", uid)
        cursor.execute("SELECT * FROM tbl_packer_mover WHERE uid=%s ORDER BY id DESC", (uid,))
        rows = cursor.fetchall()
        logger.debug("Fetched %d logistic orders for uid=%s", len(rows), uid)

        logistics_history = []
        for row in rows:
            package = {
                "package_number": f"MOVERS#{row['id']}",
                "orderid": row['id'],
                "pick_address": row['pickup_address'],
                "drop_address": row['drop_address'],
                "logistic_date": str(row['logistic_date']),
                "total": row['total'],
                "status": row['status']
            }

            # Get payment method info
            cursor.execute("SELECT * FROM tbl_payment_list WHERE id=%s", (row['p_method_id'],))
            p_method = cursor.fetchone()
            logger.debug("Payment method data for order id=%s: %s", row['id'], p_method)

            if p_method:
                package["p_method_name"] = p_method["title"]

                img_val = p_method["img"]
                if isinstance(img_val, (bytes, bytearray)):
                    try:
                        package["p_method_img"] = img_val.decode("utf-8")
                    except UnicodeDecodeError:
                        import base64
                        package["p_method_img"] = base64.b64encode(img_val).decode("utf-8")
                else:
                    package["p_method_img"] = img_val
            else:
                package["p_method_name"] = None
                package["p_method_img"] = None

            logistics_history.append(package)
            logger.debug("Processed logistic order: %s", package)

        logger.info("Total logistic orders processed for uid=%s: %d", uid, len(logistics_history))
        return jsonify({
            "LogisticHistory": logistics_history,
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Logistic Order Information Get Successfully!!!"
        })

    except Exception as e:
        logger.error("Error in get_logistics: %s", str(e), exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": str(e)
        }), 500

    finally:
        try:
            cursor.close()
            conn.close()
            logger.debug("Database connection closed for uid=%s", uid)
        except Exception as e:
            logger.warning("Error closing database connection: %s", str(e))

#logistic_information.php
@mobile_bp.route("/logistic_information", methods=["POST"])
def logistic_information():
    logger.info("logistic_information method called")
    data = request.get_json()
    logger.debug("Incoming request data: %s", data)

    uid = data.get("uid")
    order_id = data.get("order_id")

    if not uid:
        logger.warning("Missing UID in request")
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went Wrong!"
        }), 401

    try:
        conn = get_db_connection()
        logger.debug("Database connection established for uid=%s", uid)
        cursor = conn.cursor()

        # Fetch logistics order
        logger.debug("Fetching logistic order id=%s for uid=%s", order_id, uid)
        cursor.execute(
            "SELECT * FROM tbl_packer_mover WHERE uid=%s AND id=%s",
            (uid, order_id)
        )
        olist = cursor.fetchone()
        if not olist:
            logger.warning("Order id=%s not found for uid=%s", order_id, uid)
            return jsonify({
                "ResponseCode": "404",
                "Result": "false",
                "ResponseMsg": "Order not found!"
            }), 404

        pol = {
            "package_number": f"MOVERS#{olist['id']}",
            "orderid": olist['id'],
            "pick_address": olist['pickup_address'],
            "pick_lat": olist['pick_lat'],
            "pick_lng": olist['pick_long'],
            "drop_address": olist['drop_address'],
            "drop_lat": olist['drop_lat'],
            "drop_long": olist['drop_long'],
            "pick_has_lift": olist['pick_has_lift'],
            "drop_has_lift": olist['drop_has_lift'],
            "pick_floor_no": olist['pick_floor_no'],
            "drop_floor_no": olist['drop_floor_no'],
            "logistic_date": olist['logistic_date'],
            "total": olist['total'],
            "transaction_id": olist['transaction_id'],
            "status": olist['status']
        }

        # Payment method
        cursor.execute("SELECT * FROM tbl_payment_list WHERE id=%s", (olist["p_method_id"],))
        payment = cursor.fetchone()
        logger.debug("Payment method data: %s", payment)

        if payment:
            img_value = payment["img"]
            if isinstance(img_value, (bytes, bytearray)):
                try:
                    img_value = img_value.decode("utf-8")
                except UnicodeDecodeError:
                    import base64
                    img_value = base64.b64encode(img_value).decode("utf-8")
            pol["p_method_name"] = payment["title"]
            pol["p_method_img"] = img_value
        else:
            pol["p_method_name"] = None
            pol["p_method_img"] = None

        # Rider info
        if olist["rid"] == 0:
            pol["rider_name"] = ""
            pol["rider_img"] = ""
        else:
            cursor.execute("SELECT * FROM tbl_rider WHERE id=%s", (olist["rid"],))
            riderdata = cursor.fetchone()
            logger.debug("Rider data: %s", riderdata)
            if riderdata:
                pol["rider_name"] = riderdata["title"]
                rimg_value = riderdata["rimg"]
                if isinstance(rimg_value, (bytes, bytearray)):
                    try:
                        rimg_value = rimg_value.decode("utf-8")
                    except UnicodeDecodeError:
                        import base64
                        rimg_value = base64.b64encode(rimg_value).decode("utf-8")
                pol["rider_img"] = rimg_value
            else:
                pol["rider_name"] = ""
                pol["rider_img"] = ""

        # Product data
        cursor.execute("SELECT * FROM tbl_packer_mover_product WHERE oid=%s", (olist['id'],))
        products = cursor.fetchall()
        logger.debug("Fetched %d products for order id=%s", len(products), olist['id'])
        productdata = []
        for row in products:
            productdata.append({
                "id": row['id'],
                "product_name": row['product_name'],
                "quantity": row['quantity'],
                "price": row['price'],
                "total": row['total']
            })
        pol["productdata"] = productdata

        logger.info("Logistic order data prepared for order id=%s", order_id)
        return jsonify({
            "LogisticInfo": pol,
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Logistic Order Information Get Successfully!!!"
        })

    except Exception as e:
        logger.error("Error in logistic_information: %s", str(e), exc_info=True)
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": str(e)
        }), 500

    finally:
        try:
            cursor.close()
            conn.close()
            logger.debug("Database connection closed for uid=%s", uid)
        except Exception as e:
            logger.warning("Error closing database connection: %s", str(e))

# logistic.php
# @mobile_bp.route("/order_now")
# def place_logistics_order():
#     data = request.get_json()

#     # ✅ Step 1: Validate required fields
#     required_fields = [
#         "pickup_address", "pick_lat", "pick_long",
#         "drop_address", "drop_lat", "drop_long",
#         "pick_has_lift", "drop_has_lift",
#         "pick_floor_no", "drop_floor_no",
#         "logistic_date", "total"
#     ]

#     if not all(data.get(field) for field in required_fields):
#         return jsonify({
#             "ResponseCode": "401",
#             "Result": "false",
#             "ResponseMsg": "Something Went Wrong!"
#         })

#     # ✅ Step 2: Extract values
#     pickup_address = data["pickup_address"]
#     pick_lat = data["pick_lat"]
#     pick_long = data["pick_long"]
#     drop_address = data["drop_address"]
#     drop_lat = data["drop_lat"]
#     drop_long = data["drop_long"]
#     pick_has_lift = data["pick_has_lift"]
#     drop_has_lift = data["drop_has_lift"]
#     pick_floor_no = data["pick_floor_no"]
#     drop_floor_no = data["drop_floor_no"]
#     logistic_date = data["logistic_date"]
#     total = data["total"]
#     uid = data["uid"]
#     transaction_id = data.get("transaction_id", "")
#     p_method_id = data.get("p_method_id", "")
#     vid = "1"   # ✅ Replace with your vehicle id logic (like $set["vehiid"])

#     # ✅ Step 3: Find zone by checking point-in-polygon (ST_Contains)
#     conn = get_db_connection()
#     with conn.cursor() as cursor:
#         cursor.execute(
#             f"SELECT id FROM zones "
#             f"WHERE ST_Contains(coordinates, ST_GeomFromText('POINT({pick_long} {pick_lat})'))"
#         )
#         zone = cursor.fetchone()
#     conn.close()
#     zoneid = zone["id"] if zone else None

#     # ✅ Step 4: Insert logistics order
#     table = "tbl_logistics"
#     field_values = [
#         "vehicleid", "pickup_address", "pick_lat", "pick_long",
#         "drop_address", "drop_lat", "drop_long",
#         "pick_has_lift", "drop_has_lift",
#         "pick_floor_no", "drop_floor_no",
#         "logistic_date", "total",
#         "p_method_id", "transaction_id", "uid", "dzone"
#     ]
#     data_values = [
#         vid, pickup_address, pick_lat, pick_long,
#         drop_address, drop_lat, drop_long,
#         pick_has_lift, drop_has_lift,
#         pick_floor_no, drop_floor_no,
#         logistic_date, total,
#         p_method_id, transaction_id, uid, zoneid
#     ]
#     oid = insert_data_and_get_id(table, field_values, data_values)

#     # ✅ Step 5: Insert product details
#     parcel_data = data.get("ProductData", [])
#     for item in parcel_data:
#         product_name = item.get("product_name")
#         quantity = item.get("quantity")
#         price = item.get("price")
#         total = item.get("total")

#         table = "tbl_logistics_product"
#         fields = ["oid", "product_name", "quantity", "price", "total"]
#         values = [oid, product_name, quantity, price, total]

#         insert_data_and_get_id(table, fields, values)

#     # ✅ Step 6: Send OneSignal notification
#     onesignal_app_id = "YOUR_ONESIGNAL_APP_ID"
#     onesignal_api_key = "YOUR_ONESIGNAL_REST_API_KEY"

#     content = {"en": "New Logisitics Arrival!!"}
#     heading = {"en": "Check Logisitics Order And Accept!!"}
#     payload = {
#         "app_id": onesignal_app_id,
#         "included_segments": ["Active Users"],
#         "data": {"order_id": oid},
#         "filters": [
#             {"field": "tag", "key": "vehicleid", "relation": "=", "value": vid},
#             {"operator": "and"},
#             {"field": "tag", "key": "dzoneid", "relation": "=", "value": zoneid}
#         ],
#         "contents": content,
#         "headings": heading
#     }

#     headers = {
#         "Content-Type": "application/json; charset=utf-8",
#         "Authorization": f"Basic {onesignal_api_key}"
#     }
#     try:
#         response = requests.post(
#             "https://onesignal.com/api/v1/notifications",
#             headers=headers,
#             json=payload
#         )
#         print("OneSignal response:", response.text)
#     except Exception as e:
#         print("OneSignal error:", str(e))

#     # ✅ Step 7: Send success response
#     return jsonify({
#         "ResponseCode": "200",
#         "Result": "true",
#         "ResponseMsg": "Logisitics Order Placed Successfully!!!",
#         "order_id": oid
#     })


# # order_history.php
@mobile_bp.route("/order_history", methods=["POST"])
def order_history():
    data = request.get_json()

    # Check UID
    if not data or 'uid' not in data or data['uid'] == '':
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went Wrong!"
        })

    uid = data['uid']
    conn = get_db_connection()
    cursor = conn.cursor()  # so rows are dicts, not tuples

    # Fetch orders
    cursor.execute("SELECT * FROM tbl_order WHERE uid = %s", (uid,))
    orders = cursor.fetchall()

    history = []  # to collect all orders
    for olist in orders:
        pol = {}
        pol['package_number'] = f"Package{olist['id']}"
        pol['orderid'] = olist['id']
        pol['pick_address'] = olist['pick_address']
        pol['pick_lat'] = olist['pick_lat']
        pol['pick_lng'] = olist['pick_lng']
        pol['p_total'] = olist['o_total']
        pol['date_time'] = olist['odate']
        pol['order_status'] = olist['o_status']
        pol['transaction_id'] = olist['trans_id']
        pol['wall_amt'] = olist['wall_amt']
        pol['cou_amt'] = olist['cou_amt']
        pol['subtotal'] = olist['subtotal']

        # Payment method
        cursor.execute("SELECT * FROM tbl_payment_list WHERE id = %s", (olist['p_method_id'],))
        pname = cursor.fetchone()
        if pname:
            pol['p_method_name'] = pname['title']
            pol['p_method_img'] = base64.b64encode(pname['img']).decode('utf-8') if pname['img'] else ''

        # Drop points
        cursor.execute("SELECT * FROM tbl_drop_points WHERE order_id = %s AND uid = %s", (olist['id'], olist['uid']))
        drops = cursor.fetchall()
        result = []
        for row in drops:
            res = {
                'id': row['id'],
                'drop_point_address': row['drop_address'],
                'drop_point_lat': row['drop_lat'],
                'drop_point_lng': row['drop_lng'],
                'drop_point_mobile': row['drop_mobile']
            }
            result.append(res)
        pol['parceldata'] = result

        # Vehicle
        cursor.execute("SELECT * FROM tbl_vehicle WHERE id = %s", (olist['vehicleid'],))
        vname = cursor.fetchone()
        if vname:
            pol['v_type'] = vname['title']
            pol['v_img'] = base64.b64encode(vname['img']).decode('utf-8') if vname['img'] else ''

        # Rider
        if olist['rid'] == 0:
            pol['rider_name'] = ''
            pol['rider_img'] = ''
        else:
            cursor.execute("SELECT * FROM tbl_rider WHERE id = %s", (olist['rid'],))
            riderdata = cursor.fetchone()
            if riderdata:
                pol['rider_name'] = riderdata['title']
                pol['rider_img'] = base64.b64encode(riderdata['rimg']).decode('utf-8') if riderdata['rimg'] else ''

        # Category
        cursor.execute("SELECT * FROM tbl_category WHERE id = %s", (olist['cat_id'],))
        cname = cursor.fetchone()
        if cname:
            pol['cat_img'] = base64.b64encode(cname['cat_img']).decode('utf-8') if cname['cat_img'] else ''
            pol['cat_name'] = cname['cat_name']

        history.append(pol)  # add this order's data to history

    return jsonify({
        "Historyinfo": history,
        "ResponseCode": "200",
        "Result": "true",
        "ResponseMsg": "Order Information Get Successfully!!!"
    })

@mobile_bp.route("/parcel_history", methods=["POST"])
def get_parcel_history():
    conn = get_db_connection()
    data = request.json
    uid = data.get("uid")

    if not uid:
        return jsonify({"ResponseCode": "401", "Result": "false", "ResponseMsg": "Something Went Wrong!"})

    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tbl_parcel WHERE uid = %s ORDER BY id DESC", (uid,))
    rows = cursor.fetchall()

    pols = []
    for row in rows:
        pol = {
            "package_number": f"PARCEL#{row['id']}",
            "orderid": row["id"],
            "pick_address": row["pickup_address"],
            "drop_address": row["drop_address"],
            "logistic_date": str(row["order_date"]),  # ensure date is string
            "total": row["total"],
            "status": row["status"],
            "transaction_id": row["transaction_id"].decode("utf-8") if isinstance(row["transaction_id"], bytes) else row["transaction_id"],
            "parcel_weight": row["parcel_weight"].decode("utf-8") if isinstance(row["parcel_weight"], bytes) else row["parcel_weight"],
            "parcel_dimension": row["parcel_dimension"].decode("utf-8") if isinstance(row["parcel_dimension"], bytes) else row["parcel_dimension"],
        }

        cursor2 = conn.cursor()
        cursor2.execute("SELECT * FROM tbl_payment_list WHERE id = %s", (row["p_method_id"],))
        payment = cursor2.fetchone()
        if payment["img"]:
            if isinstance(payment["img"], bytes):
                pol["p_method_img"] = base64.b64encode(payment["img"]).decode("utf-8")
            else:
                pol["p_method_img"] = payment["img"]
        else:
            pol["p_method_img"] = None
        
        pols.append(pol)

    return jsonify({
        "LogisticHistory": pols,
        "ResponseCode": "200",
        "Result": "true",
        "ResponseMsg": "Parcel Order Information Get Successfully!!!"
    })

@mobile_bp.route("/parcel_information", methods=["POST"])
def parcel_information():
    data = request.get_json()
    
    if not data or not data.get("uid") or not data.get("order_id"):
        return jsonify({
            "ResponseCode": "401",
            "Result": "false",
            "ResponseMsg": "Something Went Wrong!"
        })

    uid = data["uid"]
    order_id = data["order_id"]

    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch parcel/order details
    cursor.execute("SELECT * FROM tbl_parcel WHERE uid=%s AND id=%s", (uid, order_id))
    olist = cursor.fetchone()

    if not olist:
        conn.close()
        return jsonify({
            "ResponseCode": "404",
            "Result": "false",
            "ResponseMsg": "Order not found"
        })

    pol = {
        "package_number": f"PARCEL#{olist['id']}",
        "orderid": olist["id"],
        "pick_address": olist["pickup_address"],
        "pick_lat": olist["pick_lat"],
        "pick_lng": olist["pick_long"],
        "drop_address": olist["drop_address"],
        "drop_lat": olist["drop_lat"],
        "drop_long": olist["drop_long"],
        "pick_pincode": olist["pick_pincode"],
        "drop_pincode": olist["drop_pincode"],
        "parcel_weight": olist["parcel_weight"],
        "parcel_dimension": olist["parcel_dimension"].split("x"),
        "logistic_date": str(olist["order_date"]),
        "total": olist["total"],
        "transaction_id": olist["transaction_id"],
        "status": olist["status"]
    }

    # Payment method
    cursor.execute("SELECT * FROM tbl_payment_list WHERE id=%s", (olist["p_method_id"],))
    payment = cursor.fetchone()
    if payment:
        img_value = payment["img"]
        if isinstance(img_value, bytes):
            try:
                img_value = img_value.decode("utf-8")  # if URL stored as bytes
            except UnicodeDecodeError:
                import base64
                img_value = base64.b64encode(img_value).decode("utf-8")  # raw binary → base64
        pol["p_method_name"] = payment["title"]
        pol["p_method_img"] = img_value
    else:
        pol["p_method_name"] = None
        pol["p_method_img"] = None

    # Rider info
    if olist["rid"] == 0:
        pol["rider_name"] = ""
        pol["rider_img"] = ""
    else:
        cursor.execute("SELECT * FROM tbl_rider WHERE id=%s", (olist["rid"],))
        riderdata = cursor.fetchone()
        if riderdata:
            pol["rider_name"] = riderdata["title"]
            rimg_value = riderdata["rimg"]
            if isinstance(rimg_value, bytes):
                try:
                    rimg_value = rimg_value.decode("utf-8")
                except UnicodeDecodeError:
                    import base64
                    rimg_value = base64.b64encode(rimg_value).decode("utf-8")
            pol["rider_img"] = rimg_value
        else:
            pol["rider_name"] = ""
            pol["rider_img"] = ""

    conn.close()

    return jsonify({
        "LogisticInfo": pol,
        "ResponseCode": "200",
        "Result": "true",
        "ResponseMsg": "Logistic Order Information Get Successfully!!!"
    })

@mobile_bp.route("/getproduct", methods=["POST"])
def get_data():
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # ---------------- Main Categories ----------------
        logger.debug("Fetching main categories from tbl_pcat...")
        cursor.execute("SELECT * FROM tbl_pcat WHERE status=%s", (1,))
        maincat_result = cursor.fetchall()
        logger.debug("Fetched %d main categories", len(maincat_result))

        cat_arr = []

        for maincat_row in maincat_result:
            main_cat_id = maincat_row['id']
            main_cat_title = maincat_row['title']
            logger.debug("Processing main category ID=%s, Title=%s", main_cat_id, main_cat_title)

            # ---------------- Subcategories ----------------
            logger.debug("Fetching subcategories for main category ID=%s", main_cat_id)
            cursor.execute(
                "SELECT * FROM tbl_subcat WHERE status=%s AND cat_id=%s",
                (1, main_cat_id)
            )
            subcat_result = cursor.fetchall()
            logger.debug("Fetched %d subcategories for main category ID=%s", len(subcat_result), main_cat_id)

            subcat_arr = []
            for subcat_row in subcat_result:
                subcat_id = subcat_row['id']
                subcat_title = subcat_row['title']
                logger.debug("Processing subcategory ID=%s, Title=%s", subcat_id, subcat_title)

                # ---------------- Products ----------------
                logger.debug("Fetching products for cat_id=%s, subcat_id=%s", main_cat_id, subcat_id)
                cursor.execute(
                    "SELECT * FROM tbl_product WHERE status=%s AND cat_id=%s AND subcat_id=%s",
                    (1, main_cat_id, subcat_id)
                )
                product_result = cursor.fetchall()
                logger.debug("Fetched %d products for subcategory ID=%s", len(product_result), subcat_id)

                product_arr = []
                for product_row in product_result:
                    product_id = product_row['id']
                    product_title = product_row['title']
                    product_price = product_row['price']
                    logger.debug("Adding product ID=%s, Title=%s, Price=%s", product_id, product_title, product_price)

                    product_arr.append({
                        "product_id": product_id,
                        "product_title": product_title,
                        "product_price": product_price
                    })

                subcat_arr.append({
                    "subcat_id": subcat_id,
                    "subcat_title": subcat_title,
                    "product_data": product_arr
                })

            cat_arr.append({
                "main_cat_id": main_cat_id,
                "main_cat_title": main_cat_title,
                "subcat_data": subcat_arr
            })

        # ---------------- Vehicle Data ----------------
        vehiid = 1  # replace with actual value (equivalent to $set['vehiid'])
        logger.debug("Fetching vehicle data for vehicle ID=%s", vehiid)
        cursor.execute("SELECT ukms, uprice, aprice FROM tbl_vehicle WHERE id=%s", (vehiid,))
        result = cursor.fetchone()
        logger.debug("Vehicle data fetched: %s", result)

        # ---------------- Response ----------------
        response_arr = {
            "CategoryData": cat_arr,
            "vehicle_Data": result,
            "ResponseCode": 200,
            "Result": True,
            "ResponseMsg": "Data Get Successfully!"
        }
        logger.debug("Final response prepared successfully")

        return jsonify(response_arr)

    except Exception as e:
        logger.error("Error occurred: %s", str(e), exc_info=True)
        return jsonify({
            "ResponseCode": 500,
            "Result": False,
            "ResponseMsg": "Internal Server Error"
        }), 500

    finally:
        conn.close()
        logger.debug("Database connection closed.")

# @mobile_bp.route("/paymentgateway", methods=["POST"])
# def get_payments():
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     try:
#         # ---------------- Fetch Payment List ----------------
#         logger.debug("Executing query to fetch payment gateways...")
#         cursor.execute("SELECT * FROM tbl_payment_list WHERE status=%s", (1,))
#         rows = cursor.fetchall()
#         logger.debug("Query executed successfully, fetched %d rows", len(rows))

#         # ---------------- Prepare Response ----------------
#         response_arr = {
#             "paymentdata": rows,
#             "ResponseCode": "200",
#             "Result": "true",
#             "ResponseMsg": "Payment Gateway List Founded!"
#         }
#         logger.debug("Response prepared successfully with payment data")

#         return jsonify(response_arr)

#     except Exception as e:
#         logger.error("Error occurred while fetching payment data: %s", str(e), exc_info=True)
#         return jsonify({
#             "ResponseCode": "500",
#             "Result": "false",
#             "ResponseMsg": "Internal Server Error"
#         }), 500

#     finally:
#         conn.close()
#         logger.debug("Database connection closed.")

@mobile_bp.route("/paymentgateway", methods=["POST","GET"])
def get_payment_list():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()  # dict results

        cursor.execute("SELECT * FROM tbl_payment_list WHERE p_show = 1")
        rows = cursor.fetchall()

        def safe_convert(value):
            if isinstance(value, bytes):
                try:
                    # Try decode as UTF-8 text
                    return value.decode("utf-8")
                except UnicodeDecodeError:
                    # If not decodable, return as base64 string
                    return base64.b64encode(value).decode("utf-8")
            return value

        rows = [{k: safe_convert(v) for k, v in row.items()} for row in rows]

        response = {
            "paymentdata": rows,
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Payment Gateway List Found!"
        }
        return jsonify(response)

    except Exception as e:
        return jsonify({
            "paymentdata": [],
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": f"Error: {str(e)}"
        })

    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()

# def get_payment_list():
#     try:
#         # Connect to DB
#         conn = get_db_connection()
#         cursor = conn.cursor()

#         # Query active payment gateways
#         cursor.execute("SELECT * FROM tbl_payment_list WHERE status = 1")
#         rows = cursor.fetchall()

#         # Convert rows to list of dicts
#         columns = [desc[0] for desc in cursor.description]  # column names
#         payment_list = []
#         for row in rows:
#             row_dict = {}
#             for col, val in zip(columns, row):
#                 # Convert bytes to string if needed
#                 if isinstance(val, bytes):
#                     val = val.decode('utf-8')
#                 row_dict[col] = val
#             payment_list.append(row_dict)

#         # Build response
#         response = {
#             "paymentdata": payment_list,
#             "ResponseCode": "200",
#             "Result": "true",
#             "ResponseMsg": "Payment Gateway List Found!"
#         }

#         return jsonify(response)

#     except Exception as e:
#         # Error handling
#         return jsonify({
#             "paymentdata": [],
#             "ResponseCode": "500",
#             "Result": "false",
#             "ResponseMsg": f"Error: {str(e)}"
#         })

#     finally:
#         if 'cursor' in locals(): cursor.close()
#         if 'conn' in locals(): conn.close()
# def get_payments():
#     conn = get_db_connection()
#     cursor = conn.cursor()

#     try:
#         # ---------------- Validate Request ----------------
#         data = request.get_json(silent=True)  # safe JSON parsing
#         logger.debug("Incoming request payload: %s", data)

#         if not data or len(data) == 0:
#             logger.warning("Empty or missing JSON payload received.")
#             return jsonify({
#                 "ResponseCode": "400",
#                 "Result": "false",
#                 "ResponseMsg": "Invalid request: missing required data"
#             }), 400

#         # ✅ If you expect specific keys, validate here
#         required_keys = []   # e.g., ["user_id", "amount"]
#         missing = [k for k in required_keys if k not in data]
#         if missing:
#             logger.warning("Request missing required keys: %s", missing)
#             return jsonify({
#                 "ResponseCode": "400",
#                 "Result": "false",
#                 "ResponseMsg": f"Missing required fields: {', '.join(missing)}"
#             }), 400

#         # ---------------- Fetch Payment List ----------------
#         logger.debug("Executing query to fetch payment gateways...")
#         cursor.execute("SELECT * FROM tbl_payment_list WHERE status=%s", (1,))
#         rows = cursor.fetchall()
#         logger.debug("Query executed successfully, fetched %d rows", len(rows))

#         # ---------------- Prepare Response ----------------
#         response_arr = {
#             "paymentdata": rows,
#             "ResponseCode": "200",
#             "Result": "true",
#             "ResponseMsg": "Payment Gateway List Founded!"
#         }
#         logger.debug("Response prepared successfully with %d payment gateways", len(rows))

#         return jsonify(response_arr)

#     except Exception as e:
#         logger.error("Error occurred while fetching payment data: %s", str(e), exc_info=True)
#         return jsonify({
#             "ResponseCode": "500",
#             "Result": "false",
#             "ResponseMsg": "Internal Server Error"
#         }), 500

#     finally:
#         conn.close()
#         logger.debug("Database connection closed.")


@mobile_bp.route("/wallet_up", methods=["POST"])
def update_wallet():
    try:
        data = request.get_json()

        uid = data.get("uid")
        wallet = data.get("wallet")

        # Validate input
        if not uid or not wallet:
            return jsonify({
                "ResponseCode": "401",
                "Result": "false",
                "ResponseMsg": "Something Went Wrong!"
            })

        # Connect to DB
        conn = get_db_connection()
        cursor = conn.cursor()

        # Check if user exists
        cursor.execute("SELECT * FROM tbl_user WHERE id = %s", (uid,))
        user = cursor.fetchone()

        if not user:
            return jsonify({
                "ResponseCode": "401",
                "Result": "false",
                "ResponseMsg": "User Deactivate By Admin!!!!"
            })

        # Update wallet balance
        new_balance = user["wallet"] + float(wallet)
        cursor.execute("UPDATE tbl_user SET wallet = %s WHERE id = %s", (new_balance, uid))

        # Insert into wallet_report
        cursor.execute("""
            INSERT INTO wallet_report (uid, message, status, amt) 
            VALUES (%s, %s, %s, %s)
        """, (uid, "Wallet Balance Added!!", "Credit", wallet))

        conn.commit()

        # Fetch updated balance
        cursor.execute("SELECT wallet FROM tbl_user WHERE id = %s", (uid,))
        updated_user = cursor.fetchone()

        return jsonify({
            "wallet": updated_user["wallet"],
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Wallet Update successfully!"
        })

    except Error as e:
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": str(e)
        })

    finally:
        if conn.is_connected():
            cursor.close()
            conn.close()

@mobile_bp.route("/wallet_report", methods=["POST"])
def wallet_report():
    logger.info("wallet_report is called.")
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        data = request.get_json()
        logger.info(f"Incoming request payload: {data}")

        uid = data.get("uid")

        # Validation
        if not uid:
            logger.warning("Validation failed: UID missing")
            return jsonify({
                "ResponseCode": "401",
                "Result": "false",
                "ResponseMsg": "Something Went Wrong!"
            })

        conn = get_db_connection()
        cursor = conn.cursor()

        # Check user existence
        cursor.execute("SELECT * FROM tbl_user WHERE id = %s", (uid,))
        user = cursor.fetchone()

        if not user:
            logger.warning(f"User not found for UID={uid}")
            return jsonify({
                "ResponseCode": "401",
                "Result": "false",
                "ResponseMsg": "Request To Update Own Device!!!!"
            })

        logger.info(f"User {uid} found, wallet balance = {user['wallet']}")

        # Get wallet balance
        wallet_balance = user["wallet"]

        # Fetch wallet transactions
        cursor.execute("""
            SELECT message, status, amt
            FROM wallet_report
            WHERE uid = %s
            ORDER BY id DESC
        """, (uid,))
        transactions = cursor.fetchall()

        myarray = []
        total_credit, total_debit = 0, 0

        for row in transactions:
            if row["status"] == "Credit":
                total_credit += row["amt"]
            else:
                total_debit += row["amt"]

            myarray.append({
                "message": row["message"],
                "status": row["status"],
                "amt": row["amt"]
            })

        logger.info(
            f"Wallet repory the genreated for the  UID={uid}: "
            f"{len(myarray)} transactions of the wallet report "
            f"Credit={total_credit}, Debit={total_debit}"
        )

        return jsonify({
            "Walletitem": myarray,
            "wallet": wallet_balance,
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Wallet Report Get Successfully!"
        })

    except Exception as e:
        logger.exception("Error processing wallet_report request")
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": "Internal Server Error"
        })

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

@mobile_bp.route("/vehiclelist", methods=["POST"])
def vehicle_list():
    try:
        data = request.get_json()
        longitude = data.get("long")
        latitude = data.get("lat")

        conn = get_db_connection()
        cursor = conn.cursor()

        # Get zone using spatial function
        cursor.execute(
            "SELECT * FROM zones WHERE ST_Contains(coordinates, GeomFromText(%s))",
            (f"POINT({longitude} {latitude})",)
        )
        zone = cursor.fetchone()
        if not zone:
            return jsonify({
                "ResponseCode": "404",
                "Result": "false",
                "ResponseMsg": "Zone not found!"
            })
        zoneid = zone["id"]

        # Get active vehicles
        cursor.execute("SELECT * FROM tbl_vehicle WHERE status = 1")
        vehicles = cursor.fetchall()
        arr = []

        for v in vehicles:
            vehicle_data = {
                "id": v["id"],
                "title": v["title"],
                "img": v["img"],
                "description": v["description"],
                "capcity": v["capcity"],
                "size": v["size"],
                "start_distance": v["ukms"],
                "start_price": v["uprice"],
                "after_price": v["aprice"],
                "time_taken": v["ttime"]
            }

            # Check if vehicle is available in zone
            cursor.execute(
                "SELECT COUNT(*) as cnt FROM tbl_rider WHERE dzone = %s AND vehiid = %s",
                (zoneid, v["id"])
            )
            check = cursor.fetchone()
            vehicle_data["is_available"] = "1" if check["cnt"] > 0 else "0"

            arr.append(vehicle_data)

        # Get active payment methods
        cursor.execute("SELECT * FROM tbl_payment_list WHERE status = 1")
        paymentdata = cursor.fetchall()

        # Get active categories
        cursor.execute("SELECT * FROM tbl_category WHERE cat_status = 1")
        categories = cursor.fetchall()

        return jsonify({
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Vehicle List Get Successfully!!!",
            "Vehiclelist": arr,
            "Paymentdata": paymentdata,
            "Categorylist": categories
        })

    except Error as e:
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": str(e)
        })
    finally:
        if 'conn' in locals() and conn.is_connected():
            cursor.close()
            conn.close()


@mobile_bp.route('/pagelist', methods=['POST'])
def page_list():
    # Read JSON input (though not used in this case, just like PHP)
    data = request.get_json()
    conn = get_db_connection()
    cursor = conn.cursor()
    # Query active pages
    cursor.execute("SELECT * FROM tbl_page WHERE status = 1")
    rows = cursor.fetchall()

    pages = []
    for row in rows:
        pol = {
            "title": row["title"],
            "description": row["description"]
        }
        pages.append(pol)

    # Prepare response
    if not pages:
        return jsonify({
            "pagelist": pages,
            "ResponseCode": "200",
            "Result": "false",
            "ResponseMsg": "Pages Not Founded!"
        })
    else:
        return jsonify({
            "pagelist": pages,
            "ResponseCode": "200",
            "Result": "true",
            "ResponseMsg": "Pages List Founded!"
        })

#order_now
@mobile_bp.route("/order_now")
def place_order():
    data = request.get_json()
    conn = get_db_connection()
    cursor = conn.cursor()
    uid = data.get("uid")
    if not uid:
        return jsonify({"ResponseCode": "401", "Result": "false", "ResponseMsg": "Something Went Wrong!"})

    # Check wallet balance
    cursor.execute("SELECT wallet, name FROM tbl_user WHERE id=%s", (uid,))
    user = cursor.fetchone()
    if not user:
        return jsonify({"ResponseCode": "401", "Result": "false", "ResponseMsg": "User Not Found!"})

    wallet_balance = float(user["wallet"])
    wall_amt = float(data.get("wall_amt", 0))

    if wallet_balance < wall_amt:
        return jsonify({
            "ResponseCode": "200",
            "Result": "false",
            "ResponseMsg": "Wallet Balance Not There As Per Order Refresh One Time Screen!!!",
            "wallet": wallet_balance
        })

    # Extract order data
    pick_address = data.get("pick_address")
    pick_lat = data.get("pick_lat")
    pick_lng = data.get("pick_lng")
    subtotal = data.get("subtotal")
    vehicleid = data.get("vehicleid")
    cou_id = data.get("cou_id")
    cou_amt = float(data.get("cou_amt", 0))
    transaction_id = data.get("transaction_id")
    o_total = float(data.get("o_total", 0))
    p_method_id = data.get("p_method_id")
    cat_id = data.get("cat_id")
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Find zone
    cursor.execute("""
        SELECT id FROM zones 
        WHERE ST_Contains(coordinates, GeomFromText(%s))
    """, (f"POINT({pick_lng} {pick_lat})",))
    zone = cursor.fetchone()
    zoneid = zone["id"] if zone else None

    # Insert order
    cursor.execute("""
        INSERT INTO tbl_order 
        (dzone, subtotal, uid, odate, p_method_id, pick_address, pick_lat, 
        cou_id, cou_amt, o_total, pick_lng, trans_id, wall_amt, vehicleid, cat_id)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """, (zoneid, subtotal, uid, timestamp, p_method_id, pick_address, pick_lat,
          cou_id, cou_amt, o_total, pick_lng, transaction_id, wall_amt, vehicleid, cat_id))
    db.commit()
    oid = cursor.lastrowid

    # Insert drop points
    for parcel in data.get("ParcelData", []):
        cursor.execute("""
            INSERT INTO tbl_drop_points
            (order_id, uid, drop_address, drop_lat, drop_lng, drop_name, drop_mobile, status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'pending')
        """, (oid, uid, parcel["drop_address"], parcel["drop_lat"], parcel["drop_lng"],
              parcel["drop_name"], parcel["drop_mobile"]))
    db.commit()

    # Deduct wallet if used
    if wall_amt > 0:
        new_wallet = wallet_balance - wall_amt
        cursor.execute("UPDATE tbl_user SET wallet=%s WHERE id=%s", (new_wallet, uid))
        cursor.execute("""
            INSERT INTO wallet_report (uid, message, status, amt)
            VALUES (%s,%s,'Debit',%s)
        """, (uid, f"Wallet Used in Order Id#{oid}", wall_amt))
        db.commit()

    # OneSignal notifications
    headers = {"Content-Type": "application/json; charset=utf-8"}

    # Notify Customer
    customer_payload = {
        "app_id": "ONESIGNAL_USER_APP_KEY",
        "included_segments": ["Active Users"],
        "data": {"order_id": oid},
        "filters": [{"field": "tag", "key": "userid", "relation": "=", "value": str(uid)}],
        "contents": {"en": f"{user['name']}, Your Order #{oid} Has Been Received."},
        "headings": {"en": "Order Received!!"},
        "big_picture": site_url() + "/multidemand/order_process_img/received.png"
    }
    requests.post("https://onesignal.com/api/v1/notifications",
                  headers={**headers, "Authorization": "Basic ONESIGNAL_USER_HASH"},
                  json=customer_payload)

    # Notify Drivers
    driver_payload = {
        "app_id": "ONESIGNAL_DRIVER_APP_KEY",
        "included_segments": ["Active Users"],
        "data": {"order_id": oid},
        "filters": [
            {"field": "tag", "key": "vehicleid", "relation": "=", "value": str(vehicleid)},
            {"operator": "and"},
            {"field": "tag", "key": "dzoneid", "relation": "=", "value": str(zoneid)}
        ],
        "contents": {"en": "New Order Arrival!!"},
        "headings": {"en": "Check Order And Accept!!"}
    }
    requests.post("https://onesignal.com/api/v1/notifications",
                  headers={**headers, "Authorization": "Basic ONESIGNAL_DRIVER_HASH"},
                  json=driver_payload)

    # Final wallet fetch
    cursor.execute("SELECT wallet FROM tbl_user WHERE id=%s", (uid,))
    new_wallet = cursor.fetchone()["wallet"]

    return jsonify({
        "ResponseCode": "200",
        "Result": "true",
        "ResponseMsg": "Order Placed Successfully!!!",
        "wallet": new_wallet,
        "order_id": oid
    })

#map_info.php
@mobile_bp.route("/map_info")
def get_pages():
    try:
        # Establish DB connection
        conn = get_db_connection()
        cursor = conn.cursor()

        # Fetch active pages
        cursor.execute("SELECT * FROM tbl_page WHERE status=1")
        rows = cursor.fetchall()

        pages = []
        for row in rows:
            pages.append({
                "title": row["title"],
                "description": row["description"]
            })

        # If no pages found
        if not pages:
            response = {
                "pagelist": pages,
                "ResponseCode": "200",
                "Result": "false",
                "ResponseMsg": "Pages Not Founded!"
            }
        else:
            response = {
                "pagelist": pages,
                "ResponseCode": "200",
                "Result": "true",
                "ResponseMsg": "Pages List Founded!"
            }

        return jsonify(response)

    except Exception as e:
        # Handle unexpected errors
        return jsonify({
            "ResponseCode": "500",
            "Result": "false",
            "ResponseMsg": f"Internal Server Error: {str(e)}"
        })

    finally:
        if conn.is_connected():
            cursor.close()
            conn.close()

# def making map 