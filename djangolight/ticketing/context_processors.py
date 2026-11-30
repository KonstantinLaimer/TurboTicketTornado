def sales_channel(request):
    """Exposes the URL namespace of the current Sales Channel (web, app, kiosk, box_office) to the templates."""
    match = getattr(request, "resolver_match", None)
    namespace = match.namespace if match else ""
    return {"channel_ns": namespace if namespace in ("web", "app", "kiosk", "box_office") else "web"}
