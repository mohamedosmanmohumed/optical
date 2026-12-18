from decimal import Decimal

from django.db import models
from django.contrib.auth.models import User

class SystemConfiguration(models.Model):
    brand_name = models.CharField(max_length=100, default="Dr. Bile ClinicOS")
    brand_logo = models.ImageField(upload_to='logos/', blank=True, null=True)
    location = models.CharField(max_length=200, blank=True)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True, null=True, help_text="Public brand contact email shown on prescriptions")
    gmail_sender = models.EmailField(blank=True, null=True, help_text="Gmail address used to send verification emails")
    gmail_app_password = models.CharField(max_length=100, blank=True, null=True, help_text="16-character App Password generated in Google Account")
    currency_symbol = models.CharField(max_length=10, default="$")
    usd_to_slsh_rate = models.DecimalField(max_digits=10, decimal_places=2, default=1.0, help_text="Exchange rate: 1 USD = X SLSH")
    notification_sound = models.FileField(upload_to='sounds/', blank=True, null=True, help_text="Sound file played when doctor calls a patient (MP3, WAV, OGG)")
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def current_usd_to_slsh_rate(cls):
        config = cls.objects.first()
        if config and config.usd_to_slsh_rate and config.usd_to_slsh_rate > 0:
            return config.usd_to_slsh_rate
        return Decimal('1.00')

    def __str__(self):
        return f"Configuration ({self.brand_name})"

    class Meta:
        verbose_name = "System Configuration"
        verbose_name_plural = "System Configurations"

class Branch(models.Model):
    name = models.CharField(max_length=100)
    location = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "Branch"
        verbose_name_plural = "Branches"
        ordering = ['name']

class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('developer', 'Developer (Full Control)'),
        ('admin', 'Admin (Owner)'),
        ('doctor', 'Doctor'),
        ('cashier', 'Cashier / Receptionist'),
        ('technician', 'Lab Technician'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='user_profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='cashier')
    branch = models.ForeignKey(Branch, on_delete=models.SET_NULL, null=True, blank=True, related_name='staff')
    works_all_branches = models.BooleanField(default=False, help_text="If true, this user can work at all branches")
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    pending_email = models.EmailField(blank=True, null=True)
    email_verification_code = models.CharField(max_length=6, blank=True, null=True)
    is_email_verified = models.BooleanField(default=False)
    password_reset_code = models.CharField(max_length=6, blank=True, null=True)
    password_reset_expires = models.DateTimeField(blank=True, null=True)
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    hire_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    @property
    def is_profile_complete(self):
        return bool(self.user.email and self.phone and self.is_email_verified)

    def __str__(self):
        branch_info = f" - {self.branch.name}" if self.branch else ""
        all_branches_info = " (All Branches)" if self.works_all_branches else ""
        return f"{self.user.get_full_name()} - {self.get_role_display()}{branch_info}{all_branches_info}"
    
    class Meta:
        verbose_name = "User Profile"
        verbose_name_plural = "User Profiles"

class Patient(models.Model):
    PAID_CHOICES = [
        ('not_paid', 'Not Paid'),
        ('paid', 'Paid'),
    ]
    ENTERED_CHOICES = [
        ('waiting', 'Waiting'),
        ('entered', 'Entered'),
    ]
    
    GENDER_CHOICES = [
        ('male', 'Male'),
        ('female', 'Female'),
    ]

    fullname = models.CharField(max_length=200)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True, null=True, help_text="Optional patient email for secure OTP prescription lookup")
    otp_code = models.CharField(max_length=6, blank=True, null=True)
    otp_expires = models.DateTimeField(blank=True, null=True)
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, default='male')
    age = models.PositiveIntegerField(null=True, blank=True)
    address = models.CharField(max_length=255, blank=True, default='Hargeisa', verbose_name="Location / Address")
    branch = models.ForeignKey(Branch, on_delete=models.SET_NULL, null=True, blank=True, related_name='patients')
    paid_status = models.CharField(max_length=20, choices=PAID_CHOICES, default='not_paid')
    entered_status = models.CharField(max_length=20, choices=ENTERED_CHOICES, default='waiting')
    queue_number = models.PositiveIntegerField(null=True, blank=True)
    is_walkin = models.BooleanField(default=False, help_text="Walk-in customers don't need queue tickets")
    date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['date', 'queue_number']

    @classmethod
    def get_next_queue_number(cls, date, branch=None):
        queryset = cls.objects.filter(date=date, is_walkin=False)  # Exclude walk-ins from queue numbering
        if branch:
            queryset = queryset.filter(branch=branch)
        last_patient = queryset.order_by('-queue_number').first()
        return (last_patient.queue_number + 1) if last_patient else 1

    def __str__(self):
        return f"{self.fullname} - Queue #{self.queue_number}"

class Prescription(models.Model):
    patient = models.OneToOneField(Patient, on_delete=models.CASCADE, related_name='prescription')
    doctor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='prescriptions')

    # Visual Acuity
    od_vasc = models.CharField(max_length=50, blank=True, verbose_name="OD VASC")
    od_vacc = models.CharField(max_length=50, blank=True, verbose_name="OD VACC")
    od_vaph = models.CharField(max_length=50, blank=True, verbose_name="OD VAPH")
    
    os_vasc = models.CharField(max_length=50, blank=True, verbose_name="OS VASC")
    os_vacc = models.CharField(max_length=50, blank=True, verbose_name="OS VACC")
    os_vaph = models.CharField(max_length=50, blank=True, verbose_name="OS VAPH")

    # Auto Refract Meter readings
    od_auto_refract = models.CharField(max_length=100, blank=True, verbose_name="OD Auto Refract")
    os_auto_refract = models.CharField(max_length=100, blank=True, verbose_name="OS Auto Refract")

    # Previous Refraction Prescription (before final refraction)
    # Previous Distance Vision (D.V) - Right Eye (OD)
    prev_od_dv_sph = models.CharField(max_length=20, blank=True, verbose_name="Previous OD DV SPH")
    prev_od_dv_cyl = models.CharField(max_length=20, blank=True, verbose_name="Previous OD DV CYL")
    prev_od_dv_axis = models.CharField(max_length=20, blank=True, verbose_name="Previous OD DV AXIS")
    prev_od_dv_va = models.CharField(max_length=20, blank=True, verbose_name="Previous OD DV VA")

    # Previous Distance Vision (D.V) - Left Eye (OS)
    prev_os_dv_sph = models.CharField(max_length=20, blank=True, verbose_name="Previous OS DV SPH")
    prev_os_dv_cyl = models.CharField(max_length=20, blank=True, verbose_name="Previous OS DV CYL")
    prev_os_dv_axis = models.CharField(max_length=20, blank=True, verbose_name="Previous OS DV AXIS")
    prev_os_dv_va = models.CharField(max_length=20, blank=True, verbose_name="Previous OS DV VA")

    # Previous Near Vision (N.V) - Right Eye (OD)
    prev_od_nv_sph = models.CharField(max_length=20, blank=True, verbose_name="Previous OD NV SPH")
    prev_od_nv_cyl = models.CharField(max_length=20, blank=True, verbose_name="Previous OD NV CYL")
    prev_od_nv_axis = models.CharField(max_length=20, blank=True, verbose_name="Previous OD NV AXIS")
    prev_od_nv_va = models.CharField(max_length=20, blank=True, verbose_name="Previous OD NV VA")

    # Previous Near Vision (N.V) - Left Eye (OS)
    prev_os_nv_sph = models.CharField(max_length=20, blank=True, verbose_name="Previous OS NV SPH")
    prev_os_nv_cyl = models.CharField(max_length=20, blank=True, verbose_name="Previous OS NV CYL")
    prev_os_nv_axis = models.CharField(max_length=20, blank=True, verbose_name="Previous OS NV AXIS")
    prev_os_nv_va = models.CharField(max_length=20, blank=True, verbose_name="Previous OS NV VA")

    # Distance Vision (D.V) - Right Eye (OD / Re)
    od_dv_sph = models.CharField(max_length=20, blank=True)
    od_dv_cyl = models.CharField(max_length=20, blank=True)
    od_dv_axis = models.CharField(max_length=20, blank=True)
    od_dv_va = models.CharField(max_length=20, blank=True)

    # Distance Vision (D.V) - Left Eye (OS / Le)
    os_dv_sph = models.CharField(max_length=20, blank=True)
    os_dv_cyl = models.CharField(max_length=20, blank=True)
    os_dv_axis = models.CharField(max_length=20, blank=True)
    os_dv_va = models.CharField(max_length=20, blank=True)

    # Near Vision (N.V) - Right Eye (OD / Re)
    od_nv_sph = models.CharField(max_length=20, blank=True)
    od_nv_cyl = models.CharField(max_length=20, blank=True)
    od_nv_axis = models.CharField(max_length=20, blank=True)
    od_nv_va = models.CharField(max_length=20, blank=True)

    # Near Vision (N.V) - Left Eye (OS / Le)
    os_nv_sph = models.CharField(max_length=20, blank=True)
    os_nv_cyl = models.CharField(max_length=20, blank=True)
    os_nv_axis = models.CharField(max_length=20, blank=True)
    os_nv_va = models.CharField(max_length=20, blank=True)

    # IPD & Add Power
    ipd_distance = models.CharField(max_length=20, blank=True, verbose_name="IPD Distance")
    ipd_near = models.CharField(max_length=20, blank=True, verbose_name="IPD Near")
    add_power = models.CharField(max_length=20, blank=True, verbose_name="ADD Power")

    # Lenses Advised (Checkboxes for Staff / Cashier / Lab)
    lens_distance = models.BooleanField(default=False)
    lens_near = models.BooleanField(default=False)
    lens_single = models.BooleanField(default=False)
    lens_progressive = models.BooleanField(default=False)
    lens_half_eye = models.BooleanField(default=False)
    lens_bifocal = models.BooleanField(default=False)
    lens_anti_reflection = models.BooleanField(default=False)
    lens_white = models.BooleanField(default=False)
    lens_high_index = models.BooleanField(default=False)
    lens_photochromic = models.BooleanField(default=False)
    lens_contact_lenses = models.BooleanField(default=False)
    lens_blue_cut = models.BooleanField(default=False)

    # Doctor Clinical Notes / Remarks
    clinical_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def _any_filled(self, *names):
        return any((getattr(self, name) or '').strip() for name in names)

    @property
    def has_visual_acuity(self):
        return self._any_filled('od_vasc', 'od_vacc', 'od_vaph', 'os_vasc', 'os_vacc', 'os_vaph')

    @property
    def has_auto_refract(self):
        return self._any_filled('od_auto_refract', 'os_auto_refract')

    @property
    def has_previous_refraction(self):
        return self._any_filled(
            'prev_od_dv_sph', 'prev_od_dv_cyl', 'prev_od_dv_axis', 'prev_od_dv_va',
            'prev_os_dv_sph', 'prev_os_dv_cyl', 'prev_os_dv_axis', 'prev_os_dv_va',
            'prev_od_nv_sph', 'prev_od_nv_cyl', 'prev_od_nv_axis', 'prev_od_nv_va',
            'prev_os_nv_sph', 'prev_os_nv_cyl', 'prev_os_nv_axis', 'prev_os_nv_va',
        )

    def __str__(self):
        return f"Prescription for {self.patient.fullname} - Doctor: {self.doctor.username if self.doctor else 'Unassigned'}"

class OpticalReceipt(models.Model):
    patient = models.OneToOneField(Patient, on_delete=models.CASCADE, related_name='optical_receipt')
    prescription = models.ForeignKey(Prescription, on_delete=models.CASCADE, related_name='receipts', null=True, blank=True)
    receipt_number = models.CharField(max_length=50, blank=True)
    
    # Financial fields
    item_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="Qimaha Shayga (Item Price)")
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="Qimaha lagaga iibiyay")
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="Inta uBixiyay")
    balance_due = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="Baaqiga Hadhay")
    exchange_rate = models.DecimalField(max_digits=10, decimal_places=2, default=1.0, help_text="USD to SLSH exchange rate at time of receipt save")
    exchange_rate_locked = models.BooleanField(default=False, help_text="True after cashier save; later admin rate changes do not overwrite this receipt")
    
    # Delivery & Salesperson fields
    lens_type_summary = models.CharField(max_length=255, blank=True, verbose_name="Nooca Muraayada Loo samaynayo")
    ready_time = models.CharField(max_length=100, blank=True, verbose_name="Wakhtiga Muraayadu Diyaar Noqonayso")
    customer_number = models.CharField(max_length=50, blank=True, verbose_name="Numberka Macmilka")
    salesperson_name = models.CharField(max_length=100, blank=True, verbose_name="Magaca Qofka iibiyay")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.receipt_number:
            last_rcpt = OpticalReceipt.objects.order_by('-id').first()
            next_num = (last_rcpt.id + 1000) if last_rcpt else 1001
            self.receipt_number = str(next_num)
        
        self.balance_due = max(0, float(self.total_price or 0) - float(self.amount_paid or 0))
        super().save(*args, **kwargs)

    def snapshot_exchange_rate_if_unlocked(self):
        """Lock the current admin USD→SLSH rate onto this receipt. Call only on cashier save."""
        if self.exchange_rate_locked:
            return
        self.exchange_rate = SystemConfiguration.current_usd_to_slsh_rate()
        self.exchange_rate_locked = True

    def get_display_exchange_rate(self):
        """Saved receipts use the locked rate; drafts use the live admin rate."""
        if self.exchange_rate_locked and self.exchange_rate and self.exchange_rate > 0:
            return self.exchange_rate
        return SystemConfiguration.current_usd_to_slsh_rate()

    def update_total_from_items(self):
        """Update total_price based on item_price + sum of receipt items"""
        service_total = sum(item.price for item in self.items.all())
        self.total_price = float(self.item_price or 0) + float(service_total or 0)
        self.balance_due = max(0, float(self.total_price or 0) - float(self.amount_paid or 0))
        self.save()

    def get_slsh_amount(self, amount_usd):
        """Convert USD amount to SLSH using the display (locked or live) exchange rate."""
        if not amount_usd:
            return 0.0
        rate = self.get_display_exchange_rate()
        if not rate:
            return 0.0
        return round(float(amount_usd) * float(rate), 2)

    def __str__(self):
        return f"Optical Receipt V. {self.receipt_number} - {self.patient.fullname}"

class ReceiptItem(models.Model):
    receipt = models.ForeignKey(OpticalReceipt, on_delete=models.CASCADE, related_name='items')
    service_name = models.CharField(max_length=255, verbose_name="Service/Item Name")
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="Price")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.service_name} - ${self.price}"

    class Meta:
        ordering = ['created_at']


class DailyExpense(models.Model):
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='expenses')
    name = models.CharField(max_length=255, verbose_name="Expense Name")
    amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Amount")
    date = models.DateField(verbose_name="Expense Date")
    recorded_by = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='expenses'
    )
    note = models.TextField(blank=True, verbose_name="Note (optional)")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-created_at']
        verbose_name = "Daily Expense"
        verbose_name_plural = "Daily Expenses"

    def __str__(self):
        return f"{self.name} — {self.amount} ({self.date}) [{self.branch.name}]"

