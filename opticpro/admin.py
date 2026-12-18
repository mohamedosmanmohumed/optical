from django.contrib import admin
from .models import SystemConfiguration, UserProfile, Branch, Patient, Prescription, OpticalReceipt

@admin.register(SystemConfiguration)
class SystemConfigurationAdmin(admin.ModelAdmin):
    list_display = ['brand_name', 'gmail_sender', 'currency_symbol', 'usd_to_slsh_rate', 'updated_at']
    fieldsets = (
        ('Brand Information', {
            'fields': ('brand_name', 'brand_logo', 'location', 'address', 'phone', 'email', 'currency_symbol', 'usd_to_slsh_rate')
        }),
        ('Email Configuration', {
            'fields': ('gmail_sender', 'gmail_app_password'),
            'description': 'Configure Gmail SMTP app credentials for email verification'
        }),
    )

@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ['name', 'location', 'phone', 'is_active', 'created_at']
    list_filter = ['is_active', 'created_at']
    search_fields = ['name', 'location']

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ['user', 'role', 'branch', 'works_all_branches', 'phone', 'is_active', 'hire_date']
    list_filter = ['role', 'branch', 'works_all_branches', 'is_active', 'hire_date']
    search_fields = ['user__first_name', 'user__last_name', 'user__email', 'phone']

@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ['fullname', 'phone', 'age', 'queue_number', 'branch', 'paid_status', 'entered_status', 'date']
    list_filter = ['paid_status', 'entered_status', 'branch', 'date']
    search_fields = ['fullname', 'phone']

@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = ['patient', 'doctor', 'created_at', 'updated_at']
    search_fields = ['patient__fullname', 'doctor__username']

@admin.register(OpticalReceipt)
class OpticalReceiptAdmin(admin.ModelAdmin):
    list_display = ['receipt_number', 'patient', 'total_price', 'amount_paid', 'balance_due', 'exchange_rate', 'exchange_rate_locked', 'salesperson_name', 'created_at']
    search_fields = ['receipt_number', 'patient__fullname', 'salesperson_name']
