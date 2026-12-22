from django.urls import path
from routing.views import health, assess_risk, plan_route

urlpatterns = [path('api/health', health), path('api/risk', assess_risk), path('api/plan', plan_route)]
