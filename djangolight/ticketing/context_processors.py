CHANNEL_LABELS = {
    "web": "Web",
    "app": "App",
    "kiosk": "Kiosk",
    "box_office": "Box office",
}


def sales_channel(request):
    """Exposes the URL namespace and label of the current Sales Channel to the templates.

    Pages outside a channel (login, turnstile, start page) fall back to the web channel.
    """
    match = getattr(request, "resolver_match", None)
    namespace = match.namespace if match else ""
    channel = namespace if namespace in CHANNEL_LABELS else "web"
    return {
        "channel_ns": channel,
        "channel_label": CHANNEL_LABELS[channel],
        "in_channel": namespace in CHANNEL_LABELS,
        "url_name": match.url_name if match else "",
    }
