from django.contrib import admin
from django.urls import path, include
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from uploader.router import router as uploader_router
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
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

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
