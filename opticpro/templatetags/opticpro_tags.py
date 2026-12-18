from django import template

register = template.Library()

@register.filter
def multiply(value, arg):
    """Multiply value by arg"""
    try:
        if value is None or arg is None:
            return 0.0
        # Convert to float and multiply
        result = float(value) * float(arg)
        return round(result, 2)
    except (ValueError, TypeError):
        return 0.0

@register.filter
def get_slsh_amount(receipt, amount):
    """Convert USD amount to SLSH using the receipt's stored exchange rate"""
    if receipt is None or amount is None:
        return 0.0
    return receipt.get_slsh_amount(amount)


@register.filter
def slsh_format(value):
    """Format a number with thousands separators for SLSH display."""
    try:
        return f"{float(value):,.2f}"
    except (ValueError, TypeError):
        return "0.00"