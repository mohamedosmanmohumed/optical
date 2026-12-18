"""
ClinicOS shared utility helpers.
"""
import re
from django.db.models import Q
from django.core.mail import get_connection, EmailMessage
from django.conf import settings

LAST_EMAIL_ERROR = None


# ---------------------------------------------------------------------------
# Phone-number suffix matching
# ---------------------------------------------------------------------------
# Telecom prefixes (country codes, carrier codes) vary, but the last 7 digits
# of any local phone number are always unique. This helper strips all non-digit
# characters from the search query and matches stored phone numbers by their
# trailing digits, so searching "4008657", "634008657", or "252634008657" all
# find the record stored as "0634008657".

PHONE_SUFFIX_LENGTH = 7


def _is_phone_query(query: str) -> bool:
    """Return True if the query looks like (part of) a phone number."""
    digits = re.sub(r'\D', '', query)
    # Consider it a phone query if it has at least 5 consecutive digits
    return len(digits) >= 5


def phone_q(query: str, field: str = 'phone') -> Q:
    """
    Build a Django Q object that matches `field` against the last
    PHONE_SUFFIX_LENGTH digits of `query`.

    Usage (direct phone field):
        phone_q(query)                       →  Q(phone__endswith='4008657')

    Usage (related model):
        phone_q(query, 'patient__phone')     →  Q(patient__phone__endswith='...')
    """
    digits = re.sub(r'\D', '', query)
    suffix = digits[-PHONE_SUFFIX_LENGTH:] if len(digits) >= PHONE_SUFFIX_LENGTH else digits
    return Q(**{f'{field}__endswith': suffix})


def patient_search_q(query: str, name_field: str = 'fullname',
                     phone_field: str = 'phone') -> Q:
    """
    Return a combined Q for name OR phone search.
    Phone matching uses suffix logic; name matching uses icontains.
    """
    name_q = Q(**{f'{name_field}__icontains': query})
    if _is_phone_query(query):
        return name_q | phone_q(query, phone_field)
    return name_q


def send_app_email(to_email, subject, message):
    """
    Send email via SMTP. No extra pip package is required (uses Python smtplib).

    Tries the server configured in settings.py first (EMAIL_HOST, e.g. the cPanel
    mail server mail.drbile.com), then falls back to Gmail using the credentials
    from System Configuration (many hosts block outbound Gmail ports).
    Returns True on success, False on failure. LAST_EMAIL_ERROR has the reason.
    """
    global LAST_EMAIL_ERROR
    LAST_EMAIL_ERROR = None

    from .models import SystemConfiguration

    attempts = []

    host_user = (getattr(settings, 'EMAIL_HOST_USER', '') or '').strip()
    host_password = getattr(settings, 'EMAIL_HOST_PASSWORD', '') or ''
    if getattr(settings, 'EMAIL_HOST', '') and host_user and host_password:
        attempts.append({
            'host': settings.EMAIL_HOST,
            'port': getattr(settings, 'EMAIL_PORT', 465),
            'use_tls': getattr(settings, 'EMAIL_USE_TLS', False),
            'use_ssl': getattr(settings, 'EMAIL_USE_SSL', True),
            'user': host_user,
            'password': host_password,
        })

    config = SystemConfiguration.objects.first()
    gmail_sender = (config.gmail_sender or '').strip() if config else ''
    gmail_password = ''.join(((config.gmail_app_password or '') if config else '').split())
    if gmail_sender and gmail_password:
        attempts += [
            {'host': 'smtp.gmail.com', 'port': 587, 'use_tls': True, 'use_ssl': False,
             'user': gmail_sender, 'password': gmail_password},
            {'host': 'smtp.gmail.com', 'port': 465, 'use_tls': False, 'use_ssl': True,
             'user': gmail_sender, 'password': gmail_password},
        ]

    if not attempts:
        LAST_EMAIL_ERROR = (
            "No email credentials configured: settings.py has no EMAIL_HOST / "
            "EMAIL_HOST_USER / EMAIL_HOST_PASSWORD and System Configuration has no Gmail credentials."
        )
        print(f"ERROR: {LAST_EMAIL_ERROR}")
        return False

    errors = []

    for attempt in attempts:
        try:
            connection = get_connection(
                backend='django.core.mail.backends.smtp.EmailBackend',
                host=attempt['host'],
                port=attempt['port'],
                username=attempt['user'],
                password=attempt['password'],
                use_tls=attempt['use_tls'],
                use_ssl=attempt['use_ssl'],
                timeout=20,
                fail_silently=False,
            )
            email = EmailMessage(
                subject,
                message,
                attempt['user'],
                [to_email],
                connection=connection,
            )
            email.send()
            print(f"Email sent successfully to {to_email} via {attempt['host']}:{attempt['port']}")
            return True
        except Exception as e:
            errors.append(f"{attempt['host']}:{attempt['port']} -> {type(e).__name__}: {e}")
            print(f"Email sending failed on port {attempt['port']}: {type(e).__name__}: {e}")

    LAST_EMAIL_ERROR = " | ".join(errors)
    return False
