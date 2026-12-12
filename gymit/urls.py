from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('gym.urls')),
    path('users/', include('users.urls')),
]
