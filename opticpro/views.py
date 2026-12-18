from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.views.decorators.http import require_POST
from decimal import Decimal
from .models import SystemConfiguration, UserProfile, Branch, Patient

def custom_404(request, exception=None):
    config = SystemConfiguration.objects.first()
    return render(request, '404.html', {'config': config}, status=404)

@login_required
def dashboard(request):
    # Check if user has developer/admin/cashier role
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role == 'developer':
            return redirect('developer_dashboard')
        elif user_profile.role == 'admin':
            return redirect('admin_dashboard')
        elif user_profile.role in ['cashier', 'reception']:
            return redirect('reception_dashboard')
        elif user_profile.role == 'doctor':
            return redirect('doctor_dashboard')
        else:
            # Regular user dashboard
            config = SystemConfiguration.objects.first()
            context = {
                'user_role': user_profile.role,
                'brand_name': get_brand_name(),
                'config': config
            }
            return render(request, 'opticpro/dashboard.html', context)
    except UserProfile.DoesNotExist:
        # Create profile if doesn't exist
        UserProfile.objects.create(user=request.user, role='cashier')
        return redirect('reception_dashboard')

@login_required
def developer_dashboard(request):
    # Only accessible by developer role
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role != 'developer':
            messages.error(request, 'Access denied. Developer role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    config = SystemConfiguration.objects.first()
    total_users = UserProfile.objects.count()
    total_doctors = UserProfile.objects.filter(role='doctor').count()
    total_cashiers = UserProfile.objects.filter(role='cashier').count()
    total_technicians = UserProfile.objects.filter(role='technician').count()
    total_branches = Branch.objects.count()
    active_branches = Branch.objects.filter(is_active=True).count()
    
    context = {
        'config': config,
        'total_users': total_users,
        'total_doctors': total_doctors,
        'total_cashiers': total_cashiers,
        'total_technicians': total_technicians,
        'total_branches': total_branches,
        'active_branches': active_branches,
    }
    return render(request, 'opticpro/developer_dashboard.html', context)

@login_required
def admin_dashboard(request):
    # Accessible by admin (and developer)
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['admin', 'developer']:
            messages.error(request, 'Access denied. Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    from django.db.models import Sum, Count, Q
    from django.utils import timezone
    from datetime import date, timedelta
    from .models import OpticalReceipt, DailyExpense, Patient, Prescription

    config = SystemConfiguration.objects.first()
    today = timezone.now().date()

    # Always exclude developer accounts from total_users count for Admin
    total_users = UserProfile.objects.exclude(role='developer').count()
    total_doctors = UserProfile.objects.filter(role='doctor').count()
    total_cashiers = UserProfile.objects.filter(role='cashier', role__in=['cashier', 'reception']).count()
    total_technicians = UserProfile.objects.filter(role='technician').count()
    total_branches = Branch.objects.count()
    active_branches = Branch.objects.filter(is_active=True).count()
    branches = Branch.objects.select_related().prefetch_related('staff').all()

    # --- Financial Decision Making Key Metrics ---
    # 1. Total System Revenue Collected & Uncollected Balances
    receipt_stats = OpticalReceipt.objects.aggregate(
        total_collected=Sum('amount_paid'),
        total_expected=Sum('total_price'),
        total_unpaid=Sum('balance_due')
    )
    total_collected = receipt_stats['total_collected'] or Decimal('0.00')
    total_expected = receipt_stats['total_expected'] or Decimal('0.00')
    total_unpaid = receipt_stats['total_unpaid'] or Decimal('0.00')

    # 2. Total System Operating Expenses & Net Profit
    total_expenses = DailyExpense.objects.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    net_profit = total_collected - total_expenses
    collection_rate = round((total_collected / total_expected * 100), 1) if total_expected > 0 else Decimal('0.0')

    # 3. Monthly Financial Performance (Current Month)
    first_of_month = today.replace(day=1)
    monthly_receipts = OpticalReceipt.objects.filter(created_at__date__gte=first_of_month).aggregate(
        collected=Sum('amount_paid'),
        expected=Sum('total_price')
    )
    monthly_expenses = DailyExpense.objects.filter(date__gte=first_of_month).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    monthly_revenue = monthly_receipts['collected'] or Decimal('0.00')
    monthly_net_profit = monthly_revenue - monthly_expenses

    # 4. Branch Financial Breakdown for comparison
    branch_performance = []
    for b in branches:
        b_receipts = OpticalReceipt.objects.filter(patient__branch=b).aggregate(
            collected=Sum('amount_paid'),
            unpaid=Sum('balance_due')
        )
        b_expenses = DailyExpense.objects.filter(branch=b).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        b_rev = b_receipts['collected'] or Decimal('0.00')
        b_unpaid = b_receipts['unpaid'] or Decimal('0.00')
        b_profit = b_rev - b_expenses
        branch_performance.append({
            'branch': b,
            'revenue': b_rev,
            'expenses': b_expenses,
            'net_profit': b_profit,
            'unpaid_balance': b_unpaid,
            'patient_count': Patient.objects.filter(branch=b).count()
        })

    # Delete sample test patient if created previously
    Patient.objects.filter(fullname__icontains='1-Year Rx Test Patient').delete()

    one_year_ago = today - timedelta(days=365)

    # Filter patients whose date is >= 1 year ago and have actual eye test/prescription data:
    # 1) Patients with a Doctor Prescription
    # 2) Walk-in patients with an external Prescription slip (lenses made)
    rx_has_data_q = (
        ~Q(prescription__od_dv_sph='') | ~Q(prescription__os_dv_sph='') |
        ~Q(prescription__od_nv_sph='') | ~Q(prescription__os_nv_sph='') |
        ~Q(prescription__od_dv_cyl='') | ~Q(prescription__os_dv_cyl='') |
        ~Q(prescription__add_power='') | ~Q(prescription__ipd_distance='') |
        ~Q(prescription__clinical_notes='')
    )
    
    annual_reminder_patients = Patient.objects.filter(
        date__lte=one_year_ago,
        prescription__isnull=False
    ).filter(
        Q(is_walkin=False) | (Q(is_walkin=True) & rx_has_data_q)
    ).distinct().select_related('branch').order_by('-date')[:10]
    
    total_annual_reminders_count = Patient.objects.filter(
        date__lte=one_year_ago,
        prescription__isnull=False
    ).filter(
        Q(is_walkin=False) | (Q(is_walkin=True) & rx_has_data_q)
    ).distinct().count()

    # 6. Demographics Aggregations (Gender Comparison & Age Distribution)
    total_patients_count = Patient.objects.count()
    male_count = Patient.objects.filter(gender='male').count()
    female_count = Patient.objects.filter(gender='female').count()

    male_pct = round((male_count / total_patients_count * 100), 1) if total_patients_count > 0 else 0
    female_pct = round((female_count / total_patients_count * 100), 1) if total_patients_count > 0 else 0

    # Age Bracket Categorization
    children_count = Patient.objects.filter(age__lt=13).count()
    teen_count = Patient.objects.filter(age__gte=13, age__lte=19).count()
    adult_count = Patient.objects.filter(age__gte=20, age__lte=59).count()
    senior_count = Patient.objects.filter(age__gte=60).count()
    unknown_age_count = Patient.objects.filter(age__isnull=True).count()

    context = {
        'config': config,
        'branches': branches,
        'branch_performance': branch_performance,
        'total_users': total_users,
        'total_branches': total_branches,
        'active_branches': active_branches,
        'total_doctors': total_doctors,
        'total_cashiers': total_cashiers,
        'total_technicians': total_technicians,
        # Financial decision metrics
        'total_collected': total_collected,
        'total_expected': total_expected,
        'total_unpaid': total_unpaid,
        'total_expenses': total_expenses,
        'net_profit': net_profit,
        'collection_rate': collection_rate,
        'monthly_revenue': monthly_revenue,
        'monthly_expenses': monthly_expenses,
        'monthly_net_profit': monthly_net_profit,
        # Prescription Reminders
        'annual_reminder_patients': annual_reminder_patients,
        'total_annual_reminders_count': total_annual_reminders_count,
        # Demographic Analytics
        'total_patients_count': total_patients_count,
        'male_count': male_count,
        'female_count': female_count,
        'male_pct': male_pct,
        'female_pct': female_pct,
        'children_count': children_count,
        'teen_count': teen_count,
        'adult_count': adult_count,
        'senior_count': senior_count,
        'unknown_age_count': unknown_age_count,
    }
    return render(request, 'opticpro/admin_dashboard.html', context)

@login_required
def system_configuration(request):
    # Only accessible by developer role
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role != 'developer':
            messages.error(request, 'Access denied. Developer role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    config = SystemConfiguration.objects.first()
    if request.method == 'POST':
        if config:
            # Update existing configuration
            config.brand_name = request.POST.get('brand_name', 'Dr. Bile Optical')
            config.location = request.POST.get('location', '')
            config.address = request.POST.get('address', '')
            config.phone = request.POST.get('phone', '')
            config.email = request.POST.get('email', '')
            config.gmail_sender = request.POST.get('gmail_sender', '')
            config.gmail_app_password = request.POST.get('gmail_app_password', '')
            if 'brand_logo' in request.FILES:
                config.brand_logo = request.FILES['brand_logo']
            if 'notification_sound' in request.FILES:
                config.notification_sound = request.FILES['notification_sound']
            config.save()
        else:
            # Create new configuration
            config = SystemConfiguration.objects.create(
                brand_name=request.POST.get('brand_name', 'Dr. Bile Optical'),
                location=request.POST.get('location', ''),
                address=request.POST.get('address', ''),
                phone=request.POST.get('phone', ''),
                email=request.POST.get('email', ''),
                gmail_sender=request.POST.get('gmail_sender', ''),
                gmail_app_password=request.POST.get('gmail_app_password', ''),
                brand_logo=request.FILES.get('brand_logo'),
                notification_sound=request.FILES.get('notification_sound')
            )
        messages.success(request, 'System configuration updated successfully.')
        return redirect('developer_dashboard')
    
    context = {'config': config}
    return render(request, 'opticpro/system_configuration.html', context)

@login_required
def user_management(request):
    # Accessible by both developer and admin roles
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    # Exclude developer user for admin
    if user_profile.role == 'admin':
        users = UserProfile.objects.exclude(role='developer').select_related('user', 'branch').all()
    else:
        users = UserProfile.objects.select_related('user', 'branch').all()
        
    config = SystemConfiguration.objects.first()
    context = {'users': users, 'config': config}
    return render(request, 'opticpro/user_management.html', context)

@login_required
def create_user(request):
    # Accessible by both developer and admin roles
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        role = request.POST.get('role', 'cashier')
        branch_id = request.POST.get('branch')
        
        # Prevent admin from creating developer accounts
        if role == 'developer' and user_profile.role == 'admin':
            messages.error(request, 'Access denied. Admins cannot create developer accounts.')
            return redirect('user_management')
        
        # Admin and Developer operate system-wide across all branches (not tied to single branch)
        if role in ['admin', 'developer']:
            branch = None
            works_all_branches = True
        else:
            branch = Branch.objects.get(id=branch_id) if branch_id else None
            works_all_branches = request.POST.get('works_all_branches') == 'on'
        
        # Create user with required credentials
        user = User.objects.create_user(
            username=username,
            password=password
        )
        
        # Create user profile
        UserProfile.objects.create(
            user=user,
            role=role,
            branch=branch,
            works_all_branches=works_all_branches
        )
        
        messages.success(request, f'User {username} created successfully. They can fill their profile details later.')
        return redirect('user_management')
    
    branches = Branch.objects.filter(is_active=True)
    config = SystemConfiguration.objects.first()
    
    # Hide developer role choice if logged in user is Admin
    if user_profile.role == 'admin':
        roles = [r for r in UserProfile.ROLE_CHOICES if r[0] != 'developer']
    else:
        roles = UserProfile.ROLE_CHOICES

    context = {
        'roles': roles,
        'branches': branches,
        'config': config
    }
    return render(request, 'opticpro/create_user.html', context)

@login_required
def edit_user(request, user_id):
    try:
        current_profile = UserProfile.objects.get(user=request.user)
        if current_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
        
    target_profile = get_object_or_404(UserProfile, user_id=user_id)
    
    if current_profile.role == 'admin' and target_profile.role == 'developer':
        messages.error(request, 'Access denied. Admins cannot modify developer accounts.')
        return redirect('user_management')
        
    if request.method == 'POST':
        role = request.POST.get('role')
        branch_id = request.POST.get('branch')
        
        if role == 'developer' and current_profile.role == 'admin':
            messages.error(request, 'Access denied. Admins cannot assign developer role.')
            return redirect('user_management')
            
        if role in ['admin', 'developer']:
            target_profile.branch = None
            target_profile.works_all_branches = True
        else:
            target_profile.branch = Branch.objects.get(id=branch_id) if branch_id else None
            target_profile.works_all_branches = request.POST.get('works_all_branches') == 'on'
            
        target_profile.role = role
        target_profile.save()
        
        messages.success(request, f"User {target_profile.user.username}'s role and branch updated successfully.")
        return redirect('user_management')

    branches = Branch.objects.filter(is_active=True)
    config = SystemConfiguration.objects.first()
    
    if current_profile.role == 'admin':
        roles = [r for r in UserProfile.ROLE_CHOICES if r[0] != 'developer']
    else:
        roles = UserProfile.ROLE_CHOICES

    context = {
        'target_profile': target_profile,
        'roles': roles,
        'branches': branches,
        'config': config
    }
    return render(request, 'opticpro/edit_user.html', context)

@login_required
@require_POST
def toggle_user_active(request, user_id):
    try:
        current_profile = UserProfile.objects.get(user=request.user)
        if current_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
        
    target_profile = get_object_or_404(UserProfile, user_id=user_id)
    
    if current_profile.role == 'admin' and target_profile.role == 'developer':
        messages.error(request, 'Access denied. Admins cannot modify developer accounts.')
        return redirect('user_management')
        
    if target_profile.user == request.user:
        messages.error(request, 'You cannot deactivate your own account.')
        return redirect('user_management')
        
    new_active = not target_profile.is_active
    target_profile.is_active = new_active
    target_profile.user.is_active = new_active
    target_profile.user.save()
    target_profile.save()
    
    status_label = "activated" if new_active else "deactivated"
    messages.success(request, f"User {target_profile.user.username} has been {status_label} successfully.")
    return redirect('user_management')

@login_required
def export_customers_excel(request):
    # Accessible by developer and admin roles
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    from datetime import datetime
    import csv
    from django.http import HttpResponse
    
    # Get date range filters from request
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    patients = Patient.objects.all()
    
    # Apply date range filter if provided
    if start_date:
        try:
            filter_start = datetime.strptime(start_date, '%Y-%m-%d').date()
            patients = patients.filter(date__gte=filter_start)
        except ValueError:
            pass  # Invalid date, ignore filter
    
    if end_date:
        try:
            filter_end = datetime.strptime(end_date, '%Y-%m-%d').date()
            patients = patients.filter(date__lte=filter_end)
        except ValueError:
            pass  # Invalid date, ignore filter
    
    # Group by phone number - get the most recent record for each phone
    grouped_patients = {}
    for patient in patients:
        phone = patient.phone or ''
        if phone not in grouped_patients:
            grouped_patients[phone] = patient
        else:
            # Keep the most recent one based on date
            if patient.date > grouped_patients[phone].date:
                grouped_patients[phone] = patient
    
    # Convert back to list and sort by date
    patients_list = list(grouped_patients.values())
    patients_list.sort(key=lambda x: x.date, reverse=True)
    
    # Create CSV response
    filename = f"customers_export_{start_date or 'all'}_to_{end_date or 'all'}.csv"
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    writer = csv.writer(response)
    writer.writerow(['Full Name', 'Phone Number', 'Gender', 'Registration Date'])
    
    for patient in patients_list:
        writer.writerow([
            patient.fullname,
            patient.phone or '',
            patient.get_gender_display(),
            patient.date.strftime('%Y-%m-%d')
        ])
    
    return response

@login_required
def send_sms_to_customers(request):
    # Accessible by developer and admin roles
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    from datetime import datetime
    import requests
    
    if request.method != 'POST':
        messages.error(request, 'Invalid request method.')
        return redirect('customer_directory')
    
    message = request.POST.get('message', '').strip()
    start_date = request.POST.get('start_date', '')
    end_date = request.POST.get('end_date', '')
    
    if not message:
        messages.error(request, 'Please enter a message to send.')
        return redirect('customer_directory')
    
    # Get filtered patients
    patients = Patient.objects.all()
    
    if start_date:
        try:
            filter_start = datetime.strptime(start_date, '%Y-%m-%d').date()
            patients = patients.filter(date__gte=filter_start)
        except ValueError:
            pass
    
    if end_date:
        try:
            filter_end = datetime.strptime(end_date, '%Y-%m-%d').date()
            patients = patients.filter(date__lte=filter_end)
        except ValueError:
            pass
    
    # Group by phone number
    grouped_patients = {}
    for patient in patients:
        phone = patient.phone or ''
        if phone not in grouped_patients:
            grouped_patients[phone] = patient
        else:
            if patient.date > grouped_patients[phone].date:
                grouped_patients[phone] = patient
    
    patients_list = list(grouped_patients.values())
    
    # SMS API Configuration
    api_key = "esms_test_4b62c05988d6796d9291298d32e49706"
    
    # Send SMS to each customer with a phone number
    success_count = 0
    failure_count = 0
    error_details = []
    
    for patient in patients_list:
        if patient.phone:
            try:
                # Telnyx API format
                url = "https://api.telnyx.com/v2/messages"
                headers = {
                    'Authorization': f'Bearer {api_key}',
                    'Content-Type': 'application/json',
                    'Accept': 'application/json'
                }
                data = {
                    'from': '+15551234567',  # Your Telnyx phone number
                    'to': patient.phone,
                    'text': message
                }
                
                # Try sending SMS
                response = requests.post(url, json=data, headers=headers, timeout=10)
                if response.status_code in [200, 201, 202]:
                    success_count += 1
                    print(f"SMS sent successfully to {patient.phone}")
                else:
                    failure_count += 1
                    error_msg = f"Failed to send SMS to {patient.phone}. Status: {response.status_code}, Response: {response.text}"
                    print(error_msg)
                    error_details.append(error_msg)
            except Exception as e:
                failure_count += 1
                error_msg = f"Failed to send SMS to {patient.phone}: {str(e)}"
                print(error_msg)
                error_details.append(error_msg)
    
    if error_details:
        messages.error(request, f'SMS sent to {success_count} customers. Failed: {failure_count}. Errors: {"; ".join(error_details[:3])}')
    else:
        messages.success(request, f'SMS sent to {success_count} customers. Failed: {failure_count}.')
    return redirect('customer_directory')

@login_required
def customer_directory(request):
    # Accessible by developer and admin roles
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    from datetime import datetime
    
    # Get date range filters from request
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    patients = Patient.objects.all()
    
    # Apply date range filter if provided
    if start_date:
        try:
            filter_start = datetime.strptime(start_date, '%Y-%m-%d').date()
            patients = patients.filter(date__gte=filter_start)
        except ValueError:
            pass  # Invalid date, ignore filter
    
    if end_date:
        try:
            filter_end = datetime.strptime(end_date, '%Y-%m-%d').date()
            patients = patients.filter(date__lte=filter_end)
        except ValueError:
            pass  # Invalid date, ignore filter
    
    # Group by phone number - get the most recent record for each phone
    # First get all patients, then group by phone in Python to handle the display
    grouped_patients = {}
    for patient in patients:
        phone = patient.phone or ''
        if phone not in grouped_patients:
            grouped_patients[phone] = patient
        else:
            # Keep the most recent one based on date
            if patient.date > grouped_patients[phone].date:
                grouped_patients[phone] = patient
    
    # Convert back to list and sort by date
    patients_list = list(grouped_patients.values())
    patients_list.sort(key=lambda x: x.date, reverse=True)
    
    config = SystemConfiguration.objects.first()
    context = {
        'patients': patients_list,
        'start_date': start_date,
        'end_date': end_date,
        'config': config
    }
    return render(request, 'opticpro/customer_directory.html', context)

@login_required
def user_directory(request):
    # Accessible by developer and admin roles
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    from datetime import datetime
    
    # Get date filter from request
    date_filter = request.GET.get('date', '')
    users = UserProfile.objects.select_related('user').all()
    
    # Apply date filter if provided
    if date_filter:
        try:
            filter_date = datetime.strptime(date_filter, '%Y-%m-%d').date()
            users = users.filter(created_at__date=filter_date)
        except ValueError:
            pass  # Invalid date, ignore filter
    
    # Exclude developer users for admin
    if user_profile.role == 'admin':
        users = users.exclude(role='developer')
    
    config = SystemConfiguration.objects.first()
    context = {
        'users': users,
        'date_filter': date_filter,
        'config': config
    }
    return render(request, 'opticpro/user_directory.html', context)

@login_required
def delete_user(request, user_id):
    # Accessible by developer, admin, and staff roles (doctor, cashier, receptionist, technician)
    try:
        current_profile = UserProfile.objects.get(user=request.user)
        if current_profile.role not in ['developer', 'admin', 'doctor', 'cashier', 'receptionist', 'technician']:
            messages.error(request, 'Access denied. You do not have permission to delete users.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    target_profile = get_object_or_404(UserProfile, user_id=user_id)
    
    # Only developer can delete developer accounts
    if current_profile.role == 'admin' and target_profile.role == 'developer':
        messages.error(request, 'Access denied. Admins cannot delete developer accounts.')
        return redirect('user_management')
    
    # Staff cannot delete developer or admin accounts
    if current_profile.role in ['doctor', 'cashier', 'receptionist', 'technician'] and target_profile.role in ['developer', 'admin']:
        messages.error(request, 'Access denied. Staff cannot delete developer or admin accounts.')
        return redirect('user_management')

    if target_profile.user == request.user:
        messages.error(request, 'You cannot delete your own account.')
        return redirect('user_management')
    
    target_profile.user.delete()
    messages.success(request, 'User deleted successfully.')
    return redirect('user_management')

def public_prescription_lookup(request):
    import random
    from datetime import timedelta
    from django.core.mail import send_mail
    from django.utils import timezone
    from .utils import patient_search_q, send_app_email

    phone_query = request.GET.get('phone', '').strip() or request.POST.get('phone', '').strip()
    config = SystemConfiguration.objects.first()

    patients = []
    requires_otp = False
    otp_sent = False
    otp_error = None
    target_email = None

    if request.method == 'POST' and 'verify_otp' in request.POST:
        input_code = request.POST.get('otp_code', '').strip()
        phone_query = request.POST.get('phone', '').strip()

        matching_patients = Patient.objects.filter(
            patient_search_q(phone_query),
            prescription__isnull=False,
            email__isnull=False
        ).exclude(email='')

        valid_patient = None
        for p in matching_patients:
            if p.otp_code and p.otp_code == input_code and p.otp_expires and p.otp_expires > timezone.now():
                valid_patient = p
                break

        if valid_patient:
            # Clear OTP after successful verification (single-use)
            valid_patient.otp_code = None
            valid_patient.otp_expires = None
            valid_patient.save(update_fields=['otp_code', 'otp_expires'])
            # Set session verification with expiration time (5 minutes from now)
            request.session[f'verified_rx_{phone_query}'] = (timezone.now() + timedelta(minutes=5)).isoformat()
        else:
            otp_error = "Invalid or expired 6-digit verification code. Please check your email."
            requires_otp = True
            otp_sent = True
            if matching_patients.exists():
                target_email = matching_patients.first().email

    if phone_query:
        patient_qs = Patient.objects.filter(
            patient_search_q(phone_query),
            prescription__isnull=False
        ).select_related('branch', 'prescription', 'prescription__doctor').order_by('-date', '-created_at')

        patients = list(patient_qs)

        # Check if any matching patient has a registered email for privacy protection
        protected_patients = [p for p in patients if p.email and p.email.strip()]

        if protected_patients:
            target_email = protected_patients[0].email

            # Mask email for display: mo***@gmail.com
            def mask_email(email):
                parts = email.split('@')
                local = parts[0]
                domain = parts[1] if len(parts) > 1 else ''
                visible = local[:2] if len(local) >= 2 else local
                return f"{visible}***@{domain}"

            masked_email = mask_email(target_email)

            # Check if already verified in session (with 5-minute expiration)
            verified_expiration = request.session.get(f'verified_rx_{phone_query}')
            if not verified_expiration:
                requires_otp = True
            else:
                # Check if verification expired
                from django.utils.dateparse import parse_datetime
                expiration_time = parse_datetime(verified_expiration)
                if expiration_time and timezone.now() > expiration_time:
                    # Session expired, clear it and require OTP again
                    del request.session[f'verified_rx_{phone_query}']
                    requires_otp = True

            if requires_otp:
                # Auto-send OTP whenever patient is found and not yet verified
                # Only send if no OTP already active (avoid spam on page refresh)
                first_patient = protected_patients[0]
                already_has_active_otp = (
                    first_patient.otp_code and
                    first_patient.otp_expires and
                    first_patient.otp_expires > timezone.now()
                )

                if not already_has_active_otp or (request.method == 'POST' and 'resend_otp' in request.POST):
                    code = str(random.randint(100000, 999999))
                    expires = timezone.now() + timedelta(minutes=5)

                    for p in protected_patients:
                        p.otp_code = code
                        p.otp_expires = expires
                        p.save(update_fields=['otp_code', 'otp_expires'])

                    brand = config.brand_name if config else "Dr. Bile Optical"
                    subject = f"Your Prescription Verification Code — {brand}"
                    body = (
                        f"Hi {protected_patients[0].fullname},\n\n"
                        f"Your 6-digit verification code to access your optical prescriptions is:\n\n"
                        f"   {code}\n\n"
                        f"This code will expire in 5 minutes. Do not share it with anyone.\n\n"
                        f"Thank you,\n{brand}"
                    )
                    print(f"Attempting to send email to {target_email} with code {code}")
                    sent = send_app_email(target_email, subject, body)
                    print(f"Email send result: {sent}")
                    if sent:
                        otp_sent = True
                    else:
                        otp_error = "Failed to send email. Please check the clinic email configuration in System Settings."
                else:
                    # OTP still active — just show the input form
                    otp_sent = True

        if not requires_otp:
            lens_fields = [
                ('lens_distance', 'Distance'),
                ('lens_near', 'Near'),
                ('lens_single', 'Single Vision'),
                ('lens_progressive', 'Progressive'),
                ('lens_half_eye', 'Half Eye'),
                ('lens_bifocal', 'Bi-Focal'),
                ('lens_anti_reflection', 'Anti-Reflection'),
                ('lens_white', 'White Lens'),
                ('lens_high_index', 'High Index'),
                ('lens_photochromic', 'Photochromic'),
                ('lens_contact_lenses', 'Contact Lenses'),
                ('lens_blue_cut', 'Blue Cut'),
            ]

            for patient in patients:
                rx = patient.prescription
                active_lenses = []
                for field, label in lens_fields:
                    if getattr(rx, field, False):
                        active_lenses.append(label)
                rx.active_lenses = active_lenses

    context = {
        'phone_query': phone_query,
        'patients': patients,
        'requires_otp': requires_otp,
        'otp_sent': otp_sent,
        'otp_error': otp_error,
        'target_email': target_email,
        'masked_email': masked_email if 'masked_email' in dir() else '',
        'config': config
    }
    return render(request, 'opticpro/public_prescription_lookup.html', context)

@login_required
def branch_management(request):
    # Accessible by developer and admin roles
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    branches = Branch.objects.prefetch_related('staff').all()
    config = SystemConfiguration.objects.first()
    context = {'branches': branches, 'config': config}
    return render(request, 'opticpro/branch_management.html', context)

@login_required
def create_branch(request):
    # Accessible by developer and admin roles
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    if request.method == 'POST':
        name = request.POST.get('name')
        location = request.POST.get('location')
        address = request.POST.get('address')
        phone = request.POST.get('phone', '')
        email = request.POST.get('email', '')
        
        Branch.objects.create(
            name=name,
            location=location,
            address=address,
            phone=phone,
            email=email
        )
        
        messages.success(request, f'Branch {name} created successfully.')
        return redirect('branch_management')
    
    config = SystemConfiguration.objects.first()
    context = {'config': config}
    return render(request, 'opticpro/create_branch.html', context)

@login_required
def delete_branch(request, branch_id):
    # Accessible by developer and admin roles
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')
    
    branch = get_object_or_404(Branch, id=branch_id)
    
    # Check if branch has staff assigned
    if branch.staff.exists():
        messages.error(request, 'Cannot delete branch with assigned staff. Please reassign staff first.')
        return redirect('branch_management')
    
    branch.delete()
    messages.success(request, 'Branch deleted successfully.')
    return redirect('branch_management')

@login_required
def edit_branch(request, branch_id):
    try:
        user_profile = UserProfile.objects.get(user=request.user)
        if user_profile.role not in ['developer', 'admin']:
            messages.error(request, 'Access denied. Developer or Admin role required.')
            return redirect('dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'Profile not found.')
        return redirect('dashboard')

    branch = get_object_or_404(Branch, id=branch_id)

    if request.method == 'POST':
        branch.name = request.POST.get('name', branch.name).strip()
        branch.location = request.POST.get('location', branch.location).strip()
        branch.phone = request.POST.get('phone', branch.phone).strip()
        branch.is_active = request.POST.get('is_active') == 'on'
        branch.save()
        messages.success(request, f'Branch "{branch.name}" updated successfully.')
        return redirect('branch_management')

    config = SystemConfiguration.objects.first()
    context = {'branch': branch, 'config': config}
    return render(request, 'opticpro/edit_branch.html', context)

def get_brand_name():
    config = SystemConfiguration.objects.first()
    return config.brand_name if config else "Dr. Bile Optical"

import random
from datetime import timedelta
from django.utils import timezone

def send_app_email(recipient_email, subject, body):
    """Send email via Gmail SMTP (canonical implementation lives in opticpro.utils)."""
    from .utils import send_app_email as _send_app_email
    return _send_app_email(recipient_email, subject, body)

def send_verification_email(recipient_email, code):
    subject = "Dr. Bile ClinicOS — Email Verification Code"
    body = (
        f"Hello,\n\nYour 6-digit email verification code is: {code}\n\n"
        f"Please enter this code on the verification page to confirm your email address.\n\n"
        f"Thank you,\nDr. Bile ClinicOS Team"
    )
    return send_app_email(recipient_email, subject, body)

def send_password_reset_email(recipient_email, code):
    subject = "Dr. Bile ClinicOS — Password Reset Code"
    body = (
        f"Hello,\n\nYour 6-digit password reset code is: {code}\n\n"
        f"This code expires in 15 minutes. If you did not request a password reset, "
        f"please ignore this email.\n\n"
        f"Thank you,\nDr. Bile ClinicOS Team"
    )
    return send_app_email(recipient_email, subject, body)

def _generate_reset_code():
    return str(random.randint(100000, 999999))

def _get_verified_user_by_email(email):
    email = email.strip().lower()
    if not email:
        return None

    # 1. Prefer user with a verified profile matching this email
    verified_user = User.objects.filter(
        email__iexact=email,
        user_profile__is_email_verified=True
    ).first()

    if verified_user:
        return verified_user

    # 2. Fall back to any user record matching this email address
    matched_user = User.objects.filter(email__iexact=email).first()
    if matched_user:
        return matched_user

    return None

def forgot_password(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        user = _get_verified_user_by_email(email)

        if user:
            profile, created = UserProfile.objects.get_or_create(user=user)
            code = _generate_reset_code()
            profile.password_reset_code = code
            profile.password_reset_expires = timezone.now() + timedelta(minutes=15)
            profile.save()

            target_email = user.email if user.email else email
            email_sent = send_password_reset_email(target_email, code)
            request.session['password_reset_user_id'] = user.id
            request.session['password_reset_email'] = target_email

            if email_sent:
                messages.success(
                    request,
                    f"A 6-digit reset code has been sent to {target_email}. Check your inbox."
                )
            else:
                from .utils import LAST_EMAIL_ERROR
                messages.warning(
                    request,
                    f"Email was not delivered to {target_email}. Your reset code is: {code}. "
                    f"Reason: {LAST_EMAIL_ERROR or 'SMTP failed on this server (often blocked outbound Gmail ports).'}"
                )
            return redirect('forgot_password_verify')
        else:
            messages.error(
                request,
                "No account found matching that email address. "
                "Please check the spelling or contact your administrator."
            )

    return render(request, 'opticpro/forgot_password.html')

def forgot_password_verify(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    user_id = request.session.get('password_reset_user_id')
    if not user_id:
        messages.info(request, "Please enter your email to request a password reset code.")
        return redirect('forgot_password')

    user = get_object_or_404(User, id=user_id)
    profile = getattr(user, 'user_profile', None)
    reset_email = request.session.get('password_reset_email', user.email)

    if request.method == 'POST':
        submitted_code = request.POST.get('code', '').strip()
        if (
            profile
            and profile.password_reset_code
            and submitted_code == profile.password_reset_code
            and profile.password_reset_expires
            and timezone.now() <= profile.password_reset_expires
        ):
            request.session['password_reset_verified'] = True
            messages.success(request, "Code verified. Please set your new password.")
            return redirect('reset_password')
        else:
            messages.error(request, "Invalid or expired code. Please try again or request a new code.")

    context = {'reset_email': reset_email}
    return render(request, 'opticpro/forgot_password_verify.html', context)

def forgot_password_resend(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    user_id = request.session.get('password_reset_user_id')
    if not user_id:
        return redirect('forgot_password')

    user = get_object_or_404(User, id=user_id)
    profile = getattr(user, 'user_profile', None)
    if profile and user.email:
        code = _generate_reset_code()
        profile.password_reset_code = code
        profile.password_reset_expires = timezone.now() + timedelta(minutes=15)
        profile.save()

        email_sent = send_password_reset_email(user.email, code)
        if email_sent:
            messages.success(request, f"A new 6-digit code has been sent to {user.email}.")
        else:
            messages.info(request, f"New reset code: {code}.")

    return redirect('forgot_password_verify')

def reset_password(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    user_id = request.session.get('password_reset_user_id')
    verified = request.session.get('password_reset_verified')
    if not user_id or not verified:
        messages.info(request, "Please verify your reset code first.")
        return redirect('forgot_password')

    user = get_object_or_404(User, id=user_id)
    profile = getattr(user, 'user_profile', None)

    if request.method == 'POST':
        new_password = request.POST.get('new_password', '')
        confirm_password = request.POST.get('confirm_password', '')

        if len(new_password) < 6:
            messages.error(request, "Password must be at least 6 characters.")
        elif new_password != confirm_password:
            messages.error(request, "Passwords do not match.")
        else:
            user.set_password(new_password)
            user.save()

            if profile:
                profile.password_reset_code = None
                profile.password_reset_expires = None
                profile.save()

            for key in ('password_reset_user_id', 'password_reset_email', 'password_reset_verified'):
                request.session.pop(key, None)

            messages.success(request, "Your password has been reset successfully. You can now sign in.")
            return redirect('login')

    return render(request, 'opticpro/reset_password.html')

@login_required
def profile_edit(request):
    profile = getattr(request.user, 'user_profile', None)
    if not profile:
        profile = UserProfile.objects.create(user=request.user, role='cashier')
        
    if request.method == 'POST':
        first_name = request.POST.get('first_name', '')
        last_name = request.POST.get('last_name', '')
        email = request.POST.get('email', '').strip().lower()
        phone = request.POST.get('phone', '')
        address = request.POST.get('address', '')
        
        request.user.first_name = first_name
        request.user.last_name = last_name
        request.user.save()
        
        profile.phone = phone
        profile.address = address
        
        if 'avatar' in request.FILES:
            profile.avatar = request.FILES['avatar']
            
        profile.save()
        
        # Check if email is being updated or newly set
        if email and email != request.user.email:
            code = str(random.randint(100000, 999999))
            profile.pending_email = email
            profile.email_verification_code = code
            profile.is_email_verified = False
            profile.save()
            
            email_sent = send_verification_email(email, code)
            if email_sent:
                messages.warning(request, f"A 6-digit verification code has been sent to {email}. Please verify to complete email registration.")
            else:
                from .utils import LAST_EMAIL_ERROR
                messages.info(
                    request,
                    f"Verification code generated: {code}. Email was not delivered. "
                    f"Reason: {LAST_EMAIL_ERROR or 'SMTP failed on this server (often blocked outbound Gmail ports).'}"
                )
            return redirect('verify_email')
            
        messages.success(request, 'Profile updated successfully.')
        return redirect('profile_edit')
        
    config = SystemConfiguration.objects.first()
    context = {
        'profile': profile,
        'config': config
    }
    return render(request, 'opticpro/profile_edit.html', context)

@login_required
def verify_email(request):
    profile = getattr(request.user, 'user_profile', None)
    if not profile or not profile.pending_email:
        messages.info(request, "No pending email verification requested.")
        return redirect('profile_edit')
        
    if request.method == 'POST':
        submitted_code = request.POST.get('code', '').strip()
        if submitted_code and submitted_code == profile.email_verification_code:
            request.user.email = profile.pending_email
            request.user.save()
            
            profile.is_email_verified = True
            profile.pending_email = None
            profile.email_verification_code = None
            profile.save()
            
            messages.success(request, f"Email address {request.user.email} verified and saved successfully!")
            return redirect('profile_edit')
        else:
            messages.error(request, "Invalid verification code. Please check your email and try again.")
            
    config = SystemConfiguration.objects.first()
    context = {
        'profile': profile,
        'pending_email': profile.pending_email,
        'config': config
    }
    return render(request, 'opticpro/verify_email.html', context)

@login_required
def resend_verification_code(request):
    profile = getattr(request.user, 'user_profile', None)
    if profile and profile.pending_email:
        code = str(random.randint(100000, 999999))
        profile.email_verification_code = code
        profile.save()
        
        email_sent = send_verification_email(profile.pending_email, code)
        if email_sent:
            messages.success(request, f"A new 6-digit verification code sent to {profile.pending_email}.")
        else:
            messages.info(request, f"New verification code generated: {code}.")
    return redirect('verify_email')

