from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.viewsets import ModelViewSet
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.filters import OrderingFilter
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework import status

from loja.serializers.produto import ProdutoAnaliseSerializer, ProdutoReadSerializer, ProdutoWriteSerializer
from loja.services.ai_service import AnaliseProdutoError, ConfiguracaoIAError
from loja.services.produto_service import ProdutoService
from loja.filters.ProdutoFilter import ProdutoFilter

class ProdutoViewSet(ModelViewSet):
    def get_queryset(self):
        return ProdutoService.produtos_visiveis(self.request.user)
    # Serializer
    def get_serializer_class(self): # Definir qual serializer usar
        if self.action == "analisar_imagem":
            return ProdutoAnaliseSerializer
        if self.action in ["list", "retrieve"]:
            return ProdutoReadSerializer # Se o método http direcionar para leitura do produto
        return ProdutoWriteSerializer # Se o método http direcionar para alguma alteração no produto
    # Permissão
    def get_permissions(self):
        if self.action in ["list", "retrieve"]:
            return [AllowAny()]
        return [IsAdminUser()]
    # Filtros
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_class = ProdutoFilter
    ordering_fields = ["preco", "criado_em", "nome", "marca"] # Parâmetros pelo que se pode ordenar
    def perform_create(self, serializer):
        serializer.save(usuario=self.request.user)

    @action(detail=False, methods=["post"], url_path="analisar-imagem")
    def analisar_imagem(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            sugestao = ProdutoService.sugerir_produto(serializer.validated_data["imagem"])
        except ConfiguracaoIAError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except AnaliseProdutoError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        except ValueError as exc:
            raise ValidationError({"imagem": str(exc)}) from exc
        return Response(sugestao)
    # Deletar
    def perform_destroy(self, instance):
        ProdutoService.desativar_produto(instance)
