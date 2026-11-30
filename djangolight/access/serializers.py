from rest_framework import serializers


class EntryCheckRequestSerializer(serializers.Serializer):
    # the turnstile sends only the ticket number; the server decides the match (ADR 0008)
    ticket_number = serializers.CharField(max_length=40)


class EntryCheckResponseSerializer(serializers.Serializer):
    result = serializers.CharField()
    reason = serializers.CharField()
