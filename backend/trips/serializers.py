from rest_framework import serializers
import math
from django.utils import timezone

class AwareDateTimeField(serializers.DateTimeField):
    def enforce_timezone(self,value):
        if timezone.is_naive(value):
            raise serializers.ValidationError("Departure time must include timezone offset.")
        
        return super().enforce_timezone(value)


class TripPlanSerializer(serializers.Serializer):
    
    origin = serializers.CharField()
    destination = serializers.CharField()
    load_lbs = serializers.FloatField()
    interval_miles = serializers.ChoiceField(
        choices=[10,25,50],
        default=25
    )
    departure_time = AwareDateTimeField(
        required=False,
        allow_null=True,
        default=None
    )

    def validate(self, attrs):

        if math.isfinite(attrs['load_lbs']) == False:
            raise serializers.ValidationError("Load value must be finite")
        if attrs['load_lbs'] <= 0:
            raise serializers.ValidationError("Load value must be greater than Zero")

        return attrs

    def validate_departure_time(self,value):
        if value is None:
            return None
        if value < timezone.now():
            raise serializers.ValidationError("Departure time should be either Future of Current.")

        return value
