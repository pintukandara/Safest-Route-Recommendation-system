from django.urls import path

from .views import plan_trip_view


app_name = "trips"

urlpatterns = [
    path("plan/", plan_trip_view, name="plan"),
]
