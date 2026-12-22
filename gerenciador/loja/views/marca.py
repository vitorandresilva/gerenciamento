from rest_framework.viewsets import ModelViewSet
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.exceptions import ValidationError
from loja.models.marca import Marca
from loja.serializers.marca import MarcaReadSerializer, MarcaWriteSerializer
from loja.services.marca_service import desativar_marca

class MarcaViewSet(ModelViewSet):
    queryset = Marca.objects.filter(ativo=True)

    def get_permissions(self):
        if self.action in ["list", "retrieve"]:
            return [AllowAny()]
        return [IsAdminUser()]

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return MarcaReadSerializer
        return MarcaWriteSerializer
    def perform_destroy(self, instance):
        try:
            desativar_marca(instance)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc