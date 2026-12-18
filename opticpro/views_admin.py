from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User
from django.utils import timezone
from django.db.models import Q, Sum
from datetime import datetime, timedelta
from django.contrib import messages
from django.http import HttpResponse
from django.core.serializers.json import DjangoJSONEncoder
import random
import zipfile
import json
import csv
import io
import os
from .models import Patient, UserProfile, Branch, SystemConfiguration, Prescription, OpticalReceipt, ReceiptItem, DailyExpense
from .utils import patient_search_q, phone_q
from opticpro.views import send_app_email

def is_admin_or_developer(user):
    if not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    profile = UserProfile.objects.filter(user=user).first()
    if not profile:
        return False
    return profile.role in ['admin', 'developer']

def get_user_profile(user):
    profile = UserProfile.objects.filter(user=user).first()
    if not profile:
        role = 'developer' if user.is_superuser else 'admin'
        profile = UserProfile.objects.create(
            user=user, 
            role=role,
            works_all_branches=True
        )
    return profile

@login_required
@user_passes_test(is_admin_or_developer)
def admin_patient_list(request):
    """Admin view of all patients across all branches"""
    user_profile = get_user_profile(request.user)
    config = SystemConfiguration.objects.first()
    today = timezone.now().date()
    
    # 1. Date Filter (defaults to today)
    selected_date_str = request.GET.get('date', '')
    selected_date = today
    if selected_date_str:
        try:
            selected_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date()
        except ValueError:
            selected_date = today

    # 2. Base Queryset filtered by selected date (exclude walk-in patients from queue)
    patient_qs = Patient.objects.filter(date=selected_date, is_walkin=False)

    # 3. Branch Filter (Admin can filter by specific branch or see all)
    selected_branch_id = request.GET.get('branch_id', '')
    if selected_branch_id:
        patient_qs = patient_qs.filter(branch_id=selected_branch_id)

    # 4. Search Filter (fullname or phone — last-7-digit suffix matching for phone)
    query = request.GET.get('q', '').strip()
    if query:
        patient_qs = patient_qs.filter(patient_search_q(query))

    # 5. Payment Status Filter
    paid_status = request.GET.get('paid_status', '')
    if paid_status in ['paid', 'not_paid']:
        patient_qs = patient_qs.filter(paid_status=paid_status)

    # 6. Calculate Summary Metrics for the filtered query/date
    total_patients_count = patient_qs.count()
    waiting_patients_count = patient_qs.filter(entered_status='waiting').count()
    entered_patients_count = patient_qs.filter(entered_status='entered').count()

    # 7. Split into Waiting and Entered queues (FIFO order by created_at)
    waiting_patients = list(patient_qs.filter(entered_status='waiting').select_related('branch').order_by('created_at'))
    entered_patients = list(patient_qs.filter(entered_status='entered').select_related('branch').order_by('created_at'))

    # 8. Assign dynamic in-memory seq_number for current display order
    for idx, patient in enumerate(waiting_patients, 1):
        patient.seq_number = idx

    for idx, patient in enumerate(entered_patients, 1):
        patient.seq_number = idx

    branches = Branch.objects.filter(is_active=True)
    config = SystemConfiguration.objects.first()

    context = {
        'waiting_patients': waiting_patients,
        'entered_patients': entered_patients,
        'total_patients_count': total_patients_count,
        'waiting_patients_count': waiting_patients_count,
        'entered_patients_count': entered_patients_count,
        'branches': branches,
        'user_profile': user_profile,
        'config': config,
        'selected_date': selected_date.strftime('%Y-%m-%d'),
        'selected_branch_id': selected_branch_id,
        'query': query,
        'paid_status': paid_status,
        'is_today': (selected_date == today),
        'form_action': '/branch-admin/patients/',
    }
    return render(request, 'opticpro/admin_patient_list.html', context)

@login_required
@user_passes_test(is_admin_or_developer)
def admin_prescriptions(request):
    """Admin view of all prescriptions across all branches"""
    user_profile = get_user_profile(request.user)
    config = SystemConfiguration.objects.first()
    today = timezone.now().date()
    
    # 1. Date Filter (defaults to today)
    selected_date_str = request.GET.get('date', '')
    selected_date = today
    if selected_date_str:
        try:
            selected_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date()
        except ValueError:
            selected_date = today

    # 2. Base Queryset for Prescriptions (include walk-ins if they have prescriptions)
    prescription_qs = Prescription.objects.select_related('patient', 'patient__branch', 'doctor').filter(
        patient__date=selected_date
    )

    # 3. Branch Filter (Admin can filter by specific branch or see all)
    selected_branch_id = request.GET.get('branch_id', '')
    if selected_branch_id:
        prescription_qs = prescription_qs.filter(patient__branch_id=selected_branch_id)

    # 4. Search Filter (fullname or phone — last-7-digit suffix matching for phone)
    query = request.GET.get('q', '').strip()
    if query:
        prescription_qs = prescription_qs.filter(
            patient_search_q(query, name_field='patient__fullname', phone_field='patient__phone')
        )

    # 5. Payment Status Filter
    paid_status = request.GET.get('paid_status', '')
    if paid_status in ['paid', 'not_paid']:
        prescription_qs = prescription_qs.filter(patient__paid_status=paid_status)

    prescriptions = list(prescription_qs.order_by('-updated_at'))
    
    # Map active lenses for clean template rendering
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

    for item in prescriptions:
        active_lenses = []
        for field, label in lens_fields:
            if getattr(item, field, False):
                active_lenses.append(label)
        item.active_lenses = active_lenses

    branches = Branch.objects.filter(is_active=True)
    config = SystemConfiguration.objects.first()

    context = {
        'prescriptions': prescriptions,
        'total_count': len(prescriptions),
        'branches': branches,
        'user_profile': user_profile,
        'config': config,
        'selected_date': selected_date.strftime('%Y-%m-%d'),
        'selected_branch_id': selected_branch_id,
        'query': query,
        'paid_status': paid_status,
        'is_today': (selected_date == today),
        'form_action': '/branch-admin/prescriptions/',
    }
    return render(request, 'opticpro/admin_prescriptions.html', context)

@login_required
@user_passes_test(is_admin_or_developer)
def admin_optical_receipts(request):
    """Admin view of all optical receipts across all branches"""
    config = SystemConfiguration.objects.first()
    query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', 'all').strip()
    date_preset = request.GET.get('date_preset', '').strip()
    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()
    selected_branch_id = request.GET.get('branch_id', '')
    
    receipts = OpticalReceipt.objects.select_related('patient', 'patient__branch').order_by('-created_at')
    
    # Branch filter (Admin can filter by specific branch or see all)
    if selected_branch_id:
        receipts = receipts.filter(patient__branch_id=selected_branch_id)
        
    # 1. Search Query Filter (phone uses last-7-digit suffix matching)
    if query:
        receipts = receipts.filter(
            Q(receipt_number__icontains=query) |
            patient_search_q(query, name_field='patient__fullname', phone_field='patient__phone') |
            Q(customer_number__icontains=query) |
            Q(salesperson_name__icontains=query)
        )
        
    # 2. Date Filtering Logic (Presets & Custom Date Range)
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    if date_preset == 'today':
        receipts = receipts.filter(created_at__gte=today_start)
    elif date_preset == 'yesterday':
        yesterday_start = today_start - timedelta(days=1)
        receipts = receipts.filter(created_at__gte=yesterday_start, created_at__lt=today_start)
    elif date_preset == 'week':
        week_start = today_start - timedelta(days=now.weekday())
        receipts = receipts.filter(created_at__gte=week_start)
    elif date_preset == 'month':
        month_start = today_start.replace(day=1)
        receipts = receipts.filter(created_at__gte=month_start)

    # Custom Date Range (overrides/applies with start_date & end_date)
    if start_date_str:
        try:
            s_date = datetime.strptime(start_date_str, '%Y-%m-%d')
            s_date = timezone.make_aware(s_date) if timezone.is_naive(s_date) else s_date
            receipts = receipts.filter(created_at__gte=s_date)
        except ValueError:
            pass

    if end_date_str:
        try:
            e_date = datetime.strptime(end_date_str, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
            e_date = timezone.make_aware(e_date) if timezone.is_naive(e_date) else e_date
            receipts = receipts.filter(created_at__lte=e_date)
        except ValueError:
            pass

    # Evaluate base list after date and search filters for dynamic summary stats calculation
    date_filtered_list = list(receipts)

    # Dynamic Summary Statistics (strictly calculated based on current date & search filters)
    total_count = len(date_filtered_list)
    total_revenue = sum(r.amount_paid for r in date_filtered_list)
    total_balance = sum(r.balance_due for r in date_filtered_list)
    paid_count = sum(1 for r in date_filtered_list if r.balance_due == 0 and r.total_price > 0)
    pending_count = sum(1 for r in date_filtered_list if r.balance_due > 0)

    # 3. Status Tab Filter (applied to display list)
    if status_filter == 'paid':
        display_receipts = [r for r in date_filtered_list if r.balance_due == 0 and r.total_price > 0]
    elif status_filter == 'pending':
        display_receipts = [r for r in date_filtered_list if r.balance_due > 0]
    else:
        display_receipts = date_filtered_list

    branches = Branch.objects.filter(is_active=True)

    context = {
        'receipts': display_receipts,
        'query': query,
        'status_filter': status_filter,
        'date_preset': date_preset,
        'start_date': start_date_str,
        'end_date': end_date_str,
        'selected_branch_id': selected_branch_id,
        'total_count': total_count,
        'total_revenue': total_revenue,
        'total_balance': total_balance,
        'paid_count': paid_count,
        'pending_count': pending_count,
        'branches': branches,
        'config': config,
    }
    return render(request, 'opticpro/admin_optical_receipts.html', context)

@login_required
@user_passes_test(is_admin_or_developer)
def admin_daily_expenses(request):
    """Admin view of all daily expenses across all branches"""
    config = SystemConfiguration.objects.first()
    selected_date_str = request.GET.get('date', '')
    selected_branch_id = request.GET.get('branch_id', '')
    
    expenses_qs = DailyExpense.objects.select_related('branch', 'recorded_by').all()
    
    # Date filter
    if selected_date_str:
        try:
            selected_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date()
            expenses_qs = expenses_qs.filter(date=selected_date)
        except ValueError:
            selected_date = None
    else:
        selected_date = None
    
    # Branch filter (Admin can filter by specific branch or see all)
    if selected_branch_id:
        expenses_qs = expenses_qs.filter(branch_id=selected_branch_id)
    
    expenses = list(expenses_qs.order_by('-date', '-created_at'))
    
    # Calculate total expenses
    total_expenses = sum(exp.amount for exp in expenses)
    
    branches = Branch.objects.filter(is_active=True)

    context = {
        'expenses': expenses,
        'total_expenses': total_expenses,
        'branches': branches,
        'config': config,
        'selected_date': selected_date_str,
        'selected_branch_id': selected_branch_id,
    }
    return render(request, 'opticpro/admin_daily_expenses.html', context)

@login_required
@user_passes_test(is_admin_or_developer)
def admin_income_statement(request):
    """Admin view of income statement across all branches"""
    config = SystemConfiguration.objects.first()
    start_date_str = request.GET.get('start_date', '')
    end_date_str = request.GET.get('end_date', '')
    selected_branch_id = request.GET.get('branch_id', '')
    
    # Default to today if no dates provided
    today = timezone.now().date()
    if not start_date_str:
        start_date = today
    else:
        try:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        except ValueError:
            start_date = today
    
    if not end_date_str:
        end_date = today
    else:
        try:
            end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            end_date = today
    
    # Base queryset for receipts within date range
    receipts_qs = OpticalReceipt.objects.select_related('patient', 'patient__branch').filter(
        created_at__date__gte=start_date,
        created_at__date__lte=end_date
    )
    
    # Branch filter (Admin can filter by specific branch or see all)
    if selected_branch_id:
        receipts_qs = receipts_qs.filter(patient__branch_id=selected_branch_id)
    
    receipts = list(receipts_qs.order_by('-created_at'))
    
    # Calculate income metrics
    total_revenue = sum(r.amount_paid for r in receipts)
    total_expected = sum(r.total_price for r in receipts)
    total_balance = sum(r.balance_due for r in receipts)
    paid_count = sum(1 for r in receipts if r.balance_due == 0 and r.total_price > 0)
    pending_count = sum(1 for r in receipts if r.balance_due > 0)
    
    # Get expenses for the same period
    expenses_qs = DailyExpense.objects.filter(
        date__gte=start_date,
        date__lte=end_date
    )
    
    if selected_branch_id:
        expenses_qs = expenses_qs.filter(branch_id=selected_branch_id)
    
    expenses = list(expenses_qs.order_by('-date', '-created_at'))
    total_expenses = sum(exp.amount for exp in expenses)
    
    # Net profit
    net_profit = total_revenue - total_expenses
    
    branches = Branch.objects.filter(is_active=True)

    context = {
        'receipts': receipts,
        'expenses': expenses,
        'total_revenue': total_revenue,
        'total_expected': total_expected,
        'total_balance': total_balance,
        'total_expenses': total_expenses,
        'net_profit': net_profit,
        'paid_count': paid_count,
        'pending_count': pending_count,
        'start_date': start_date.strftime('%Y-%m-%d'),
        'end_date': end_date.strftime('%Y-%m-%d'),
        'selected_branch_id': selected_branch_id,
        'branches': branches,
        'config': config,
    }
    return render(request, 'opticpro/admin_income_statement.html', context)

@login_required
@user_passes_test(is_admin_or_developer)
def admin_secure_customer_data(request):
    """Admin view for securing customer data across all branches"""
    import random
    from datetime import timedelta

    user_profile = get_user_profile(request.user)
    config = SystemConfiguration.objects.first()

    phone_query = request.GET.get('phone', '').strip() or request.POST.get('phone', '').strip()
    email_input = request.POST.get('email', '').strip()

    patients = []
    otp_sent = False
    otp_verified = False
    otp_error = None
    target_email = None

    if phone_query:
        patients = list(Patient.objects.filter(patient_search_q(phone_query)).order_by('-date', '-created_at'))

    # Handle Sending Verification Email (DO NOT save email yet — wait until OTP confirmed)
    if request.method == 'POST' and 'send_verification' in request.POST:
        if not phone_query or not email_input:
            otp_error = "Please enter both the patient's phone number and the email address."
        elif not patients:
            otp_error = f"No patient found matching phone number '{phone_query}'."
        else:
            code = str(random.randint(100000, 999999))
            expires = timezone.now() + timedelta(minutes=10)

            # Store code in patient otp fields, but NOT the email yet
            for p in patients:
                p.otp_code = code
                p.otp_expires = expires
                p.save(update_fields=['otp_code', 'otp_expires'])

            # Store the pending email in session until verified
            request.session[f'pending_email_{phone_query}'] = email_input

            brand = config.brand_name if config else "Dr. Bile Optical"
            subject = f"Confirm Your Privacy Protection — {brand}"
            body = (
                f"Hi {patients[0].fullname},\n\n"
                f"Your 6-digit email security confirmation code is:\n\n"
                f"   {code}\n\n"
                f"Once verified, your optical prescriptions will be locked with Privacy Protection "
                f"and accessible only via 6-digit email OTP.\n\n"
                f"This code expires in 10 minutes.\n\n"
                f"Thank you,\n{brand}"
            )
            sent = send_app_email(email_input, subject, body)
            if sent:
                otp_sent = True
                target_email = email_input
            else:
                otp_error = "Failed to send email. Please check the clinic Gmail settings in System Configuration."

    # Handle OTP Code Verification — ONLY NOW save the email to the patient record
    if request.method == 'POST' and 'verify_code' in request.POST:
        input_code = request.POST.get('otp_code', '').strip()
        pending_email = request.POST.get('email', '').strip() or request.session.get(f'pending_email_{phone_query}', '')

        # Find patients whose OTP matches
        all_patients = Patient.objects.filter(patient_search_q(phone_query))

        valid_patient = None
        for p in all_patients:
            if p.otp_code and p.otp_code == input_code and p.otp_expires and p.otp_expires > timezone.now():
                valid_patient = p
                break

        if valid_patient and pending_email:
            # NOW save the email — only after successful OTP confirmation
            for p in all_patients:
                p.email = pending_email
                p.otp_code = None
                p.otp_expires = None
                p.save(update_fields=['email', 'otp_code', 'otp_expires'])

            # Clear session
            request.session.pop(f'pending_email_{phone_query}', None)

            otp_verified = True
            patients = list(Patient.objects.filter(patient_search_q(phone_query)).order_by('-date', '-created_at'))
            messages.success(request, f"Email '{pending_email}' verified & locked! Patient records are now Privacy Protected.")
        else:
            otp_error = "Invalid or expired 6-digit code. Please check your email and try again."
            otp_sent = True
            target_email = pending_email or request.session.get(f'pending_email_{phone_query}', '')

    context = {
        'config': config,
        'user_profile': user_profile,
        'phone_query': phone_query,
        'email_input': email_input,
        'patients': patients,
        'otp_sent': otp_sent,
        'otp_verified': otp_verified,
        'otp_error': otp_error,
        'target_email': target_email,
    }
    return render(request, 'opticpro/admin_secure_customer_data.html', context)

@login_required
@user_passes_test(is_admin_or_developer)
def exchange_rate_management(request):
    """Admin view for managing USD to SLSH exchange rate"""
    config = SystemConfiguration.objects.first()
    
    if request.method == 'POST':
        new_rate = request.POST.get('usd_to_slsh_rate')
        try:
            rate_value = float(new_rate)
            if rate_value <= 0:
                messages.error(request, 'Exchange rate must be greater than 0.')
            else:
                if config:
                    config.usd_to_slsh_rate = rate_value
                    config.save()
                else:
                    config = SystemConfiguration.objects.create(usd_to_slsh_rate=rate_value)
                messages.success(request, f'Exchange rate updated successfully: 1 USD = {rate_value} SLSH')
                return redirect('exchange_rate_management')
        except (ValueError, TypeError):
            messages.error(request, 'Please enter a valid exchange rate.')
    
    context = {
        'config': config,
        'current_rate': config.usd_to_slsh_rate if config else 1.0,
    }
    return render(request, 'opticpro/exchange_rate_management.html', context)

@login_required
@user_passes_test(is_admin_or_developer)
def export_all_data(request):
    """Export all system data and media files to a zip file (GET request)"""
    from django.core import serializers
    from django.conf import settings
    
    try:
        zip_buffer = io.BytesIO()
        
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            # 1. Export User accounts
            users = User.objects.all()
            users_json = serializers.serialize('json', users)
            zip_file.writestr('users.json', users_json)

            # 2. Export UserProfiles
            user_profiles = UserProfile.objects.all()
            user_profiles_json = serializers.serialize('json', user_profiles)
            zip_file.writestr('user_profiles.json', user_profiles_json)

            # 3. Export SystemConfiguration
            configs = SystemConfiguration.objects.all()
            configs_json = serializers.serialize('json', configs)
            zip_file.writestr('system_configuration.json', configs_json)

            # 4. Export Patients
            patients = Patient.objects.all()
            patients_json = serializers.serialize('json', patients)
            zip_file.writestr('patients.json', patients_json)
            
            # 5. Export Prescriptions
            prescriptions = Prescription.objects.all()
            prescriptions_json = serializers.serialize('json', prescriptions)
            zip_file.writestr('prescriptions.json', prescriptions_json)
            
            # 6. Export OpticalReceipts
            receipts = OpticalReceipt.objects.all()
            receipts_json = serializers.serialize('json', receipts)
            zip_file.writestr('optical_receipts.json', receipts_json)
            
            # 7. Export ReceiptItems
            receipt_items = ReceiptItem.objects.all()
            receipt_items_json = serializers.serialize('json', receipt_items)
            zip_file.writestr('receipt_items.json', receipt_items_json)
            
            # 8. Export DailyExpenses
            expenses = DailyExpense.objects.all()
            expenses_json = serializers.serialize('json', expenses)
            zip_file.writestr('daily_expenses.json', expenses_json)
            
            # 9. Export Branches
            branches = Branch.objects.all()
            branches_json = serializers.serialize('json', branches)
            zip_file.writestr('branches.json', branches_json)

            # 10. Export Media files (brand logos, user avatars, etc.)
            media_root = str(settings.MEDIA_ROOT)
            if os.path.exists(media_root):
                for root, dirs, files in os.walk(media_root):
                    for file in files:
                        file_path = os.path.join(root, file)
                        rel_path = os.path.relpath(file_path, media_root)
                        zip_file.write(file_path, os.path.join('media', rel_path))

            # Add metadata file
            metadata = {
                'export_date': timezone.now().isoformat(),
                'exported_by': request.user.username,
                'version': '2.0',
                'description': 'Complete system data and media files export'
            }
            metadata_json = json.dumps(metadata, cls=DjangoJSONEncoder)
            zip_file.writestr('metadata.json', metadata_json)
        
        # Prepare response
        zip_buffer.seek(0)
        response = HttpResponse(zip_buffer.getvalue(), content_type='application/zip')
        response['Content-Disposition'] = f'attachment; filename="bile_optical_export_{timezone.now().strftime("%Y%m%d_%H%M%S")}.zip"'
        
        return response
    
    except Exception as e:
        import traceback
        error_message = f"Export failed: {str(e)}\n\n{traceback.format_exc()}"
        print(error_message)
        messages.error(request, f'Export failed: {str(e)}')
        return redirect('admin_dashboard')

@login_required
@user_passes_test(is_admin_or_developer)
def import_all_data(request):
    """Import system data and media files from a zip file"""
    from django.core import serializers
    from django.db import transaction
    from django.conf import settings
    
    config = SystemConfiguration.objects.first()
    
    if request.method == 'GET':
        return render(request, 'opticpro/admin_import_data.html', {'config': config})
    
    if 'import_file' not in request.FILES:
        messages.error(request, 'No file uploaded for import.')
        return render(request, 'opticpro/admin_import_data.html', {'config': config})
    
    import_file = request.FILES['import_file']
    
    if not import_file.name.endswith('.zip'):
        messages.error(request, 'Please upload a valid .zip file.')
        return render(request, 'opticpro/admin_import_data.html', {'config': config})
    
    try:
        zip_buffer = io.BytesIO(import_file.read())
        
        with zipfile.ZipFile(zip_buffer, 'r') as zip_file:
            if 'metadata.json' not in zip_file.namelist():
                messages.error(request, 'Invalid export file: missing metadata.json')
                return render(request, 'opticpro/admin_import_data.html', {'config': config})
            
            with zip_file.open('metadata.json') as metadata_file:
                metadata = json.load(metadata_file)
            
            # 1. Extract Media Files first
            media_root = str(settings.MEDIA_ROOT)
            for member in zip_file.namelist():
                if member.startswith('media/') and not member.endswith('/'):
                    rel_path = member[len('media/'):]
                    target_path = os.path.join(media_root, rel_path)
                    os.makedirs(os.path.dirname(target_path), exist_ok=True)
                    with zip_file.open(member) as source, open(target_path, 'wb') as target:
                        target.write(source.read())

            # 2. Database models import in atomic transaction
            with transaction.atomic():
                # Import Users first
                if 'users.json' in zip_file.namelist():
                    with zip_file.open('users.json') as users_file:
                        users_data = users_file.read().decode('utf-8')
                        for obj in serializers.deserialize('json', users_data):
                            obj.save()

                # Import Branches
                if 'branches.json' in zip_file.namelist():
                    with zip_file.open('branches.json') as branches_file:
                        branches_data = branches_file.read().decode('utf-8')
                        for obj in serializers.deserialize('json', branches_data):
                            obj.save()

                # Import SystemConfiguration
                if 'system_configuration.json' in zip_file.namelist():
                    with zip_file.open('system_configuration.json') as config_file:
                        config_data = config_file.read().decode('utf-8')
                        try:
                            for obj in serializers.deserialize('json', config_data):
                                obj.save()
                        except Exception:
                            parsed_config = json.loads(config_data)
                            curr_config = SystemConfiguration.objects.first()
                            if curr_config:
                                curr_config.brand_name = parsed_config.get('brand_name', curr_config.brand_name)
                                curr_config.currency_symbol = parsed_config.get('currency_symbol', curr_config.currency_symbol)
                                curr_config.gmail_sender = parsed_config.get('gmail_sender', curr_config.gmail_sender)
                                curr_config.save()
                            else:
                                SystemConfiguration.objects.create(
                                    brand_name=parsed_config.get('brand_name', 'Dr. Bile ClinicOS'),
                                    currency_symbol=parsed_config.get('currency_symbol', '$'),
                                    gmail_sender=parsed_config.get('gmail_sender', '')
                                )

                # Import UserProfiles
                if 'user_profiles.json' in zip_file.namelist():
                    with zip_file.open('user_profiles.json') as user_profiles_file:
                        profiles_data = user_profiles_file.read().decode('utf-8')
                        try:
                            for obj in serializers.deserialize('json', profiles_data):
                                obj.save()
                        except Exception:
                            parsed_profiles = json.loads(profiles_data)
                            for profile_data in parsed_profiles:
                                if User.objects.filter(username=profile_data['username']).exists():
                                    continue
                                user = User.objects.create_user(
                                    username=profile_data['username'],
                                    password='defaultpassword123'
                                )
                                UserProfile.objects.create(
                                    user=user,
                                    role=profile_data['role'],
                                    branch_id=profile_data.get('branch_id'),
                                    works_all_branches=profile_data.get('works_all_branches', False),
                                    phone=profile_data.get('phone', '')
                                )

                # Import Patients
                if 'patients.json' in zip_file.namelist():
                    with zip_file.open('patients.json') as patients_file:
                        patients_data = patients_file.read().decode('utf-8')
                        for obj in serializers.deserialize('json', patients_data):
                            obj.save()
                
                # Import Prescriptions
                if 'prescriptions.json' in zip_file.namelist():
                    with zip_file.open('prescriptions.json') as prescriptions_file:
                        prescriptions_data = prescriptions_file.read().decode('utf-8')
                        for obj in serializers.deserialize('json', prescriptions_data):
                            obj.save()
                
                # Import OpticalReceipts
                if 'optical_receipts.json' in zip_file.namelist():
                    with zip_file.open('optical_receipts.json') as receipts_file:
                        receipts_data = receipts_file.read().decode('utf-8')
                        for obj in serializers.deserialize('json', receipts_data):
                            obj.save()
                
                # Import ReceiptItems
                if 'receipt_items.json' in zip_file.namelist():
                    with zip_file.open('receipt_items.json') as receipt_items_file:
                        receipt_items_data = receipt_items_file.read().decode('utf-8')
                        for obj in serializers.deserialize('json', receipt_items_data):
                            obj.save()
                
                # Import DailyExpenses
                if 'daily_expenses.json' in zip_file.namelist():
                    with zip_file.open('daily_expenses.json') as expenses_file:
                        expenses_data = expenses_file.read().decode('utf-8')
                        for obj in serializers.deserialize('json', expenses_data):
                            obj.save()

        messages.success(request, f'System data and media files imported successfully!')
        return redirect('admin_dashboard')
        
    except Exception as e:
        import traceback
        print(f"Error importing data: {str(e)}\n\n{traceback.format_exc()}")
        messages.error(request, f'Error importing data: {str(e)}')
        return render(request, 'opticpro/admin_import_data.html', {'config': config})