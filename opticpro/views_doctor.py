from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils import timezone
from django.contrib import messages
from django.db.models import Q
from django.views.decorators.http import require_POST
from datetime import datetime
from .models import Patient, UserProfile, Branch, SystemConfiguration, Prescription, OpticalReceipt
from .utils import patient_search_q

def is_doctor_or_admin(user):
    if not user.is_authenticated:
        return False
    profile = UserProfile.objects.filter(user=user).first()
    if not profile:
        return False
    return profile.role in ['doctor', 'admin', 'developer']

def get_user_profile(user):
    profile = UserProfile.objects.filter(user=user).first()
    if not profile:
        profile = UserProfile.objects.create(user=user, role='doctor')
    return profile

@login_required
@user_passes_test(is_doctor_or_admin)
def doctor_dashboard(request):
    user_profile = get_user_profile(request.user)
    today = timezone.now().date()
    
    patient_qs = Patient.objects.filter(date=today)
    
    if user_profile and user_profile.branch and not user_profile.works_all_branches:
        patient_qs = patient_qs.filter(branch=user_profile.branch)
    elif request.GET.get('branch_id'):
        patient_qs = patient_qs.filter(branch_id=request.GET.get('branch_id'))
        
    total_today = patient_qs.count()
    waiting_today = patient_qs.filter(entered_status='waiting').count()
    entered_today = patient_qs.filter(entered_status='entered').count()
    
    entered_patients = list(patient_qs.filter(entered_status='entered').select_related('branch').order_by('created_at'))
    for idx, patient in enumerate(entered_patients, 1):
        patient.seq_number = idx

    waiting_patients = list(patient_qs.filter(entered_status='waiting').select_related('branch').order_by('created_at'))
    for idx, patient in enumerate(waiting_patients, 1):
        patient.seq_number = idx

    branches = Branch.objects.filter(is_active=True)
    config = SystemConfiguration.objects.first()
    
    context = {
        'total_today': total_today,
        'waiting_today': waiting_today,
        'entered_today': entered_today,
        'entered_patients': entered_patients,
        'waiting_patients': waiting_patients,
        'branches': branches,
        'user_profile': user_profile,
        'config': config,
        'selected_branch_id': request.GET.get('branch_id', ''),
    }
    return render(request, 'opticpro/doctor_dashboard.html', context)

@login_required
@user_passes_test(is_doctor_or_admin)
@require_POST
def call_patient(request, patient_id):
    """Immediately mark patient as entered when doctor calls them"""
    patient = get_object_or_404(Patient, id=patient_id)
    
    if patient.entered_status == 'entered':
        messages.info(request, f"Patient {patient.fullname} is already inside the doctor room.")
    else:
        patient.entered_status = 'entered'
        patient.save()
        messages.success(request, f"Called {patient.fullname} (Queue #{patient.queue_number}) to doctor room.")
    
    return redirect('write_prescription', patient_id=patient.id)

@login_required
@user_passes_test(is_doctor_or_admin)
def write_prescription(request, patient_id):
    patient = get_object_or_404(Patient, id=patient_id)
    prescription, created = Prescription.objects.get_or_create(patient=patient)
    
    if request.method == 'POST':
        prescription.doctor = request.user
        
        # Visual Acuity
        prescription.od_vasc = request.POST.get('od_vasc', '')
        prescription.od_vacc = request.POST.get('od_vacc', '')
        prescription.od_vaph = request.POST.get('od_vaph', '')
        
        prescription.os_vasc = request.POST.get('os_vasc', '')
        prescription.os_vacc = request.POST.get('os_vacc', '')
        prescription.os_vaph = request.POST.get('os_vaph', '')
        
        # Auto Refract
        prescription.od_auto_refract = request.POST.get('od_auto_refract', '')
        prescription.os_auto_refract = request.POST.get('os_auto_refract', '')

        # Previous Refraction Prescription
        # Previous Distance Vision
        prescription.prev_od_dv_sph = request.POST.get('prev_od_dv_sph', '')
        prescription.prev_od_dv_cyl = request.POST.get('prev_od_dv_cyl', '')
        prescription.prev_od_dv_axis = request.POST.get('prev_od_dv_axis', '')
        prescription.prev_od_dv_va = request.POST.get('prev_od_dv_va', '')

        prescription.prev_os_dv_sph = request.POST.get('prev_os_dv_sph', '')
        prescription.prev_os_dv_cyl = request.POST.get('prev_os_dv_cyl', '')
        prescription.prev_os_dv_axis = request.POST.get('prev_os_dv_axis', '')
        prescription.prev_os_dv_va = request.POST.get('prev_os_dv_va', '')

        # Previous Near Vision
        prescription.prev_od_nv_sph = request.POST.get('prev_od_nv_sph', '')
        prescription.prev_od_nv_cyl = request.POST.get('prev_od_nv_cyl', '')
        prescription.prev_od_nv_axis = request.POST.get('prev_od_nv_axis', '')
        prescription.prev_od_nv_va = request.POST.get('prev_od_nv_va', '')

        prescription.prev_os_nv_sph = request.POST.get('prev_os_nv_sph', '')
        prescription.prev_os_nv_cyl = request.POST.get('prev_os_nv_cyl', '')
        prescription.prev_os_nv_axis = request.POST.get('prev_os_nv_axis', '')
        prescription.prev_os_nv_va = request.POST.get('prev_os_nv_va', '')

        # Distance Vision
        prescription.od_dv_sph = request.POST.get('od_dv_sph', '')
        prescription.od_dv_cyl = request.POST.get('od_dv_cyl', '')
        prescription.od_dv_axis = request.POST.get('od_dv_axis', '')
        prescription.od_dv_va = request.POST.get('od_dv_va', '')
        
        prescription.os_dv_sph = request.POST.get('os_dv_sph', '')
        prescription.os_dv_cyl = request.POST.get('os_dv_cyl', '')
        prescription.os_dv_axis = request.POST.get('os_dv_axis', '')
        prescription.os_dv_va = request.POST.get('os_dv_va', '')
        
        # Near Vision
        prescription.od_nv_sph = request.POST.get('od_nv_sph', '')
        prescription.od_nv_cyl = request.POST.get('od_nv_cyl', '')
        prescription.od_nv_axis = request.POST.get('od_nv_axis', '')
        prescription.od_nv_va = request.POST.get('od_nv_va', '')
        
        prescription.os_nv_sph = request.POST.get('os_nv_sph', '')
        prescription.os_nv_cyl = request.POST.get('os_nv_cyl', '')
        prescription.os_nv_axis = request.POST.get('os_nv_axis', '')
        prescription.os_nv_va = request.POST.get('os_nv_va', '')
        
        # IPD & ADD
        prescription.ipd_distance = request.POST.get('ipd_distance', '')
        prescription.ipd_near = request.POST.get('ipd_near', '')
        prescription.add_power = request.POST.get('add_power', '')
        
        # Lenses Advised Checkboxes
        prescription.lens_distance = request.POST.get('lens_distance') == 'on'
        prescription.lens_near = request.POST.get('lens_near') == 'on'
        prescription.lens_single = request.POST.get('lens_single') == 'on'
        prescription.lens_progressive = request.POST.get('lens_progressive') == 'on'
        prescription.lens_half_eye = request.POST.get('lens_half_eye') == 'on'
        prescription.lens_bifocal = request.POST.get('lens_bifocal') == 'on'
        prescription.lens_anti_reflection = request.POST.get('lens_anti_reflection') == 'on'
        prescription.lens_white = request.POST.get('lens_white') == 'on'
        prescription.lens_high_index = request.POST.get('lens_high_index') == 'on'
        prescription.lens_photochromic = request.POST.get('lens_photochromic') == 'on'
        prescription.lens_contact_lenses = request.POST.get('lens_contact_lenses') == 'on'
        prescription.lens_blue_cut = request.POST.get('lens_blue_cut') == 'on'
        
        prescription.clinical_notes = request.POST.get('clinical_notes', '')
        prescription.save()
        
        messages.success(request, f"Prescription for {patient.fullname} created successfully and sent to Cashier!")
        return redirect('doctor_dashboard')
        
    config = SystemConfiguration.objects.first()
    context = {
        'patient': patient,
        'prescription': prescription,
        'config': config
    }
    return render(request, 'opticpro/doctor_prescription_form.html', context)

@login_required
def view_staff_prescription(request, patient_id):
    patient = get_object_or_404(Patient, id=patient_id)
    prescription = get_object_or_404(Prescription, patient=patient)
    config = SystemConfiguration.objects.first()
    
    context = {
        'patient': patient,
        'prescription': prescription,
        'config': config
    }
    return render(request, 'opticpro/staff_prescription_card.html', context)

@login_required
@user_passes_test(is_doctor_or_admin)
def doctor_patient_search(request):
    user_profile = get_user_profile(request.user)
    query = request.GET.get('q', '').strip()
    rx_filter = request.GET.get('rx_filter', 'all')  # 'all', 'rx_only', 'critical_only'
    selected_branch_id = request.GET.get('branch_id', '')
    selected_date_str = request.GET.get('date', '')

    patient_qs = Patient.objects.select_related('branch', 'prescription', 'prescription__doctor').all()

    # Branch filter
    if user_profile and user_profile.branch and not user_profile.works_all_branches:
        patient_qs = patient_qs.filter(branch=user_profile.branch)
    elif selected_branch_id:
        patient_qs = patient_qs.filter(branch_id=selected_branch_id)

    # Date filter
    if selected_date_str:
        try:
            sel_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date()
            patient_qs = patient_qs.filter(date=sel_date)
        except ValueError:
            pass

    # Search Query (fullname, phone — last-7-digit suffix matching — or clinical notes)
    if query:
        patient_qs = patient_qs.filter(
            patient_search_q(query) |
            Q(prescription__clinical_notes__icontains=query)
        )

    # Rx & Critical Remarks Filter
    if rx_filter == 'rx_only':
        patient_qs = patient_qs.filter(prescription__isnull=False)
    elif rx_filter == 'critical_only':
        patient_qs = patient_qs.filter(prescription__isnull=False).exclude(prescription__clinical_notes='')

    patients = list(patient_qs.order_by('-date', '-created_at'))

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

    total_patients_count = len(patients)
    prescriptions_count = 0
    critical_remarks_count = 0

    critical_keywords = ['critical', 'urgent', 'severe', 'danger', 'alert', 'warning', 'glaucoma', 'cataract', 'high risk', 'retinopathy', 'macular']

    for patient in patients:
        rx = getattr(patient, 'prescription', None)
        if rx:
            prescriptions_count += 1
            active_lenses = []
            for field, label in lens_fields:
                if getattr(rx, field, False):
                    active_lenses.append(label)
            rx.active_lenses = active_lenses

            notes = (rx.clinical_notes or '').strip()
            if notes:
                rx.has_remarks = True
                notes_lower = notes.lower()
                rx.is_critical = any(kw in notes_lower for kw in critical_keywords) or (rx_filter == 'critical_only')
                critical_remarks_count += 1
            else:
                rx.has_remarks = False
                rx.is_critical = False

    branches = Branch.objects.filter(is_active=True)
    config = SystemConfiguration.objects.first()

    context = {
        'patients': patients,
        'query': query,
        'rx_filter': rx_filter,
        'selected_branch_id': selected_branch_id,
        'selected_date': selected_date_str,
        'branches': branches,
        'user_profile': user_profile,
        'config': config,
        'total_patients_count': total_patients_count,
        'prescriptions_count': prescriptions_count,
        'critical_remarks_count': critical_remarks_count,
    }
    return render(request, 'opticpro/doctor_patient_search.html', context)


