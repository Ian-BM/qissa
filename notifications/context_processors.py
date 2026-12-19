def unread_notifications(request):
    """Unread count for the bell icon in the header."""
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return {}
    return {"unread_notifications": user.notifications.filter(read_at__isnull=True).count()}
