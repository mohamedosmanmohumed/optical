from django.urls import path
from django.contrib.auth import views as auth_views
from django.shortcuts import redirect
from . import views, views_receptionist, views_doctor, views_admin

def root_redirect(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    return redirect('public_prescription_lookup')

urlpatterns = [
    path('', root_redirect, name='root'),
    path('login/', auth_views.LoginView.as_view(template_name='opticpro/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),
    path('forgot-password/', views.forgot_password, name='forgot_password'),
    path('forgot-password/verify/', views.forgot_password_verify, name='forgot_password_verify'),
    path('forgot-password/resend/', views.forgot_password_resend, name='forgot_password_resend'),
    path('forgot-password/reset/', views.reset_password, name='reset_password'),
    path('patient-prescriptions/', views.public_prescription_lookup, name='public_prescription_lookup'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('developer/', views.developer_dashboard, name='developer_dashboard'),
    path('branch-admin/', views.admin_dashboard, name='admin_dashboard'),
    path('doctor/', views_doctor.doctor_dashboard, name='doctor_dashboard'),
    path('system-config/', views.system_configuration, name='system_configuration'),
    path('users/', views.user_management, name='user_management'),
    path('users/directory/', views.user_directory, name='user_directory'),
    path('users/create/', views.create_user, name='create_user'),
    path('customers/directory/', views.customer_directory, name='customer_directory'),
    path('customers/export/', views.export_customers_excel, name='export_customers_excel'),
    path('customers/send-sms/', views.send_sms_to_customers, name='send_sms_to_customers'),
    path('users/edit/<int:user_id>/', views.edit_user, name='edit_user'),
    path('users/toggle-active/<int:user_id>/', views.toggle_user_active, name='toggle_user_active'),
    path('users/delete/<int:user_id>/', views.delete_user, name='delete_user'),
    path('branches/', views.branch_management, name='branch_management'),
    path('branches/create/', views.create_branch, name='create_branch'),
    path('branches/edit/<int:branch_id>/', views.edit_branch, name='edit_branch'),
    path('branches/delete/<int:branch_id>/', views.delete_branch, name='delete_branch'),
    
    # User Profile & Verification URLs
    path('profile/', views.profile_edit, name='profile_edit'),
    path('profile/verify-email/', views.verify_email, name='verify_email'),
    path('profile/resend-code/', views.resend_verification_code, name='resend_verification_code'),

    # Receptionist / Patient Management URLs
    path('reception/', views_receptionist.reception_dashboard, name='reception_dashboard'),
    path('reception/patient-status-updates/', views_receptionist.patient_status_updates, name='patient_status_updates'),
    path('reception/doctor-responses/', views_receptionist.doctor_responses, name='doctor_responses'),
    path('reception/optical-receipts/', views_receptionist.optical_receipt_list, name='optical_receipt_list'),
    path('reception/optical-receipt/walk-in/', views_receptionist.optical_receipt_walkin, name='optical_receipt_walkin'),
    path('reception/optical-receipt/<int:patient_id>/', views_receptionist.optical_receipt, name='optical_receipt'),
    path('patients/', views_receptionist.patient_list, name='patient_list'),
    path('patients/register/', views_receptionist.patient_register, name='patient_register'),
    path('patients/lookup/', views_receptionist.patient_lookup, name='patient_lookup'),
    path('patients/<int:patient_id>/paid/', views_receptionist.mark_as_paid, name='mark_as_paid'),
    path('patients/<int:patient_id>/entered/', views_receptionist.mark_as_entered, name='mark_as_entered'),
    
    # Prescription & Doctor URLs
    path('doctor/search-patients/', views_doctor.doctor_patient_search, name='doctor_patient_search'),
    path('doctor/call-patient/<int:patient_id>/', views_doctor.call_patient, name='call_patient'),
    path('doctor/prescription/<int:patient_id>/', views_doctor.write_prescription, name='write_prescription'),
    path('prescription/card/<int:patient_id>/', views_doctor.view_staff_prescription, name='view_staff_prescription'),

    # Daily Expenses
    path('reception/expenses/', views_receptionist.daily_expenses, name='daily_expenses'),
    path('reception/expenses/<int:expense_id>/delete/', views_receptionist.delete_expense, name='delete_expense'),

    # Income Statement & Patient Privacy Security
    path('reception/income-statement/', views_receptionist.income_statement, name='income_statement'),
    path('reception/secure-customer-data/', views_receptionist.secure_customer_data, name='secure_customer_data'),
    
    # Admin Data Views (All Branches Access)
    path('branch-admin/patients/', views_admin.admin_patient_list, name='admin_patient_list'),
    path('branch-admin/prescriptions/', views_admin.admin_prescriptions, name='admin_prescriptions'),
    path('branch-admin/optical-receipts/', views_admin.admin_optical_receipts, name='admin_optical_receipts'),
    path('branch-admin/expenses/', views_admin.admin_daily_expenses, name='admin_daily_expenses'),
    path('branch-admin/income-statement/', views_admin.admin_income_statement, name='admin_income_statement'),
    path('branch-admin/secure-customer-data/', views_admin.admin_secure_customer_data, name='admin_secure_customer_data'),
    path('branch-admin/exchange-rate/', views_admin.exchange_rate_management, name='exchange_rate_management'),
    path('branch-admin/export-data/', views_admin.export_all_data, name='export_all_data'),
    path('branch-admin/import-data/', views_admin.import_all_data, name='import_all_data'),
]
