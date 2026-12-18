from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.db.models import Q
from datetime import datetime, timedelta
from django.contrib import messages
from django.http import JsonResponse
from .models import Patient, UserProfile, Branch, SystemConfiguration, Prescription, OpticalReceipt, ReceiptItem
from .utils import patient_search_q, phone_q

def is_reception_or_admin(user):
    if not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    profile = UserProfile.objects.filter(user=user).first()
    if not profile:
        return False
    return profile.role in ['cashier', 'reception', 'admin', 'developer', 'doctor']

def get_user_profile(user):
    profile = UserProfile.objects.filter(user=user).first()
    if not profile:
        role = 'developer' if user.is_superuser else 'cashier'
        profile = UserProfile.objects.create(
            user=user, 
            role=role,
            works_all_branches=user.is_superuser
        )
    return profile

@login_required
@user_passes_test(is_reception_or_admin)
def reception_dashboard(request):
    user_profile = get_user_profile(request.user)
    today = timezone.now().date()
    
    # Get reminder period filter (default: 6months)
    reminder_period = request.GET.get('reminder_period', '6months')
    
    # Calculate date range based on selected period
    if reminder_period == '1year':
        reminder_date = today - timedelta(days=365)
    else:  # default to 6 months
        reminder_date = today - timedelta(days=180)
    
    patient_qs = Patient.objects.filter(date=today, is_walkin=False)  # Exclude walk-in patients from queue
    if user_profile and user_profile.branch and not user_profile.works_all_branches:
        patient_qs = patient_qs.filter(branch=user_profile.branch)
        
    total_today = patient_qs.count()
    waiting_today = patient_qs.filter(entered_status='waiting').count()
    entered_today = patient_qs.filter(entered_status='entered').count()
    paid_today = patient_qs.filter(paid_status='paid').count()
    not_paid_today = patient_qs.filter(paid_status='not_paid').count()
    
    # Recent waiting queue preview (up to 5 patients)
    waiting_patients = list(patient_qs.filter(entered_status='waiting').order_by('created_at')[:5])
    for idx, patient in enumerate(waiting_patients, 1):
        patient.seq_number = idx

    # --- Cashier Branch Dashboard Decision & Action Metrics ---
    from django.db.models import Sum
    receipt_qs = OpticalReceipt.objects.select_related('patient', 'patient__branch').order_by('-created_at')
    if user_profile and user_profile.branch and not user_profile.works_all_branches:
        receipt_qs = receipt_qs.filter(patient__branch=user_profile.branch)

    # 1. Outstanding Payments for this Branch
    outstanding_receipts = list(receipt_qs.filter(balance_due__gt=0)[:10])
    total_branch_unpaid_balance = receipt_qs.filter(balance_due__gt=0).aggregate(total=Sum('balance_due'))['total'] or 0.0
    outstanding_count = receipt_qs.filter(balance_due__gt=0).count()



    # 2. Prescription Renewal Reminders for Cashier's Branch
    from django.db.models import Q
    rx_has_data_q = (
        ~Q(prescription__od_dv_sph='') | ~Q(prescription__os_dv_sph='') |
        ~Q(prescription__od_nv_sph='') | ~Q(prescription__os_nv_sph='') |
        ~Q(prescription__od_dv_cyl='') | ~Q(prescription__os_dv_cyl='') |
        ~Q(prescription__add_power='') | ~Q(prescription__ipd_distance='') |
        ~Q(prescription__clinical_notes='')
    )
    reminder_qs = Patient.objects.filter(
        date__lte=reminder_date,
        prescription__isnull=False
    ).filter(
        Q(is_walkin=False) | (Q(is_walkin=True) & rx_has_data_q)
    ).distinct().select_related('branch')
    if user_profile and user_profile.branch and not user_profile.works_all_branches:
        reminder_qs = reminder_qs.filter(branch=user_profile.branch)

    annual_reminder_patients = list(reminder_qs.order_by('-date')[:10])
    annual_reminders_count = reminder_qs.count()

    config = SystemConfiguration.objects.first()
    context = {
        'total_today': total_today,
        'waiting_today': waiting_today,
        'entered_today': entered_today,
        'paid_today': paid_today,
        'not_paid_today': not_paid_today,
        'waiting_patients': waiting_patients,
        'user_profile': user_profile,
        'config': config,
        # Outstanding Payments
        'outstanding_receipts': outstanding_receipts,
        'total_branch_unpaid_balance': total_branch_unpaid_balance,
        'outstanding_count': outstanding_count,
        # Prescription Renewal Reminders
        'annual_reminder_patients': annual_reminder_patients,
        'annual_reminders_count': annual_reminders_count,
        'reminder_period': reminder_period,
    }
    return render(request, 'opticpro/reception_dashboard.html', context)

@login_required
@user_passes_test(is_reception_or_admin)
def patient_status_updates(request):
    """API endpoint to check for patient status changes (for real-time notifications)"""
    user_profile = get_user_profile(request.user)
    today = timezone.now().date()
    
    # Get the last check timestamp from request
    last_check = request.GET.get('last_check')
    if last_check:
        try:
            last_check = datetime.fromisoformat(last_check)
        except ValueError:
            last_check = timezone.now() - timedelta(minutes=5)
    else:
        last_check = timezone.now() - timedelta(minutes=5)
    
    # Filter patients for this user's branch
    patient_qs = Patient.objects.filter(date=today, is_walkin=False)
    if user_profile and user_profile.branch and not user_profile.works_all_branches:
        patient_qs = patient_qs.filter(branch=user_profile.branch)
    
    # Find patients whose status changed since last check
    changed_patients = patient_qs.filter(updated_at__gte=last_check)
    
    # Get newly entered patients (doctor called them)
    newly_entered = []
    for patient in changed_patients.filter(entered_status='entered'):
        newly_entered.append({
            'id': patient.id,
            'queue_number': patient.queue_number,
            'fullname': patient.fullname,
            'branch': patient.branch.name if patient.branch else 'Main Branch',
            'time': patient.updated_at.strftime('%H:%M:%S')
        })
    
    # Get count updates
    total_today = patient_qs.count()
    waiting_today = patient_qs.filter(entered_status='waiting').count()
    entered_today = patient_qs.filter(entered_status='entered').count()
    
    response_data = {
        'newly_entered': newly_entered,
        'total_today': total_today,
        'waiting_today': waiting_today,
        'entered_today': entered_today,
        'timestamp': timezone.now().isoformat(),
        'debug': {
            'last_check': last_check.isoformat() if last_check else None,
            'user_branch': user_profile.branch.name if user_profile.branch else None,
            'works_all_branches': user_profile.works_all_branches if user_profile else False
        }
    }
    
    return JsonResponse(response_data)

@login_required
@user_passes_test(is_reception_or_admin)
def patient_lookup(request):
    """
    Find existing customers for the register / walk-in forms.
    ?phone=... matches by the last 7 digits; ?name=... matches by name.
    Returns the latest record per phone number (max 5).
    """
    phone = request.GET.get('phone', '').strip()
    name = request.GET.get('name', '').strip()

    if phone and len(''.join(c for c in phone if c.isdigit())) >= 7:
        qs = Patient.objects.filter(phone_q(phone))
    elif len(name) >= 3:
        qs = Patient.objects.filter(fullname__icontains=name)
    else:
        return JsonResponse({'matches': []})

    matches, seen_phones = [], set()
    for p in qs.order_by('-created_at')[:50]:
        key = p.phone or f"id-{p.id}"
        if key in seen_phones:
            continue
        seen_phones.add(key)
        matches.append({
            'fullname': p.fullname,
            'phone': p.phone,
            'gender': p.gender,
            'age': p.age,
            'address': p.address,
            'last_visit': p.date.strftime('%d %b %Y') if p.date else '',
        })
        if len(matches) == 5:
            break
    return JsonResponse({'matches': matches})


@login_required
@user_passes_test(is_reception_or_admin)
def patient_register(request):
    user_profile = get_user_profile(request.user)
    
    if request.method == 'POST':
        fullname = request.POST.get('fullname', '').strip()
        phone = request.POST.get('phone', '').strip()
        age = request.POST.get('age', '').strip()
        address = request.POST.get('address', '').strip()
        paid_status = request.POST.get('paid_status', 'not_paid')
        
        # Branch determination logic:
        # 1. Selected branch in form (if submitted)
        # 2. Staff user_profile branch
        # 3. Fallback to first active branch
        branch = None
        selected_branch_id = request.POST.get('branch_id')
        if selected_branch_id:
            branch = Branch.objects.filter(id=selected_branch_id).first()
        elif user_profile and user_profile.branch:
            branch = user_profile.branch
        else:
            branch = Branch.objects.filter(is_active=True).first()
            
        today = timezone.now().date()
        queue_number = Patient.get_next_queue_number(today, branch=branch)
        
        gender = request.POST.get('gender', 'male').strip()
        
        patient = Patient.objects.create(
            fullname=fullname,
            phone=phone,
            gender=gender,
            age=int(age) if age and age.isdigit() else None,
            address=address,
            branch=branch,
            paid_status=paid_status,
            queue_number=queue_number,
            date=today
        )
        
        branch_name = branch.name if branch else "Main"
        messages.success(request, f"Patient {fullname} registered at {branch_name} Branch! Queue Number: #{queue_number}")
        return redirect('patient_list')

    branches = Branch.objects.filter(is_active=True)
    config = SystemConfiguration.objects.first()
    context = {
        'branches': branches,
        'user_profile': user_profile,
        'config': config
    }
    return render(request, 'opticpro/patient_register.html', context)

@login_required
@user_passes_test(is_reception_or_admin)
def patient_list(request):
    user_profile = get_user_profile(request.user)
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

    # 3. Branch Filter
    selected_branch_id = request.GET.get('branch_id', '')
    if user_profile and user_profile.branch and not user_profile.works_all_branches:
        patient_qs = patient_qs.filter(branch=user_profile.branch)
    elif selected_branch_id:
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
    waiting_patients = list(patient_qs.filter(entered_status='waiting').order_by('created_at'))
    entered_patients = list(patient_qs.filter(entered_status='entered').order_by('created_at'))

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
    }
    return render(request, 'opticpro/patient_list.html', context)

@login_required
@user_passes_test(is_reception_or_admin)
@require_POST
def mark_as_paid(request, patient_id):
    patient = get_object_or_404(Patient, id=patient_id)
    if patient.paid_status == 'paid':
        messages.info(request, f"Patient {patient.fullname} is already marked as paid.")
    else:
        patient.paid_status = 'paid'
        patient.save()
        messages.success(request, f"Patient {patient.fullname} marked as paid.")
    return redirect(request.META.get('HTTP_REFERER', 'patient_list'))

@login_required
@user_passes_test(is_reception_or_admin)
@require_POST
def mark_as_entered(request, patient_id):
    patient = get_object_or_404(Patient, id=patient_id)
    if patient.entered_status == 'entered':
        messages.info(request, f"Patient {patient.fullname} is already marked as entered.")
    elif patient.paid_status == 'not_paid':
        messages.error(request, f"Patient {patient.fullname} must pay before entering to doctor.")
    else:
        patient.entered_status = 'entered'
        patient.save()
        messages.success(request, f"Patient {patient.fullname} (Queue #{patient.queue_number}) entered doctor room.")
    return redirect(request.META.get('HTTP_REFERER', 'patient_list'))

@login_required
@user_passes_test(is_reception_or_admin)
def doctor_responses(request):
    user_profile = get_user_profile(request.user)
    now = timezone.now()
    today = now.date()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    
    # 1. Date Filtering Parameters (Presets & Custom Date Range)
    date_preset = request.GET.get('date_preset', '').strip()
    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()
    
    # Legacy single date parameter fallback
    single_date_str = request.GET.get('date', '').strip()
    if single_date_str and not date_preset and not start_date_str and not end_date_str:
        start_date_str = single_date_str
        end_date_str = single_date_str

    # Base Queryset for Prescriptions
    prescription_qs = Prescription.objects.select_related('patient', 'patient__branch', 'doctor')

    # Apply Presets if selected
    if date_preset == 'today':
        prescription_qs = prescription_qs.filter(patient__date=today)
    elif date_preset == 'yesterday':
        yesterday = today - timedelta(days=1)
        prescription_qs = prescription_qs.filter(patient__date=yesterday)
    elif date_preset == 'week':
        week_start = today - timedelta(days=today.weekday())
        prescription_qs = prescription_qs.filter(patient__date__gte=week_start)
    elif date_preset == 'month':
        month_start = today.replace(day=1)
        prescription_qs = prescription_qs.filter(patient__date__gte=month_start)
    else:
        # Apply Custom Date Range (if given)
        if start_date_str:
            try:
                s_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
                prescription_qs = prescription_qs.filter(patient__date__gte=s_date)
            except ValueError:
                pass
        if end_date_str:
            try:
                e_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
                prescription_qs = prescription_qs.filter(patient__date__lte=e_date)
            except ValueError:
                pass

        # Default to today if no date filter parameters were specified at all
        if not date_preset and not start_date_str and not end_date_str:
            prescription_qs = prescription_qs.filter(patient__date=today)
            date_preset = 'today'

    # 2. Branch Filter
    selected_branch_id = request.GET.get('branch_id', '')
    if selected_branch_id:
        prescription_qs = prescription_qs.filter(patient__branch_id=selected_branch_id)

    # 3. Search Filter (fullname or phone)
    query = request.GET.get('q', '').strip()
    if query:
        prescription_qs = prescription_qs.filter(
            patient_search_q(query, name_field='patient__fullname', phone_field='patient__phone')
        )

    # 4. Payment Status Filter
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
        'date_preset': date_preset,
        'start_date': start_date_str,
        'end_date': end_date_str,
        'selected_branch_id': selected_branch_id,
        'query': query,
        'paid_status': paid_status,
        'is_today': (date_preset == 'today' or (start_date_str == today.strftime('%Y-%m-%d') and end_date_str == today.strftime('%Y-%m-%d'))),
    }
    return render(request, 'opticpro/doctor_responses.html', context)

@login_required
@user_passes_test(is_reception_or_admin)
def optical_receipt(request, patient_id):
    patient = get_object_or_404(Patient, id=patient_id)
    prescription = getattr(patient, 'prescription', None)
    
    # Get or initialize optical receipt
    receipt, created = OpticalReceipt.objects.get_or_create(patient=patient)
    if prescription and not receipt.prescription:
        receipt.prescription = prescription
        receipt.save()

    # Ensure default salesperson name and customer ticket number if empty
    needs_save = created
    if not receipt.salesperson_name:
        receipt.salesperson_name = request.user.get_full_name() or request.user.username
        needs_save = True
        
    if not receipt.customer_number:
        if patient.is_walkin:
            receipt.customer_number = f"W-{patient.id}"  # Walk-in format
        else:
            receipt.customer_number = str(patient.queue_number) if patient.queue_number else str(patient.id)
        needs_save = True

    if needs_save:
        receipt.save()

    if request.method == 'POST':
        item_price = request.POST.get('item_price', '0')
        total_price = request.POST.get('total_price', '0')
        amount_paid = request.POST.get('amount_paid', '0')
        ready_time = request.POST.get('ready_time', '').strip()
        lens_type_summary = request.POST.get('lens_type_summary', '').strip()
        customer_number = request.POST.get('customer_number', '').strip()
        salesperson_name = request.POST.get('salesperson_name', '').strip()

        try:
            receipt.item_price = float(item_price) if item_price else 0.0
        except ValueError:
            receipt.item_price = 0.0

        try:
            receipt.amount_paid = float(amount_paid) if amount_paid else 0.0
        except ValueError:
            receipt.amount_paid = 0.0

        receipt.ready_time = ready_time
        receipt.lens_type_summary = lens_type_summary
        receipt.customer_number = customer_number
        receipt.salesperson_name = salesperson_name

        # Handle receipt items - delete existing and create new ones
        receipt.items.all().delete()
        services_sum = 0.0
        for key in request.POST:
            if key.startswith('service_name_'):
                item_id = key.split('_')[-1]
                service_name = request.POST.get(f'service_name_{item_id}', '').strip()
                service_price = request.POST.get(f'service_price_{item_id}', '0.00').strip()
                
                if service_name:
                    try:
                        price_val = float(service_price) if service_price else 0.0
                        services_sum += price_val
                        ReceiptItem.objects.create(
                            receipt=receipt,
                            service_name=service_name,
                            price=price_val
                        )
                    except ValueError:
                        pass

        # Total Price = Item Price + sum of all service items
        receipt.total_price = receipt.item_price + services_sum
        receipt.balance_due = max(0.0, receipt.total_price - receipt.amount_paid)
        receipt.snapshot_exchange_rate_if_unlocked()
        receipt.save()

        # Synchronize patient payment status
        if receipt.amount_paid >= receipt.total_price and receipt.total_price > 0:
            patient.paid_status = 'paid'
            patient.save()

        messages.success(request, f"Optical Receipt V. #{receipt.receipt_number} saved! Opening A5 print preview...")
        return redirect(f"/reception/optical-receipt/{patient.id}/?saved=1")

    config = SystemConfiguration.objects.first()
    exchange_rate = receipt.get_display_exchange_rate()
    total_slsh = receipt.get_slsh_amount(receipt.total_price)
    paid_slsh = receipt.get_slsh_amount(receipt.amount_paid)
    balance_slsh = receipt.get_slsh_amount(receipt.balance_due)

    context = {
        'patient': patient,
        'prescription': prescription,
        'receipt': receipt,
        'config': config,
        'total_slsh': total_slsh,
        'paid_slsh': paid_slsh,
        'balance_slsh': balance_slsh,
        'display_exchange_rate': exchange_rate,
        'exchange_rate_locked': receipt.exchange_rate_locked,
    }
    return render(request, 'opticpro/optical_receipt.html', context)

@login_required
@user_passes_test(is_reception_or_admin)
def optical_receipt_list(request):
    query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', 'all').strip()
    date_preset = request.GET.get('date_preset', '').strip()
    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()
    
    receipts = OpticalReceipt.objects.select_related('patient', 'patient__branch').order_by('-created_at')
    
    # Filter by user's branch if receptionist with assigned branch
    user_prof = get_user_profile(request.user)
    if user_prof and user_prof.branch and not request.user.is_superuser and user_prof.role in ['reception', 'cashier']:
        receipts = receipts.filter(patient__branch=user_prof.branch)
        
    # 1. Search Query Filter (phone uses last-7-digit suffix matching)
    if query:
        receipts = receipts.filter(
            Q(receipt_number__icontains=query) |
            patient_search_q(query, name_field='patient__fullname', phone_field='patient__phone') |
            Q(customer_number__icontains=query) |
            Q(salesperson_name__icontains=query) |
            Q(patient__address__icontains=query)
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

    context = {
        'receipts': display_receipts,
        'query': query,
        'status_filter': status_filter,
        'date_preset': date_preset,
        'start_date': start_date_str,
        'end_date': end_date_str,
        'total_count': total_count,
        'total_revenue': total_revenue,
        'total_balance': total_balance,
        'paid_count': paid_count,
        'pending_count': pending_count,
    }
    return render(request, 'opticpro/optical_receipt_list.html', context)

@login_required
@user_passes_test(is_reception_or_admin)
def optical_receipt_walkin(request):
    user_prof = get_user_profile(request.user)
    branches = Branch.objects.filter(is_active=True)
    default_branch = user_prof.branch if (user_prof and user_prof.branch) else branches.first()
    
    # Determine if branch field should be readonly (user assigned to single branch)
    branch_readonly = False
    if user_prof and user_prof.branch and not user_prof.works_all_branches:
        branch_readonly = True

    if request.method == 'POST':
        fullname = request.POST.get('fullname', '').strip()
        phone = request.POST.get('phone', '').strip()
        age = request.POST.get('age', '').strip()
        branch_id = request.POST.get('branch', '')
        
        # If user is assigned to single branch, override with their branch
        if user_prof and user_prof.branch and not user_prof.works_all_branches:
            branch_id = str(user_prof.branch.id)
        
        # Financial & Order fields
        item_price = request.POST.get('item_price', '0.00').strip()
        total_price = request.POST.get('total_price', '0.00').strip()
        amount_paid = request.POST.get('amount_paid', '0.00').strip()
        ready_time = request.POST.get('ready_time', '').strip()
        lens_type_summary = request.POST.get('lens_type_summary', '').strip()
        customer_number = request.POST.get('customer_number', '').strip()
        salesperson_name = request.POST.get('salesperson_name', '').strip()

        # Optional Refraction inputs (if brought external Rx)
        od_dv_sph = request.POST.get('od_dv_sph', '').strip()
        od_dv_cyl = request.POST.get('od_dv_cyl', '').strip()
        od_dv_axis = request.POST.get('od_dv_axis', '').strip()
        os_dv_sph = request.POST.get('os_dv_sph', '').strip()
        os_dv_cyl = request.POST.get('os_dv_cyl', '').strip()
        os_dv_axis = request.POST.get('os_dv_axis', '').strip()

        od_nv_sph = request.POST.get('od_nv_sph', '').strip()
        od_nv_cyl = request.POST.get('od_nv_cyl', '').strip()
        od_nv_axis = request.POST.get('od_nv_axis', '').strip()
        os_nv_sph = request.POST.get('os_nv_sph', '').strip()
        os_nv_cyl = request.POST.get('os_nv_cyl', '').strip()
        os_nv_axis = request.POST.get('os_nv_axis', '').strip()

        add_power = request.POST.get('add_power', '').strip()
        ipd_distance = request.POST.get('ipd_distance', '').strip()

        if not fullname:
            messages.error(request, "Please enter customer full name.")
            return redirect('optical_receipt_walkin')

        selected_branch = get_object_or_404(Branch, id=branch_id) if branch_id else default_branch
        today = timezone.now().date()

        # Parse age safely
        try:
            age_val = int(age) if age and age.isdigit() else None
        except (ValueError, TypeError):
            age_val = None

        try:
            item_p = float(item_price) if item_price else 0.0
        except ValueError:
            item_p = 0.0

        try:
            amt_p = float(amount_paid) if amount_paid else 0.0
        except ValueError:
            amt_p = 0.0

        gender = request.POST.get('gender', 'male').strip()

        # 1. Create Patient record for Walk-in customer
        patient = Patient.objects.create(
            fullname=fullname,
            phone=phone,
            gender=gender,
            age=age_val,
            address=request.POST.get('address', '').strip(),
            branch=selected_branch,
            date=today,
            queue_number=None,
            is_walkin=True,
            paid_status='not_paid',
            entered_status='entered'
        )

        # 2. Create Prescription if any refraction value is provided
        prescription = None
        rx_values = [
            od_dv_sph, od_dv_cyl, od_dv_axis, os_dv_sph, os_dv_cyl, os_dv_axis,
            od_nv_sph, od_nv_cyl, od_nv_axis, os_nv_sph, os_nv_cyl, os_nv_axis,
            add_power, ipd_distance
        ]
        if any(rx_values):
            prescription = Prescription.objects.create(
                patient=patient,
                doctor=request.user,
                od_dv_sph=od_dv_sph,
                od_dv_cyl=od_dv_cyl,
                od_dv_axis=od_dv_axis,
                os_dv_sph=os_dv_sph,
                os_dv_cyl=os_dv_cyl,
                os_dv_axis=os_dv_axis,
                od_nv_sph=od_nv_sph,
                od_nv_cyl=od_nv_cyl,
                od_nv_axis=od_nv_axis,
                os_nv_sph=os_nv_sph,
                os_nv_cyl=os_nv_cyl,
                os_nv_axis=os_nv_axis,
                add_power=add_power,
                ipd_distance=ipd_distance,
            )

        # 3. Create OpticalReceipt
        receipt = OpticalReceipt.objects.create(
            patient=patient,
            prescription=prescription,
            item_price=item_p,
            total_price=item_p,
            amount_paid=amt_p,
            ready_time=ready_time,
            lens_type_summary=lens_type_summary,
            customer_number=customer_number or f"W-{patient.id}",
            salesperson_name=salesperson_name or request.user.get_full_name() or request.user.username,
        )

        # 4. Create Receipt Items and compute sum
        services_sum = 0.0
        for key in request.POST:
            if key.startswith('service_name_'):
                item_id = key.split('_')[-1]
                service_name = request.POST.get(f'service_name_{item_id}', '').strip()
                service_price = request.POST.get(f'service_price_{item_id}', '0.00').strip()
                
                if service_name:
                    try:
                        price_val = float(service_price) if service_price else 0.0
                        services_sum += price_val
                        ReceiptItem.objects.create(
                            receipt=receipt,
                            service_name=service_name,
                            price=price_val
                        )
                    except ValueError:
                        pass

        receipt.total_price = item_p + services_sum
        receipt.balance_due = max(0.0, receipt.total_price - receipt.amount_paid)
        receipt.snapshot_exchange_rate_if_unlocked()
        receipt.save()

        if receipt.amount_paid >= receipt.total_price and receipt.total_price > 0:
            patient.paid_status = 'paid'
            patient.save()

        messages.success(request, (
            f"Walk-in Optical Receipt V. #{receipt.receipt_number} created! "
            + ("Lens order — Rx recorded." if prescription else "Frame / services only — no lens fabrication.")
        ))
        return redirect(f"/reception/optical-receipt/{patient.id}/?saved=1")

    config = SystemConfiguration.objects.first()
    context = {
        'branches': branches,
        'default_branch': default_branch,
        'branch_readonly': branch_readonly,
        'config': config,
        'display_exchange_rate': SystemConfiguration.current_usd_to_slsh_rate(),
    }
    return render(request, 'opticpro/optical_receipt_walkin.html', context)


# ---------------------------------------------------------------------------
# Daily Expenses
# ---------------------------------------------------------------------------

@login_required
@user_passes_test(is_reception_or_admin)
def daily_expenses(request):
    from .models import DailyExpense
    from django.db.models import Sum
    from datetime import date as date_type

    config = SystemConfiguration.objects.first()
    user_profile = UserProfile.objects.filter(user=request.user).first()
    branches = Branch.objects.filter(is_active=True).order_by('name')

    # Every user is automatically assigned to their own branch;
    # only admin/developer (or superusers) may switch to other branches.
    home_branch = user_profile.branch if user_profile else None
    can_see_all = request.user.is_superuser or bool(
        user_profile and user_profile.role in ['admin', 'developer']
    )
    if not can_see_all and not home_branch:
        messages.error(request, "You are not assigned to a branch. Ask an admin to assign your branch before recording expenses.")

    # --- Handle POST: add a new expense ---
    if request.method == 'POST':
        expense_name = request.POST.get('expense_name', '').strip()
        amount_str = request.POST.get('amount', '').strip()
        expense_date_str = request.POST.get('expense_date', '').strip()
        note = request.POST.get('note', '').strip()
        branch_id = request.POST.get('branch_id', '').strip()

        errors = []
        if not expense_name:
            errors.append("Expense name is required.")
        try:
            amount = float(amount_str)
            if amount <= 0:
                raise ValueError
        except ValueError:
            errors.append("Please enter a valid positive amount.")

        try:
            expense_date = datetime.strptime(expense_date_str, '%Y-%m-%d').date() if expense_date_str else date_type.today()
        except ValueError:
            expense_date = date_type.today()

        # Resolve the target branch
        if can_see_all and branch_id:
            target_branch = Branch.objects.filter(id=branch_id, is_active=True).first()
        elif home_branch:
            target_branch = home_branch
        else:
            target_branch = None

        if not target_branch:
            errors.append("No valid branch selected.")

        if not errors:
            DailyExpense.objects.create(
                branch=target_branch,
                name=expense_name,
                amount=amount,
                date=expense_date,
                note=note,
                recorded_by=request.user,
            )
            messages.success(request, f"Expense '{expense_name}' of ${amount:.2f} recorded successfully.")
            return redirect('daily_expenses')
        else:
            for e in errors:
                messages.error(request, e)

    # --- GET: list & filter expenses ---
    selected_date_str = request.GET.get('date', '')
    selected_branch_id = request.GET.get('branch_id', str(home_branch.id) if home_branch else '')

    try:
        selected_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date() if selected_date_str else date_type.today()
    except ValueError:
        selected_date = date_type.today()

    expense_qs = DailyExpense.objects.select_related('branch', 'recorded_by').all()

    # Branch scoping
    if not can_see_all:
        expense_qs = expense_qs.filter(branch=home_branch) if home_branch else expense_qs.none()
    elif selected_branch_id:
        expense_qs = expense_qs.filter(branch_id=selected_branch_id)

    # Date filter
    expense_qs = expense_qs.filter(date=selected_date)

    total_today = expense_qs.aggregate(total=Sum('amount'))['total'] or 0

    context = {
        'config': config,
        'user_profile': user_profile,
        'branches': branches,
        'home_branch': home_branch,
        'can_see_all': can_see_all,
        'expenses': expense_qs,
        'selected_date': selected_date.strftime('%Y-%m-%d'),
        'selected_branch_id': str(selected_branch_id),
        'total_today': total_today,
        'today': date_type.today().strftime('%Y-%m-%d'),
        # Cashiers/receptionists cannot delete expenses
        'can_delete_expenses': user_profile and user_profile.role in ['admin', 'developer'],
    }
    return render(request, 'opticpro/daily_expenses.html', context)


@login_required
@user_passes_test(is_reception_or_admin)
def delete_expense(request, expense_id):
    """Only admin/developer roles may delete expenses — cashiers are blocked."""
    from .models import DailyExpense
    user_profile = UserProfile.objects.filter(user=request.user).first()
    if not user_profile or user_profile.role not in ['admin', 'developer']:
        messages.error(request, "You do not have permission to delete expenses.")
        return redirect('daily_expenses')
    expense = DailyExpense.objects.filter(id=expense_id).first()
    if expense and request.method == 'POST':
        name = expense.name
        expense.delete()
        messages.success(request, f"Expense '{name}' deleted.")
    return redirect('daily_expenses')


# ---------------------------------------------------------------------------
# Income Statement
# ---------------------------------------------------------------------------

@login_required
@user_passes_test(is_reception_or_admin)
def income_statement(request):
    from .models import DailyExpense
    from django.db.models import Sum, Count
    from datetime import date as date_type

    config = SystemConfiguration.objects.first()
    user_profile = UserProfile.objects.filter(user=request.user).first()
    branches = Branch.objects.filter(is_active=True).order_by('name')

    # Branch scope
    if user_profile and user_profile.branch and not user_profile.works_all_branches:
        home_branch = user_profile.branch
        can_see_all = False
    else:
        home_branch = None
        can_see_all = True

    # --- Filters ---
    selected_branch_id = request.GET.get('branch_id', '')
    period = request.GET.get('period', 'month')          # today / week / month / custom
    start_date_str = request.GET.get('start_date', '')
    end_date_str = request.GET.get('end_date', '')

    today = date_type.today()

    # Resolve period → start/end dates
    if period == 'today':
        start_date = end_date = today
    elif period == 'week':
        start_date = today - timedelta(days=today.weekday())
        end_date = today
    elif period == 'custom' and start_date_str and end_date_str:
        try:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            start_date = today.replace(day=1)
            end_date = today
    else:
        # Default: this month
        period = 'month'
        start_date = today.replace(day=1)
        end_date = today

    # --- Base querysets ---
    receipt_qs = OpticalReceipt.objects.select_related('patient__branch').filter(
        patient__branch__isnull=False,
        created_at__date__gte=start_date,
        created_at__date__lte=end_date,
    )
    expense_qs = DailyExpense.objects.select_related('branch').filter(
        date__gte=start_date,
        date__lte=end_date,
    )

    # Branch filter
    if not can_see_all and home_branch:
        receipt_qs = receipt_qs.filter(patient__branch=home_branch)
        expense_qs = expense_qs.filter(branch=home_branch)
    elif selected_branch_id:
        receipt_qs = receipt_qs.filter(patient__branch_id=selected_branch_id)
        expense_qs = expense_qs.filter(branch_id=selected_branch_id)

    # --- Aggregate totals ---
    total_revenue = receipt_qs.aggregate(t=Sum('amount_paid'))['t'] or 0
    total_invoiced = receipt_qs.aggregate(t=Sum('total_price'))['t'] or 0
    total_balance_due = receipt_qs.aggregate(t=Sum('balance_due'))['t'] or 0
    total_expenses = expense_qs.aggregate(t=Sum('amount'))['t'] or 0
    net_income = float(total_revenue) - float(total_expenses)

    # --- Per-branch breakdown (only shown when can_see_all and no branch filter) ---
    branch_breakdown = []
    if can_see_all and not selected_branch_id:
        for branch in branches:
            br_revenue = receipt_qs.filter(patient__branch=branch).aggregate(t=Sum('amount_paid'))['t'] or 0
            br_expenses = expense_qs.filter(branch=branch).aggregate(t=Sum('amount'))['t'] or 0
            br_invoiced = receipt_qs.filter(patient__branch=branch).aggregate(t=Sum('total_price'))['t'] or 0
            br_balance = receipt_qs.filter(patient__branch=branch).aggregate(t=Sum('balance_due'))['t'] or 0
            br_receipts_count = receipt_qs.filter(patient__branch=branch).count()
            branch_breakdown.append({
                'branch': branch,
                'revenue': float(br_revenue),
                'invoiced': float(br_invoiced),
                'balance_due': float(br_balance),
                'expenses': float(br_expenses),
                'net': float(br_revenue) - float(br_expenses),
                'receipts_count': br_receipts_count,
            })

    # --- Top expenses breakdown ---
    top_expenses = (
        expense_qs
        .values('name')
        .annotate(total=Sum('amount'), count=Count('id'))
        .order_by('-total')[:10]
    )

    context = {
        'config': config,
        'user_profile': user_profile,
        'branches': branches,
        'home_branch': home_branch,
        'can_see_all': can_see_all,
        'selected_branch_id': str(selected_branch_id),
        'period': period,
        'start_date': start_date.strftime('%Y-%m-%d'),
        'end_date': end_date.strftime('%Y-%m-%d'),
        'total_revenue': float(total_revenue),
        'total_invoiced': float(total_invoiced),
        'total_balance_due': float(total_balance_due),
        'total_expenses': float(total_expenses),
        'net_income': net_income,
        'branch_breakdown': branch_breakdown,
        'top_expenses': top_expenses,
        'receipts_count': receipt_qs.count(),
        'expenses_count': expense_qs.count(),
    }
    return render(request, 'opticpro/income_statement.html', context)

@login_required
@user_passes_test(is_reception_or_admin)
def secure_customer_data(request):
    import random
    from datetime import timedelta
    from opticpro.views import send_app_email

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
    return render(request, 'opticpro/secure_customer_data.html', context)
