from django.contrib import admin
from django.urls import path, include, re_path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from uploader.router import router as uploader_router
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve
from django.http import JsonResponse


def health_check(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("health/", health_check),
    # Admin
    path('admin/', admin.site.urls),
    # API
    path('api/<str:version>/', include('loja.urls')),
    # Autenticação
    path('api/<str:version>/auth/login/', TokenObtainPairView.as_view()),
    path('api/<str:version>/auth/refresh/', TokenRefreshView.as_view()),
    # Upload
    path('api/media/', include(uploader_router.urls)),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]
