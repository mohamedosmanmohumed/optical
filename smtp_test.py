
import socket
import smtplib
import ssl
import os

SMTP_HOST = "mail.drbile.com"
SMTP_PORT = 465
EMAIL_USER = "info@drbile.com"

# Set this as an environment variable in cPanel.
EMAIL_PASSWORD = os.environ.get("EMAIL_PASSWORD", "")

print("=== SMTP Connection Test ===")
print(f"Server: {SMTP_HOST}")
print(f"Port: {SMTP_PORT}")
print("Encryption: SSL/TLS")
print("-" * 35)

# Test 1: DNS resolution
try:
    ip_address = socket.gethostbyname(SMTP_HOST)
    print(f"[PASS] DNS resolved: {ip_address}")
except Exception as e:
    print(f"[FAIL] DNS resolution: {type(e).__name__}: {e}")
    raise SystemExit(1)

# Test 2: TCP connection
try:
    with socket.create_connection(
        (SMTP_HOST, SMTP_PORT), timeout=10
    ):
        print("[PASS] TCP connection to port 465")
except Exception as e:
    print(f"[FAIL] TCP connection: {type(e).__name__}: {e}")
    raise SystemExit(1)

# Test 3: SSL and SMTP server response
try:
    context = ssl.create_default_context()

    with smtplib.SMTP_SSL(
        SMTP_HOST,
        SMTP_PORT,
        timeout=10,
        context=context
    ) as server:
        code, message = server.noop()
        print(f"[PASS] SSL connection and SMTP response: {code}")

        # Test 4: Authentication (optional)
        if not EMAIL_PASSWORD:
            print("[SKIP] Authentication: password not configured")
        else:
            try:
                server.login(EMAIL_USER, EMAIL_PASSWORD)
                print("[PASS] Email authentication successful")
            except smtplib.SMTPAuthenticationError:
                print("[FAIL] Authentication rejected. Check credentials.")
            except smtplib.SMTPException as e:
                print(f"[FAIL] SMTP authentication: {type(e).__name__}: {e}")

except Exception as e:
    print(f"[FAIL] SSL/SMTP test: {type(e).__name__}: {e}")

print("-" * 35)
print("Test finished. No email was sent.")