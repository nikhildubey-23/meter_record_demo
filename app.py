
import os
import io
import csv
from flask import Flask, render_template, request, redirect, url_for, flash, make_response
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

# App Initialization
app = Flask(__name__)
app.config['SECRET_KEY'] = 'a-very-secret-key-that-should-be-changed'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///meter_records.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'info'

# --- Database Models ---

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='worker')  # Roles: worker, manager, admin

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username} ({self.role})>'

class MeterBooking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    meter_number = db.Column(db.String(100), unique=True, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='booked') # Status: booked, approved
    
    # Relationships
    worker_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    worker = db.relationship('User', foreign_keys=[worker_id], backref='bookings')

    manager_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    manager = db.relationship('User', foreign_keys=[manager_id], backref='approved_bookings')

    booked_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    approved_at = db.Column(db.DateTime, nullable=True)

    def __repr__(self):
        return f'<MeterBooking {self.meter_number} - {self.status}>'

# --- Flask-Login Helper ---

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- Routes ---

@app.route('/')
def index():
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('admin_dashboard'))
        elif current_user.role == 'manager':
            return redirect(url_for('manager_dashboard'))
        else:
            return redirect(url_for('worker_dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user)
            flash('Logged in successfully.', 'success')
            return redirect(url_for('index'))
        else:
            flash('Invalid username or password.', 'danger')
            
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'success')
    return redirect(url_for('login'))

# --- Role-specific Dashboards (Placeholders) ---

@app.route('/dashboard/admin')
@login_required
def admin_dashboard():
    if current_user.role != 'admin':
        flash('You do not have access to this page.', 'danger')
        return redirect(url_for('index'))

    # Base query
    query = MeterBooking.query

    # Get filter parameters
    status = request.args.get('status')
    worker_id = request.args.get('worker_id')
    manager_id = request.args.get('manager_id')

    # Apply filters
    if status:
        query = query.filter(MeterBooking.status == status)
    if worker_id:
        query = query.filter(MeterBooking.worker_id == worker_id)
    if manager_id:
        query = query.filter(MeterBooking.manager_id == manager_id)
    
    bookings = query.order_by(MeterBooking.booked_at.desc()).all()

    # Get users for filter dropdowns
    workers = User.query.filter_by(role='worker').all()
    managers = User.query.filter_by(role='manager').all()
    
    return render_template('admin_dashboard.html', bookings=bookings, workers=workers, managers=managers)

@app.route('/download/csv')
@login_required
def download_csv():
    if current_user.role != 'admin':
        flash('You do not have permission to perform this action.', 'danger')
        return redirect(url_for('index'))

    # Base query
    query = MeterBooking.query

    # Get filter parameters
    status = request.args.get('status')
    worker_id = request.args.get('worker_id')
    manager_id = request.args.get('manager_id')

    # Apply filters
    if status:
        query = query.filter(MeterBooking.status == status)
    if worker_id:
        query = query.filter(MeterBooking.worker_id == worker_id)
    if manager_id:
        query = query.filter(MeterBooking.manager_id == manager_id)
    
    bookings = query.order_by(MeterBooking.booked_at.desc()).all()

    # CSV Generation
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header
    writer.writerow(['Meter Number', 'Status', 'Booked By (Worker)', 'Booked On', 'Approved By (Manager)', 'Approved On'])
    
    # Data rows
    for booking in bookings:
        writer.writerow([
            booking.meter_number,
            booking.status.capitalize(),
            booking.worker.username,
            booking.booked_at.strftime('%Y-%m-%d %H:%M:%S'),
            booking.manager.username if booking.manager else 'N/A',
            booking.approved_at.strftime('%Y-%m-%d %H:%M:%S') if booking.approved_at else 'N/A'
        ])
    
    output.seek(0)
    
    response = make_response(output.getvalue())
    response.headers["Content-Disposition"] = "attachment; filename=meter_records.csv"
    response.headers["Content-type"] = "text/csv"
    
    return response

@app.route('/dashboard/manager')
@login_required
def manager_dashboard():
    if current_user.role != 'manager':
        flash('You do not have access to this page.', 'danger')
        return redirect(url_for('index'))
    
    pending_bookings = MeterBooking.query.filter_by(status='booked').order_by(MeterBooking.booked_at.desc()).all()
    approved_bookings = MeterBooking.query.filter_by(manager_id=current_user.id).order_by(MeterBooking.approved_at.desc()).all()
    
    return render_template('manager_dashboard.html', pending_bookings=pending_bookings, approved_bookings=approved_bookings)

@app.route('/approve/<int:booking_id>', methods=['POST'])
@login_required
def approve_booking(booking_id):
    if current_user.role != 'manager':
        flash('You do not have permission to perform this action.', 'danger')
        return redirect(url_for('index'))
        
    booking = MeterBooking.query.get_or_404(booking_id)
    if booking.status == 'booked':
        booking.status = 'approved'
        booking.manager_id = current_user.id
        booking.approved_at = datetime.utcnow()
        db.session.commit()
        flash(f'Meter {booking.meter_number} has been approved.', 'success')
    else:
        flash(f'This booking is already {booking.status}.', 'warning')
        
    return redirect(url_for('manager_dashboard'))


@app.route('/dashboard/worker', methods=['GET', 'POST'])
@login_required
def worker_dashboard():
    if current_user.role != 'worker':
        flash('You do not have access to this page.', 'danger')
        return redirect(url_for('index'))

    if request.method == 'POST':
        meter_number = request.form.get('meter_number')
        if not meter_number:
            flash('Meter number cannot be empty.', 'danger')
            return redirect(url_for('worker_dashboard'))

        # Check if meter is already booked
        existing_booking = MeterBooking.query.filter_by(meter_number=meter_number).first()
        if existing_booking:
            flash(f'Meter {meter_number} is already booked by {existing_booking.worker.username}.', 'danger')
            return redirect(url_for('worker_dashboard'))

        # Create new booking
        new_booking = MeterBooking(meter_number=meter_number, worker_id=current_user.id)
        db.session.add(new_booking)
        db.session.commit()
        flash(f'Meter {meter_number} booked successfully.', 'success')
        return redirect(url_for('worker_dashboard'))

    # GET request: Display worker's bookings
    bookings = MeterBooking.query.filter_by(worker_id=current_user.id).order_by(MeterBooking.booked_at.desc()).all()
    return render_template('worker_dashboard.html', bookings=bookings)


if __name__ == '__main__':
    # This block will run only when the script is executed directly
    # It will create the database and some initial users if the DB doesn't exist.
    with app.app_context():
        if not os.path.exists('meter_records.db'):
            db.create_all()
            
            # Create Admin
            if not User.query.filter_by(username='admin').first():
                admin_user = User(username='admin', role='admin')
                admin_user.set_password('admin123')
                db.session.add(admin_user)

            # Create Manager
            if not User.query.filter_by(username='manager1').first():
                manager_user = User(username='manager1', role='manager')
                manager_user.set_password('manager123')
                db.session.add(manager_user)

            # Create Worker
            if not User.query.filter_by(username='worker1').first():
                worker_user = User(username='worker1', role='worker')
                worker_user.set_password('worker123')
                db.session.add(worker_user)

            db.session.commit()
            print("Database created and initial users added.")
            print("--- Sample Credentials ---")
            print("Admin:   username=admin, password=admin123")
            print("Manager: username=manager1, password=manager123")
            print("Worker:  username=worker1, password=worker123")
    
    app.run(debug=True)

