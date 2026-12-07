from django.conf.urls import include, url
from django.contrib import admin
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    url(r"^admin/", admin.site.urls),
    url(r"^api/schema/$", SpectacularAPIView.as_view(), name="schema"),
    url(r"^api/docs/$", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    url(r"^swagger/$", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui-alias"),
    url(r"^api/", include("library.urls")),
]
