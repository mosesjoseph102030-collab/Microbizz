from flask import Flask, render_template, redirect, url_for, flash, request
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from models import db, User, Service, Customer, Appointment, Staff
from forms import LoginForm, RegisterForm
from config import Config
from datetime import datetime, date, timedelta, timezone
import os
from dotenv import load_dotenv
import re
from functools import wraps

# ==================== ROUTE DECORATORS ====================

def premium_required(feature_name):
    """Decorator to check if user has access to premium feature"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not check_feature_access(feature_name):
                flash(f'🔒 This feature requires a premium plan. Upgrade to unlock!', 'error')
                return redirect(url_for('pricing'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# Load environment
load_dotenv()

# Initialize Flask
app = Flask(__name__)
app.config.from_object(Config)

# Initialize database
db.init_app(app)

# Initialize Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Create tables
with app.app_context():
    db.create_all()
    print("✅ Database tables created!")


# ==================== HELPER FUNCTIONS ====================

def generate_slug(business_name):
    """Generate unique URL-friendly slug"""
    if not business_name:
        return "salon-" + str(int(datetime.now(timezone.utc).timestamp()))
    
    slug = str(business_name).lower().strip()
    slug = re.sub(r'[^\w\s-]', '', slug)
    slug = re.sub(r'[-\s]+', '-', slug)
    slug = slug[:50]
    
    if not slug:
        slug = "salon"
    
    # Make unique
    original = slug
    counter = 1
    while User.query.filter_by(slug=slug).first():
        slug = f"{original}-{counter}"
        counter += 1
    return slug


# ==================== SUBSCRIPTION HELPERS ====================

def get_plan_limits(plan=None):
    """Get limits for a subscription plan"""
    if plan is None and current_user.is_authenticated:
        plan = current_user.subscription_status
    
    limits = {
        'trial': {
            'max_bookings_per_month': 20,
            'max_staff': 2,
            'max_services': 5,
            'name': 'Free Trial',
            'price': 0
        },
        'free': {
            'max_bookings_per_month': 20,
            'max_staff': 2,
            'max_services': 5,
            'name': 'Free',
            'price': 0
        },
        'pro': {
            'max_bookings_per_month': 999999,
            'max_staff': 999999,
            'max_services': 999999,
            'name': 'Pro',
            'price': 5000
        },
        'business': {
            'max_bookings_per_month': 999999,
            'max_staff': 999999,
            'max_services': 999999,
            'name': 'Business',
            'price': 15000
        }
    }
    
    return limits.get(plan, limits['trial'])


def check_feature_access(feature_name):
    """Check if current user can access a premium feature"""
    if not current_user.is_authenticated:
        return False
    
    plan = current_user.subscription_plan
    
    # Define which plans have access to each feature
    feature_access = {
        # Analytics features
        'advanced_analytics': ['pro', 'business'],
        'export_reports': ['pro', 'business'],
        'revenue_charts': ['pro', 'business'],
        
        # Customer features
        'full_customer_history': ['pro', 'business'],
        'customer_insights': ['business'],
        
        # Staff features
        'staff_performance': ['business'],
        'staff_commissions': ['business'],
        
        # Communication features (coming soon)
        'sms_reminders': ['pro', 'business'],
        'whatsapp_alerts': ['business'],
        'email_marketing': ['business'],
        
        # Business features (coming soon)
        'multiple_locations': ['business'],
        'inventory_management': ['business'],
        'custom_branding': ['business'],
        'api_access': ['business'],
    }
    
    allowed_plans = feature_access.get(feature_name, [])
    return plan in allowed_plans


def check_limit(limit_type):
    """Check if user has reached their plan limit"""
    limits = get_plan_limits()
    
    if limit_type == 'bookings':
        # Count bookings this month
        from datetime import datetime, timedelta
        start_of_month = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0)
        count = Appointment.query.filter(
            Appointment.user_id == current_user.id,
            Appointment.created_at >= start_of_month
        ).count()
        return count >= limits['max_bookings_per_month'], count, limits['max_bookings_per_month']
    
    elif limit_type == 'staff':
        count = Staff.query.filter_by(user_id=current_user.id).count()
        return count >= limits['max_staff'], count, limits['max_staff']
    
    elif limit_type == 'services':
        count = Service.query.filter_by(user_id=current_user.id).count()
        return count >= limits['max_services'], count, limits['max_services']
    
    return False, 0, 0

# ==================== PUBLIC ROUTES ====================

@app.route('/')
def index():
    """Premium landing page"""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return render_template('index.html')


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    """Premium signup page"""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    form = RegisterForm()
    
    if form.validate_on_submit():
        try:
            # Check if email exists
            existing_user = User.query.filter_by(email=form.email.data.lower()).first()
            if existing_user:
                flash('Email already registered.', 'error')
                return render_template('signup.html', form=form)
            
            # Generate slug FIRST
            business_name = form.salon_name.data.strip()
            slug = generate_slug(business_name)
            
            print("="*60)
            print(f"Creating user:")
            print(f"  Business: {business_name}")
            print(f"  Slug: {slug}")
            print(f"  Email: {form.email.data}")
            
            # Calculate trial end
            trial_end = datetime.now(timezone.utc) + timedelta(days=14)
            
            # Create user with ALL required fields
            user = User()
            user.username = form.username.data.strip()
            user.email = form.email.data.lower().strip()
            user.business_name = business_name
            user.phone = form.phone.data.strip()
            user.slug = slug
            user.subscription_status = 'trial'
            user.trial_ends = trial_end
            user.set_password(form.password.data)
            
            # Verify slug is set
            if not user.slug:
                raise ValueError("Slug generation failed!")
            
            print(f"  User slug before save: {user.slug}")
            
            # Save to database
            db.session.add(user)
            db.session.commit()
            
            print(f"✅ User created successfully!")
            print(f"   ID: {user.id}")
            print(f"   Slug: {user.slug}")
            print(f"   Booking URL: /salon/{user.slug}")
            print("="*60)
            
            flash(f'Account created! Your booking page: /salon/{user.slug}', 'success')
            return redirect(url_for('login'))
            
        except Exception as e:
            db.session.rollback()
            print(f"❌ ERROR: {e}")
            import traceback
            traceback.print_exc()
            flash(f'Error creating account: {str(e)}', 'error')
    
    return render_template('signup.html', form=form)


@app.route('/login', methods=['GET', 'POST'])
def login():
    """Premium login page"""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    form = LoginForm()
    
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower()).first()
        
        if user and user.check_password(form.password.data):
            login_user(user, remember=form.remember.data)
            flash('Login successful!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid email or password.', 'error')
    
    return render_template('login.html', form=form)


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Logged out successfully.', 'success')
    return redirect(url_for('index'))


# ==================== DASHBOARD ====================
@app.route('/dashboard')
@login_required
def dashboard():
    """Premium dashboard"""
    try:
        print("="*60)
        print(f"✅ Dashboard loading for: {current_user.email}")
        
        # Check subscription
        if not current_user.is_subscription_active():
            return redirect(url_for('subscription_expired'))
        
        # Get today's date
        today = date.today()
        print(f"📅 Today's date: {today}")
        
        # Calculate stats
        total_bookings = Appointment.query.filter_by(user_id=current_user.id).count()
        print(f"📊 Total bookings: {total_bookings}")
        
        # Today's revenue
        today_completed = Appointment.query.filter(
            Appointment.user_id == current_user.id,
            Appointment.appointment_date == today,
            Appointment.status == 'completed'
        ).all()
        
        today_revenue = sum(apt.service.price for apt in today_completed if apt.service and apt.service.price)
        print(f"💰 Today's revenue: ₦{today_revenue}")
        
        # Staff count
        total_staff = Staff.query.filter_by(user_id=current_user.id).count()
        print(f"👥 Total staff: {total_staff}")
        
        # ✅ TODAY'S UPCOMING BOOKINGS (CRITICAL!)
        upcoming_bookings = Appointment.query.filter(
            Appointment.user_id == current_user.id,
            Appointment.appointment_date == today
        ).order_by(Appointment.appointment_time).all()
        
        print(f"📅 Upcoming bookings for today: {len(upcoming_bookings)}")
        
        if upcoming_bookings:
            print("✅ Bookings found:")
            for apt in upcoming_bookings:
                print(f"  - {apt.customer.name if apt.customer else 'Unknown'}: {apt.service.name if apt.service else 'N/A'} at {apt.appointment_time}")
        else:
            print("⚠️ NO bookings found for today!")
            
            # DEBUG: Check if ANY bookings exist
            all_bookings = Appointment.query.filter_by(user_id=current_user.id).all()
            print(f"📊 Total bookings in database: {len(all_bookings)}")
            if all_bookings:
                print("Sample bookings (any date):")
                for apt in all_bookings[:3]:
                    print(f"  - Date: {apt.appointment_date}, Customer: {apt.customer.name if apt.customer else 'Unknown'}")
        
        # Pending count
        pending_appointments = Appointment.query.filter_by(
            user_id=current_user.id,
            status='pending'
        ).count()
        
        # Services count
        total_services = Service.query.filter_by(user_id=current_user.id).count()
        
        print("="*60)
        
        # ✅ MAKE SURE upcoming_bookings IS PASSED HERE!
        return render_template('dashboard.html',
                             total_bookings=total_bookings,
                             today_revenue=today_revenue,
                             total_staff=total_staff,
                             upcoming_bookings=upcoming_bookings,  # ← CRITICAL LINE!
                             pending_appointments=pending_appointments,
                             total_services=total_services)
        
    except Exception as e:
        print(f"❌ Dashboard error: {e}")
        import traceback
        traceback.print_exc()
        flash('Error loading dashboard.', 'error')
        return redirect(url_for('login'))

     

@app.route('/subscription-expired')
@login_required
def subscription_expired():
    if current_user.is_subscription_active():
        return redirect(url_for('dashboard'))
    
    return f"""
    <h1>Trial Expired</h1>
    <p>Business: {current_user.business_name}</p>
    <p>Trial ended: {current_user.trial_ends}</p>
    <a href="/logout">Logout</a>
    """
# ==================== SERVICES ====================

@app.route('/services')
@login_required
def services():
    if not current_user.is_subscription_active():
        return redirect(url_for('subscription_expired'))
    
    user_services = Service.query.filter_by(user_id=current_user.id).all()
    booking_url = f"{request.host_url}salon/{current_user.slug}"
    
    return render_template('service.html', 
                         services=user_services,
                         booking_url=booking_url)


@app.route('/services/add', methods=['POST'])
@login_required
def add_service():
    if not current_user.is_subscription_active():
        return redirect(url_for('subscription_expired'))
    
    limit_reached, current_count, max_count = check_limit('services')
    if limit_reached:
        flash(f'⚠️ Service limit reached! You have {current_count}/{max_count} services. Upgrade to add more.', 'error')
      
        return redirect(url_for('pricing'))
    try:
        service = Service(
            user_id=current_user.id,
            name=request.form.get('name'),
            price=int(request.form.get('price')),
            duration=int(request.form.get('duration')),
            description=request.form.get('description', '')
        )
        
        db.session.add(service)
        db.session.commit()
        
        flash(f'Service "{service.name}" added!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    
    return redirect(url_for('services'))


@app.route('/services/delete/<int:service_id>', methods=['POST'])
@login_required
def delete_service(service_id):
    service = Service.query.get_or_404(service_id)
    
    if service.user_id != current_user.id:
        flash('Unauthorized.', 'error')
        return redirect(url_for('services'))
    
    try:
        db.session.delete(service)
        db.session.commit()
        flash('Service deleted!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    
    return redirect(url_for('services'))


# ==================== BOOKINGS ====================

@app.route('/bookings')
@login_required
def bookings():
    if not current_user.is_subscription_active():
        return redirect(url_for('subscription_expired'))
    
    all_appointments = Appointment.query.filter_by(
        user_id=current_user.id
    ).order_by(
        Appointment.appointment_date.desc(),
        Appointment.appointment_time.desc()
    ).all()
    
    pending = [a for a in all_appointments if a.status == 'pending']
    confirmed = [a for a in all_appointments if a.status == 'confirmed']
    completed = [a for a in all_appointments if a.status == 'completed']
    cancelled = [a for a in all_appointments if a.status == 'cancelled']
    
    return render_template('bookings.html',
                         all_appointments=all_appointments,
                         pending=pending,
                         confirmed=confirmed,
                         completed=completed,
                         cancelled=cancelled)


@app.route('/bookings/update/<int:booking_id>/<status>', methods=['POST'])
@login_required
def update_booking(booking_id, status):
    if status not in ['pending', 'confirmed', 'completed', 'cancelled']:
        flash('Invalid status.', 'error')
        return redirect(url_for('bookings'))
    
    appointment = Appointment.query.get_or_404(booking_id)
    
    if appointment.user_id != current_user.id:
        flash('Unauthorized.', 'error')
        return redirect(url_for('bookings'))
    
    try:
        appointment.status = status
        db.session.commit()
        flash(f'Appointment {status}!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    
    return redirect(url_for('bookings'))


# ==================== PUBLIC BOOKING ====================

@app.route('/salon/<slug>')
def business_landing(slug):
    salon = User.query.filter_by(slug=slug).first_or_404()
    services = Service.query.filter_by(user_id=salon.id).all()
    from datetime import date
    today = date.today().isoformat()  # Format: "2025-01-15"
    
    return render_template('business_landing.html',
                         salon=salon,
                         services=services)


@app.route('/salon/<slug>/book', methods=['POST'])
def book_appointment(slug):
    salon = User.query.filter_by(slug=slug).first_or_404()
    
    start_of_month = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0)
    bookings_this_month = Appointment.query.filter(
        Appointment.user_id == salon.id,
        Appointment.created_at >= start_of_month
    ).count()
    
    limits = get_plan_limits(salon.subscription_plan)
    
    if bookings_this_month >= limits['max_bookings_per_month']:
        return f"""
        <html>
        <head><title>Booking Unavailable</title></head>
        <body style="font-family: Arial; padding: 40px; text-align: center;">
            <h1>😔 Bookings Temporarily Unavailable</h1>
            <p>{salon.business_name} has reached their monthly booking limit.</p>
            <p>Please contact them directly or try again next month.</p>
        </body>
        </html>"""

    try:
        customer_name = request.form.get('customer_name')
        customer_phone = request.form.get('customer_phone')
        customer_email = request.form.get('customer_email', '')
        service_id = int(request.form.get('service_id'))
        appointment_date_str = request.form.get('appointment_date')
        appointment_time_str = request.form.get('appointment_time')
        notes = request.form.get('notes', '')
        
        service = Service.query.filter_by(id=service_id, user_id=salon.id).first_or_404()
        
        customer = Customer.query.filter_by(
            phone=customer_phone,
            user_id=salon.id
        ).first()
        
        if not customer:
            customer = Customer(
                user_id=salon.id,
                name=customer_name,
                phone=customer_phone,
                email=customer_email
            )
            db.session.add(customer)
            db.session.flush()
        
        appt_date = datetime.strptime(appointment_date_str, '%Y-%m-%d').date()
        appt_time = datetime.strptime(appointment_time_str, '%H:%M').time()
        
        appointment = Appointment(
            user_id=salon.id,
            customer_id=customer.id,
            service_id=service_id,
            appointment_date=appt_date,
            appointment_time=appt_time,
            notes=notes,
            status='pending'
        )
        
        db.session.add(appointment)
        db.session.commit()
        
        return render_template('booking_success.html',
                             salon=salon,
                             customer_name=customer_name,
                             service=service,
                             appointment_date=appt_date,
                             appointment_time=appt_time)
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ Booking error: {e}")
        flash(f'Booking error: {str(e)}', 'error')
        return redirect(url_for('business_landing', slug=slug))



# ==================== DELETE CUSTOMER ROUTE ====================

@app.route('/customers/delete/<int:customer_id>', methods=['POST'])
@login_required
def delete_customer(customer_id):
    """Delete customer and all their appointments (CASCADE)"""
    customer = Customer.query.get_or_404(customer_id)
    
    # Check ownership
    if customer.user_id != current_user.id:
        flash('Unauthorized.', 'error')
        return redirect(url_for('customers'))
    
    try:
        customer_name = customer.name
        
        # Delete all appointments for this customer first
        appointments_deleted = Appointment.query.filter_by(customer_id=customer_id).delete()
        
        # Delete customer
        db.session.delete(customer)
        db.session.delete(customer)
        db.session.commit()
        
        print(f"✅ Deleted customer: {customer_name} (and {appointments_deleted} appointments)")
        flash(f'Customer "{customer_name}" and {appointments_deleted} appointment(s) deleted successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error deleting customer: {e}")
        flash(f'Error deleting customer: {str(e)}', 'error')
    
    return redirect(url_for('customers'))

# ==================== SETTINGS ROUTE ====================

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    """Account settings"""
    if not current_user.is_subscription_active():
        return redirect(url_for('subscription_expired'))
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        # Update Business Profile
        if action == 'update_profile':
            try:
                current_user.business_name = request.form.get('business_name')
                current_user.phone = request.form.get('phone')
                current_user.email = request.form.get('email').lower()
                db.session.commit()
                flash('Profile updated successfully!', 'success')
            except Exception as e:
                db.session.rollback()
                flash(f'Error: {str(e)}', 'error')
        
        # Change Password
        elif action == 'change_password':
            current_password = request.form.get('current_password')
            new_password = request.form.get('new_password')
            confirm_password = request.form.get('confirm_password')
            
            if not current_user.check_password(current_password):
                flash('Current password is incorrect.', 'error')
            elif len(new_password) < 8:
                flash('Password must be at least 8 characters.', 'error')
            elif new_password != confirm_password:
                flash('Passwords do not match.', 'error')
            else:
                current_user.set_password(new_password)
                db.session.commit()
                flash('Password changed successfully!', 'success')
        
        return redirect(url_for('settings'))
    
    # Get plan info
    limits = get_plan_limits()
    
    return render_template('settings.html', limits=limits)


# ==================== PRICING ROUTE ====================

@app.route('/pricing')
def pricing():
    """Pricing page"""
    return render_template('pricing.html')


# ==================== UPGRADE ROUTE ====================

@app.route('/upgrade/<plan>/<duration>')
@login_required
def upgrade(plan, duration):
    """Initiate upgrade to paid plan"""
    if plan not in ['pro', 'business']:
        flash('Invalid plan selected.', 'error')
        return redirect(url_for('pricing'))
    
    if duration not in ['monthly', 'yearly']:
        flash('Invalid duration selected.', 'error')
        return redirect(url_for('pricing'))
    
    # Calculate amount
    prices = {
        'pro': {'monthly': 500000, 'yearly': 5000000},  # In kobo (₦5,000 / ₦50,000)
        'business': {'monthly': 1500000, 'yearly': 15000000}  # In kobo (₦15,000 / ₦150,000)
    }
    
    amount = prices[plan][duration]
    
    return render_template('payment.html',
                         plan=plan,
                         duration=duration,
                         amount=amount)


# ==================== PAYMENT VERIFICATION ====================

@app.route('/payment/verify/<reference>')
@login_required
def verify_payment(reference):
    """Verify Paystack payment and activate subscription"""
    import requests
    import os
    
    # Verify with Paystack
    PAYSTACK_SECRET = os.environ.get('PAYSTACK_SECRET_KEY') or 'sk_test_YOUR_KEY'
    
    headers = {
        'Authorization': f'Bearer {PAYSTACK_SECRET}'
    }
    
    response = requests.get(
        f'https://api.paystack.co/transaction/verify/{reference}',
        headers=headers
    )
    
    data = response.json()
    
    if data['status'] and data['data']['status'] == 'success':
        # Extract metadata
        metadata = data['data']['metadata']
        plan = metadata.get('plan')
        duration = metadata.get('duration')
        
        # Activate subscription
        current_user.subscription_plan = plan
        current_user.subscription_status = 'active'
        
        if duration == 'monthly':
            current_user.subscription_expires = datetime.now(timezone.utc) + timedelta(days=30)
        else:  # yearly
            current_user.subscription_expires = datetime.now(timezone.utc) + timedelta(days=365)
        
        db.session.commit()
        
        flash(f'🎉 Subscription activated! Welcome to {plan.upper()} plan!', 'success')
        return redirect(url_for('dashboard'))
    else:
        flash('Payment verification failed. Please try again.', 'error')
        return redirect(url_for('pricing'))




# ==================== STAFF ROUTES ====================

@app.route('/staff')
@login_required
def staff():
    """Manage staff"""
    if not current_user.is_subscription_active():
        return redirect(url_for('subscription_expired'))
    
    all_staff = Staff.query.filter_by(user_id=current_user.id).all()
    
    return render_template('staff.html', staff_members=all_staff)


@app.route('/staff/add', methods=['POST'])
@login_required
def add_staff():
    """Add new staff member"""
    if not current_user.is_subscription_active():
        return redirect(url_for('subscription_expired'))
    
    limit_reached, current_count, max_count = check_limit('staff')
    if limit_reached:
        flash(f'⚠️ Staff limit reached! You have {current_count}/{max_count} staff members. Upgrade to add more.', 'error')
        return redirect(url_for('pricing'))
    try:
        staff = Staff(
            user_id=current_user.id,
            name=request.form.get('name'),
            phone=request.form.get('phone'),
            email=request.form.get('email', ''),
            specialization=request.form.get('specialization', '')
        )
        
        db.session.add(staff)
        db.session.commit()
        
        flash(f'Staff member "{staff.name}" added!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    
    return redirect(url_for('staff'))


@app.route('/staff/delete/<int:staff_id>', methods=['POST'])
@login_required
def delete_staff(staff_id):
    """Delete staff member"""
    staff_member = Staff.query.get_or_404(staff_id)
    
    if staff_member.user_id != current_user.id:
        flash('Unauthorized.', 'error')
        return redirect(url_for('staff'))
    
    try:
        db.session.delete(staff_member)
        db.session.commit()
        flash('Staff member removed!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    
    return redirect(url_for('staff'))


# ==================== CUSTOMERS ROUTES ====================

@app.route('/customers')
@login_required
def customers():
    """View all customers"""
    if not current_user.is_subscription_active():
        return redirect(url_for('subscription_expired'))
    
    all_customers = Customer.query.filter_by(user_id=current_user.id).all()
    
    return render_template('customers.html', customers=all_customers)


@app.route('/customers/<int:customer_id>')
@login_required
def customer_detail(customer_id):
    """View customer details and history"""
    customer = Customer.query.get_or_404(customer_id)
    
    if customer.user_id != current_user.id:
        flash('Unauthorized.', 'error')
        return redirect(url_for('customers'))
    
    # Get customer's appointment history
    customer_appointments = Appointment.query.filter_by(
        customer_id=customer_id
    ).order_by(Appointment.appointment_date.desc()).all()
    
    # Calculate total spent
    total_spent = sum(apt.service.price for apt in customer_appointments if apt.service and apt.service.price)
    
    return render_template('customer_detail.html',
                        customer=customer,
                        appointments=customer_appointments,
                        total_spent=total_spent)



@app.route('/analytics')
@login_required
def analytics():
    """Analytics dashboard"""
    if not current_user.is_subscription_active():
        return redirect(url_for('subscription_expired'))
    
    # Basic stats (available to all)
    total_bookings = Appointment.query.filter_by(user_id=current_user.id).count()
    
    all_completed = Appointment.query.filter_by(
        user_id=current_user.id,
        status='completed'
    ).all()
    
    total_revenue = sum(apt.service.price for apt in all_completed if apt.service and apt.service.price)
    total_customers = Customer.query.filter_by(user_id=current_user.id).count()
    
    # This month bookings
    from datetime import datetime
    start_of_month = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0)
    bookings_this_month = Appointment.query.filter(
        Appointment.user_id == current_user.id,
        Appointment.created_at >= start_of_month
    ).count()
    
    # Advanced analytics (PRO/BUSINESS only)
    top_services = []
    staff_performance = []
    
    if check_feature_access('advanced_analytics'):
        # Calculate top services
        from sqlalchemy import func
        service_stats = db.session.query(
            Service.name,
            func.count(Appointment.id).label('booking_count'),
            func.sum(Service.price).label('total_revenue')
        ).join(Appointment).filter(
            Service.user_id == current_user.id,
            Appointment.status == 'completed'
        ).group_by(Service.id).order_by(func.sum(Service.price).desc()).limit(5).all()
        
        top_services = [{'name': s[0], 'booking_count': s[1], 'total_revenue': s[2] or 0} for s in service_stats]
    
    if check_feature_access('staff_performance'):
        # Staff performance (BUSINESS only)
        staff_stats = db.session.query(
            Staff.name,
            func.count(Appointment.id).label('bookings_count'),
            func.sum(Service.price).label('total_revenue')
        ).join(Appointment, Appointment.staff_id == Staff.id).join(Service).filter(
            Staff.user_id == current_user.id,
            Appointment.status == 'completed'
        ).group_by(Staff.id).order_by(func.sum(Service.price).desc()).all()
        
        staff_performance = [{'name': s[0], 'bookings_count': s[1], 'total_revenue': s[2] or 0} for s in staff_stats]
    
    return render_template('analytics.html',
                         total_bookings=total_bookings,
                         total_revenue=total_revenue,
                         total_customers=total_customers,
                         bookings_this_month=bookings_this_month,
                         top_services=top_services,
                      staff_performance=staff_performance)



@app.route('/register', methods=['GET', 'POST'])
def register():
    """Premium signup page"""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    form = RegisterForm()
    
    if form.validate_on_submit():
        try:
            # Check if email exists
            existing_user = User.query.filter_by(email=form.email.data.lower()).first()
            if existing_user:
                flash('Email already registered.', 'error')
                return render_template('register.html', form=form)
            
            # Generate slug FIRST
            business_name = form.salon_name.data.strip()
            slug = generate_slug(business_name)
            
            print("="*60)
            print(f"Creating user:")
            print(f"  Business: {business_name}")
            print(f"  Slug: {slug}")
            print(f"  Email: {form.email.data}")
            
            # Calculate trial end
            trial_end = datetime.now(timezone.utc) + timedelta(days=14)
            
            # Create user with ALL required fields
            user = User()
            user.username = form.username.data.strip()
            user.email = form.email.data.lower().strip()
            user.business_name = business_name
            user.phone = form.phone.data.strip()
            user.slug = slug
            user.subscription_plan = 'trial'  # ← ADD THIS!
            user.subscription_status = 'trial'
            user.trial_ends = trial_end
            user.set_password(form.password.data)
            
            # Verify slug is set
            if not user.slug:
                raise ValueError("Slug generation failed!")
            
            print(f"  User slug before save: {user.slug}")
            
            # Save to database
            db.session.add(user)
            db.session.commit()
            
            print(f"✅ User created successfully!")
            print(f"   ID: {user.id}")
            print(f"   Slug: {user.slug}")
            print(f"   Booking URL: /salon/{user.slug}")
            print("="*60)
            
            flash(f'Account created! Please login.', 'success')
            return redirect(url_for('login'))
            
        except Exception as e:
            db.session.rollback()
            print(f"❌ ERROR: {e}")
            import traceback
            traceback.print_exc()
            flash(f'Error creating account: {str(e)}', 'error')
    
    return render_template('register.html', form=form)


# ==================== RUN ====================

if __name__ == '__main__':
    app.run(debug=True, port=5000)