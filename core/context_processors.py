"""Values made available to every template.
"""
from django.conf import settings


def admin_phones(request):


    """Expose ADMIN_PHONES to templates."""
    return {
        "ADMIN_PHONES": getattr(settings, "ADMIN_PHONES", [])
    }
