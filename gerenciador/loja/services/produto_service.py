from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings

from loja.models.marca import Marca
from loja.models.produto import Produto
from loja.services.ai_service import analisar_produto
from uploader.helpers.files import CONTENT_TYPE_JPG, CONTENT_TYPE_PNG, get_content_type

class ProdutoService:
    @staticmethod
    def desativar_produto(produto: Produto):
        produto.ativo = False
        produto.save()

    @staticmethod
    def produtos_visiveis(user):
        qs = Produto.objects.ativos().select_related("marca", "imagem") # Buscar produtos e marcas com uma consulta somente
        if user.is_staff:
            return qs.filter(usuario=user)
        return qs

    @staticmethod
    def sugerir_produto(imagem):
        try:
            with imagem.file.open("rb") as arquivo:
                if arquivo.size > settings.IMAGE_UPLOAD_MAX_SIZE:
                    raise ValueError("A imagem excede o tamanho máximo permitido.")
                mime_type = get_content_type(arquivo)
                if mime_type not in [CONTENT_TYPE_JPG, CONTENT_TYPE_PNG]:
                    raise ValueError("Formato de imagem não suportado.")
                imagem_bytes = arquivo.read(settings.IMAGE_UPLOAD_MAX_SIZE + 1)
                if len(imagem_bytes) > settings.IMAGE_UPLOAD_MAX_SIZE:
                    raise ValueError("A imagem excede o tamanho máximo permitido.")
        except OSError as exc:
            raise ValueError("Não foi possível ler a imagem enviada.") from exc

        dados = analisar_produto(imagem_bytes, mime_type)
        nome_marca = dados.pop("marca")
        marcas = list(Marca.objects.filter(ativo=True, nome__iexact=nome_marca)[:2]) if nome_marca else []
        dados["marca"] = marcas[0].pk if len(marcas) == 1 else None
        dados["nome_marca"] = nome_marca
        if dados["preco"] is not None:
            preco = Decimal(str(dados["preco"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            dados["preco"] = str(preco) if preco > 0 else None
        dados["quantidade"] = None
        dados["imagem"] = str(imagem.attachment_key)
        return dados
