from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
import boto3 
from datetime import datetime
import json,uuid
from decimal import Decimal

app = Flask(__name__)
app.secret_key = 'your_very_secret_key_12345'  # Change for production!

dynamodb = boto3.resource('dynamodb', region_name='ap-south-1')  # e.g., 'us-east-1'
users_table = dynamodb.Table('Users')
orders_table = dynamodb.Table('Orders')

# temporary in-memory order list for offline/testing mode
orders = []


# # ================== TEMPORARY DATA STORES ==================
# built-in users for quick local testing. these are used if DynamoDB is
# unavailable or if you prefer not to configure AWS credentials.
# add as many accounts as you like; passwords are hashed with werkzeug.
users = {
    'yuga': generate_password_hash('yuga@18'),
    'admin': generate_password_hash('adminpass')  # default admin account
}

# NOTE: the login/signup routes will try DynamoDB first but fall back to
# this in-memory dictionary when a database error occurs.


products = {
    'non_veg_pickles': [
        {'id': 1, 'name': 'Chicken Pickle', 'weights': {'250': 600, '500': 1200, '1000': 1800}},
        {'id': 2, 'name': 'Fish Pickle', 'weights': {'250': 200, '500': 400, '1000': 800}},
        {'id': 3, 'name': 'Gongura Mutton', 'weights': {'250': 400, '500': 800, '1000': 1600}},
        {'id': 4, 'name': 'Mutton Pickle', 'weights': {'250': 400, '500': 800, '1000': 1600}},
        {'id': 5, 'name': 'Gongura Prawns', 'weights': {'250': 600, '500': 1200, '1000': 1800}},
        {'id': 6, 'name': 'Chicken Pickle (Gongura)', 'weights': {'250': 350, '500': 700, '1000': 1050}}
    ],
    'veg_pickles': [
        {'id': 7, 'name': 'Traditional Mango Pickle', 'weights': {'250': 150, '500': 280, '1000': 500}},
        {'id': 8, 'name': 'Zesty Lemon Pickle', 'weights': {'250': 120, '500': 220, '1000': 400}},
        {'id': 9, 'name': 'Tomato Pickle', 'weights': {'250': 130, '500': 240, '1000': 450}},
        {'id': 10, 'name': 'Kakarakaya Pickle', 'weights': {'250': 130, '500': 240, '1000': 450}},
        {'id': 11, 'name': 'Chintakaya Pickle', 'weights': {'250': 130, '500': 240, '1000': 450}},
        {'id': 12, 'name': 'Spicy Pandu Mirchi', 'weights': {'250': 130, '500': 240, '1000': 450}}
    ],  # Add your veg pickle products here
    'snacks': [
        {'id': 7, 'name': 'Banana Chips', 'weights': {'250': 300, '500': 600, '1000': 800}},
        {'id': 8, 'name': 'Crispy Aam-Papad', 'weights': {'250': 150, '500': 300, '1000': 600}},
        {'id': 9, 'name': 'Crispy Chekka Pakodi', 'weights': {'250': 50, '500': 100, '1000': 200}},
        {'id': 10, 'name': 'Boondhi Acchu', 'weights': {'250': 300, '500': 600, '1000': 900}},
        {'id': 11, 'name': 'Chekkalu', 'weights': {'250': 350, '500': 700, '1000': 1000}},
        {'id': 12, 'name': 'Ragi Laddu', 'weights': {'250': 350, '500': 700, '1000': 1000}},
        {'id': 13, 'name': 'Dry Fruit Laddu', 'weights': {'250': 500, '500': 1000, '1000': 1500}},
        {'id': 14, 'name': 'Kara Boondi', 'weights': {'250': 250, '500': 500, '1000': 750}},
        {'id': 15, 'name': 'Gavvalu', 'weights': {'250': 250, '500': 500, '1000': 750}},
        {'id': 16, 'name': 'Kaju Chikki', 'weights': {'250': 250, '500': 500, '1000': 750}},
        {'id': 17, 'name': 'PeaNut Chikki', 'weights': {'250': 250, '500': 500, '1000': 750}},
        {'id': 18, 'name': 'Rava Laddu', 'weights': {'250': 250, '500': 500, '1000': 750}}
    ]        # Add your snack products here
}

# ================== AUTHENTICATION ROUTES ==================
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        role = request.form.get('role', 'user')
        username = request.form['username']
        password = request.form['password']

        # role enforcement for clarity
        if role == 'admin' and username != 'admin':
            return render_template('login.html', error='Use admin credentials to login as admin')
        if role == 'user' and username == 'admin':
            return render_template('login.html', error='Choose "Admin" role to login as admin')

        try:
            # attempt to fetch user from DynamoDB
            response = users_table.get_item(Key={'username': username})
            if 'Item' not in response:
                # will be handled below by fallback
                raise KeyError('not found')

            user = response['Item']
            if 'password' not in user:
                raise KeyError('no password field')

            db_password = user['password']
        except Exception as e:
            # log the error and fall back to the local users dict
            app.logger.error(f"Database error: {str(e)} - falling back to local users")
            if username in users:
                db_password = users[username]
            else:
                return render_template('login.html', error='User not found', body_class='auth-page')

        # at this point we have a hashed password in db_password
        if check_password_hash(db_password, password):
            session['logged_in'] = True
            session['username'] = username
            session.setdefault('cart', [])
            # admins go straight to the orders page
            if username == 'admin':
                return redirect(url_for('admin_orders'))
            return redirect(url_for('home'))

        return render_template('login.html', error='Invalid password', body_class='auth-page')


    return render_template('login.html', body_class='auth-page')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username'].strip()
        email = request.form['email'].strip()
        password = request.form['password']

        # prevent registration of special accounts
        if username.lower() == 'admin':
            return render_template('signup.html', error='Cannot register admin user', body_class='auth-page')

        try:
            # first check DynamoDB for existing username
            response = users_table.get_item(Key={'username': username})
            if 'Item' in response:
                return render_template('signup.html', error='Username already exists', body_class='auth-page')

            # also ensure it doesn’t collide with our local store
            if username in users:
                return render_template('signup.html', error='Username already exists', body_class='auth-page')

            # Hash password and attempt to persist user
            hashed_password = generate_password_hash(password)
            try:
                users_table.put_item(
                    Item={
                        'username': username,
                        'email': email,
                        'password': hashed_password
                    }
                )
            except Exception as db_err:
                app.logger.error(f"Dynamo write failed: {db_err} - falling back to local users")
                users[username] = hashed_password

            return redirect(url_for('login'))

        except Exception as e:
            # Database lookup failed; use local store instead
            app.logger.error(f"Signup error (db): {str(e)} - using local store")
            if username in users:
                return render_template('signup.html', error='Username already exists', body_class='auth-page')
            users[username] = generate_password_hash(password)
            return redirect(url_for('login'))

    return render_template('signup.html', body_class='auth-page')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ================== PRODUCT PAGE ROUTES ==================
@app.route('/home')
def home():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    return render_template('home.html')

@app.route('/non_veg_pickles')
def non_veg_pickles():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    return render_template('non_veg_pickles.html', products=products['non_veg_pickles'])

@app.route('/veg_pickles')
def veg_pickles():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    # Simply pass all products without filtering
    return render_template('veg_pickles.html', products=products['veg_pickles'])

@app.route('/snacks')
def snacks():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    return render_template('snacks.html', products=products['snacks'])

# ================== CART FUNCTIONALITY ==================
@app.route('/cart')
def cart():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    return render_template('cart.html')

@app.route('/checkout', methods=['GET', 'POST'])
def checkout():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    error_message = None  # Variable to hold error messages

    if request.method == 'POST':
        try:
            # Extract form data safely
            name = request.form.get('name', '').strip()
            address = request.form.get('address', '').strip()
            phone = request.form.get('phone', '').strip()
            payment_method = request.form.get('payment', '').strip()
            
            # Validate inputs
            if not all([name, address, phone, payment_method]):
                return render_template('checkout.html', error="All fields are required.")

            if not phone.isdigit() or len(phone) != 10:
                return render_template('checkout.html', error="Phone number must be exactly 10 digits.")

            # Get cart data from hidden inputs
            cart_data = request.form.get('cart_data', '[]')
            total_amount = request.form.get('total_amount', '0')

            try:
                cart_items = json.loads(cart_data)
                total_amount = Decimal(total_amount)  # ✅ Convert to Decimal for DynamoDB
            except (json.JSONDecodeError, ValueError):
                return render_template('checkout.html', error="Invalid cart data format.")

            # Ensure cart is not empty
            if not cart_items:
                return render_template('checkout.html', error="Your cart is empty.")

            # Prepare order dict
            order = {
                'order_id': str(uuid.uuid4()),
                'username': session.get('username', 'Guest'),
                'name': name,
                'address': address,
                'phone': phone,
                'items': cart_items,
                'total_amount': str(total_amount),  # ✅ Convert Decimal to string to avoid JSON issues
                'payment_method': payment_method,
                'timestamp': datetime.now().isoformat()
            }
            # Store order in DynamoDB and/or local list
            try:
                orders_table.put_item(Item=order)
            except Exception as db_error:
                app.logger.error(f"DynamoDB Error: {db_error} - saving locally instead")
            # always keep local copy in case DynamoDB is unavailable later
            orders.append(order)

            # Redirect to success page with success message
            return redirect(url_for('sucess', message="Your order has been placed successfully!"))  # ✅ Fixed typo

        except Exception as e:
            print(f"Checkout error: {str(e)}")
            return render_template('checkout.html', error="An unexpected error occurred. Please try again.")

    return render_template('checkout.html')  # Render checkout page for GET request


@app.route('/sucess')
def sucess():  # ✅ Match function name with url_for('sucess')
    return render_template('sucess.html')


@app.route('/admin/orders')
def admin_orders():
    # only admin user may view this page
    if session.get('username') != 'admin':
        return redirect(url_for('login'))

    # try to read from DynamoDB, fall back to local list if necessary
    try:
        response = orders_table.scan()
        order_list = response.get('Items', [])
    except Exception as e:
        app.logger.error(f"Error scanning orders table: {e} - using local orders")
        order_list = orders

    return render_template('admin_orders.html', orders=order_list)


# simple informational pages (about/contact) are just templates;
# they are not served automatically, so we add explicit routes.
@app.route('/about')
def about():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    return render_template('about.html')

@app.route('/contact')
def contact():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    return render_template('contact us.html')


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)  # Add debug=True temporarily
