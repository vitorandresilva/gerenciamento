import json
import tempfile
import uuid
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

import httpx2
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from google import genai
from google.genai import errors, types
from PIL import Image as PillowImage
from rest_framework.test import APITestCase

from loja.models.marca import Marca
from loja.models.produto import Produto
from loja.services.ai_service import ProdutoIdentificado, analisar_produto
from uploader.models import Image


@override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="test-model")
class CadastroPorImagemTests(APITestCase):
    upload_url = "/api/media/images/"
    analise_url = "/api/v1/produtos/analisar-imagem/"
    produtos_url = "/api/v1/produtos/"

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.vendedor = User.objects.create_user(username="vendedor", is_staff=True)
        cls.outro_vendedor = User.objects.create_user(username="outro", is_staff=True)
        cls.usuario = User.objects.create_user(username="usuario")
        cls.marca = Marca.objects.create(nome="Marca Teste")

    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.client.force_authenticate(self.vendedor)

        imagem = BytesIO()
        PillowImage.new("RGB", (8, 8), "red").save(imagem, format="PNG")
        self.imagem_bytes = imagem.getvalue()
        upload = self.client.post(self.upload_url, {
            "file": SimpleUploadedFile("foto.png", self.imagem_bytes, content_type="image/png"),
        }, format="multipart")
        self.assertEqual(upload.status_code, 201, upload.data)
        self.chave = upload.data["attachment_key"]

        client_patch = patch("loja.services.ai_service.genai.Client")
        self.client_factory = client_patch.start()
        self.addCleanup(client_patch.stop)
        self.gemini = self.client_factory.return_value.__enter__.return_value
        self.dados_ia = {
            "nome": "Produto Teste", "marca": "marca teste", "tipo": "Bebida",
            "capacidade": 500, "preco": 12.9,
        }
        self.resposta_ia(self.dados_ia)

    def resposta_ia(self, dados):
        self.gemini.models.generate_content.return_value = SimpleNamespace(text=json.dumps(dados))

    def analisar(self, chave=None):
        imagem = self.chave if chave is None else chave
        return self.client.post(self.analise_url, {"imagem": imagem}, format="json")

    def cadastro(self, **alteracoes):
        dados = {
            "nome": "Produto confirmado", "marca": self.marca.pk, "tipo": "Bebida",
            "capacidade": 500, "preco": "15.90", "quantidade": 3, "imagem": self.chave,
        }
        dados.update(alteracoes)
        return self.client.post(self.produtos_url, dados, format="json")

    def test_upload_analise_revisao_e_confirmacao(self):
        imagem = Image.objects.get(attachment_key=self.chave)
        self.assertEqual(imagem.uploaded_by, self.vendedor)
        resposta = self.analisar()
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertEqual(resposta.data, {
            "nome": "Produto Teste", "marca": self.marca.pk, "nome_marca": "marca teste",
            "tipo": "Bebida", "capacidade": 500, "preco": "12.90",
            "quantidade": None, "imagem": str(self.chave),
        })
        self.assertFalse(Produto.objects.exists())
        self.assertEqual(Marca.objects.count(), 1)
        argumentos = self.gemini.models.generate_content.call_args.kwargs
        self.assertEqual(argumentos["model"], "test-model")
        self.assertEqual(argumentos["contents"][1].inline_data.data, self.imagem_bytes)
        self.assertEqual(argumentos["contents"][1].inline_data.mime_type, "image/png")
        self.assertIs(argumentos["config"].response_schema, ProdutoIdentificado)
        self.client_factory.return_value.__exit__.assert_called_once()

        # O frontend revisa as sugestões antes de confirmar no endpoint existente.
        dados = dict(resposta.data, nome="Nome revisado", preco="15.90", quantidade=3)
        confirmado = self.client.post(self.produtos_url, dados, format="json")
        self.assertEqual(confirmado.status_code, 201, confirmado.data)
        produto = Produto.objects.get()
        self.assertEqual(produto.nome, "Nome revisado")
        self.assertEqual(produto.preco, Decimal("15.90"))
        self.assertEqual(produto.valor_total, Decimal("47.70"))
        self.assertEqual(produto.usuario, self.vendedor)
        self.assertEqual(produto.imagem, imagem)
        self.client.force_authenticate(user=None)
        leitura = self.client.get(f"{self.produtos_url}{produto.pk}/")
        self.assertEqual(leitura.status_code, 200)
        self.assertEqual(leitura.data["imagem"]["url"], imagem.url)
        self.assertNotIn("attachment_key", leitura.data["imagem"])

    def test_jpeg_da_camera_e_webp_sao_analisados_com_mime_correto(self):
        for formato, mime_type in (("JPEG", "image/jpeg"), ("WEBP", "image/webp")):
            with self.subTest(formato=formato):
                foto = BytesIO()
                PillowImage.new("RGB", (8, 8), "blue").save(foto, format=formato)
                conteudo = foto.getvalue()
                upload = self.client.post(self.upload_url, {
                    "file": SimpleUploadedFile("foto.jpg", conteudo, content_type="image/jpeg"),
                }, format="multipart")
                self.assertEqual(upload.status_code, 201, upload.data)
                resposta = self.analisar(chave=upload.data["attachment_key"])
                self.assertEqual(resposta.status_code, 200, resposta.data)
                parte = self.gemini.models.generate_content.call_args.kwargs["contents"][1]
                self.assertEqual(parte.inline_data.mime_type, mime_type)
                self.assertEqual(parte.inline_data.data, conteudo)
                self.assertFalse(Produto.objects.exists())

    def test_campos_desconhecidos_ficam_nulos(self):
        self.resposta_ia({})
        resposta = self.analisar()
        self.assertEqual(resposta.status_code, 200)
        for campo in ("nome", "marca", "nome_marca", "tipo", "capacidade", "preco", "quantidade"):
            self.assertIsNone(resposta.data[campo])
        self.assertFalse(Produto.objects.exists())

    def test_marcas_novas_inativas_ou_ambiguas_nao_sao_associadas(self):
        Marca.objects.create(nome="Inativa", ativo=False)
        Marca.objects.create(nome="Duplicada")
        Marca.objects.create(nome="Duplicada")
        for nome in ("Desconhecida", "Inativa", "Duplicada"):
            with self.subTest(marca=nome):
                self.resposta_ia(dict(self.dados_ia, marca=nome))
                resposta = self.analisar()
                self.assertEqual(resposta.status_code, 200)
                self.assertIsNone(resposta.data["marca"])
                self.assertEqual(resposta.data["nome_marca"], nome)
        self.assertEqual(Marca.objects.count(), 4)
        self.assertFalse(Produto.objects.exists())

    def test_chaves_invalidas_inexistentes_publicas_e_ids_sao_rejeitados(self):
        imagem = Image.objects.get(attachment_key=self.chave)
        for chave in ("invalida", str(uuid.uuid4()), str(imagem.public_id), imagem.pk, {}, []):
            with self.subTest(chave=chave):
                self.assertEqual(self.analisar(chave=chave).status_code, 400)
                self.assertEqual(self.cadastro(imagem=chave).status_code, 400)
        for dados in ({}, {"imagem": None}):
            self.assertEqual(self.client.post(self.analise_url, dados, format="json").status_code, 400)
        self.gemini.models.generate_content.assert_not_called()

    def test_nao_permite_imagens_de_outros_vendedores(self):
        self.client.force_authenticate(self.outro_vendedor)
        self.assertEqual(self.client.get(self.upload_url).data, [])
        self.assertEqual(self.analisar().status_code, 400)
        self.assertEqual(self.cadastro().status_code, 400)
        self.gemini.models.generate_content.assert_not_called()

    def test_imagens_legadas_sem_dono_nao_sao_assumidas(self):
        Image.objects.update(uploaded_by=None)
        self.assertEqual(self.client.get(self.upload_url).data, [])
        self.assertEqual(self.analisar().status_code, 400)
        self.assertEqual(self.cadastro().status_code, 400)

    def test_preserva_permissoes_de_cadastro_para_upload_e_analise(self):
        for usuario, esperado in ((None, 401), (self.usuario, 403)):
            with self.subTest(usuario=usuario):
                self.client.force_authenticate(usuario)
                self.assertEqual(self.analisar().status_code, esperado)
                self.assertEqual(self.client.get(self.upload_url).status_code, esperado)
                self.assertEqual(self.client.post(self.upload_url, {}, format="multipart").status_code, esperado)
                self.assertEqual(self.cadastro().status_code, esperado)
        self.gemini.models.generate_content.assert_not_called()

    def test_configuracao_ausente_retorna_503(self):
        for configuracao in ({"GEMINI_API_KEY": ""}, {"GEMINI_MODEL": ""}):
            with self.subTest(configuracao=configuracao), override_settings(**configuracao):
                self.assertEqual(self.analisar().status_code, 503)
        self.client_factory.assert_not_called()

    def test_erros_do_gemini_sao_tratados_sem_expor_detalhes(self):
        for erro in (errors.ClientError(429, {"error": {"message": "detalhe privado"}}),
                     httpx2.ReadTimeout("detalhe privado")):
            with self.subTest(erro=erro):
                self.gemini.models.generate_content.side_effect = erro
                resposta = self.analisar()
                self.assertEqual(resposta.status_code, 502)
                self.assertNotIn("detalhe privado", str(resposta.data))
        self.assertFalse(Produto.objects.exists())

    def test_respostas_vazias_invalidas_ou_fora_dos_limites_retornam_502(self):
        for texto in (None, "", "sem JSON", "[]", '{"nome": "X"}',
                      '{"preco": -1}', '{"preco": "NaN"}', '{"capacidade": 1.5}',
                      json.dumps({"nome": "a" * 101})):
            with self.subTest(texto=texto):
                self.gemini.models.generate_content.return_value = SimpleNamespace(text=texto)
                self.assertEqual(self.analisar().status_code, 502)
        self.assertFalse(Produto.objects.exists())

    def test_arquivo_ausente_invalido_ou_grande_nao_e_enviado_a_ia(self):
        with override_settings(IMAGE_UPLOAD_MAX_SIZE=1):
            self.assertEqual(self.analisar().status_code, 400)
        imagem = Image.objects.get(attachment_key=self.chave)
        with imagem.file.open("wb") as arquivo:
            arquivo.write(b"nao e imagem")
        self.assertEqual(self.analisar().status_code, 400)
        imagem.file.storage.delete(imagem.file.name)
        self.assertEqual(self.analisar().status_code, 400)
        self.gemini.models.generate_content.assert_not_called()

    def test_cadastro_manual_sem_imagem_continua_funcionando(self):
        resposta = self.cadastro(imagem=None)
        self.assertEqual(resposta.status_code, 201, resposta.data)
        self.assertIsNone(Produto.objects.get().imagem)
        dados = {"nome": "Outro produto", "marca": self.marca.pk, "preco": "10.00", "quantidade": 1}
        resposta = self.client.post(self.produtos_url, dados, format="json")
        self.assertEqual(resposta.status_code, 201, resposta.data)

    def test_validacoes_originais_continuam_no_cadastro(self):
        for dados in ({"nome": "X"}, {"preco": "0.00"}, {"preco": "-1.00"}, {"quantidade": -1}):
            with self.subTest(dados=dados):
                self.assertEqual(self.cadastro(**dados).status_code, 400)
        self.assertFalse(Produto.objects.exists())

    def test_estoque_zero_e_exclusao_logica_continuam_funcionando(self):
        self.assertEqual(self.cadastro(quantidade=0).status_code, 201)
        produto = Produto.objects.get()
        self.assertFalse(produto.ativo)
        produto.quantidade = 2
        produto.ativo = True
        produto.save()
        resposta = self.client.delete(f"{self.produtos_url}{produto.pk}/")
        self.assertEqual(resposta.status_code, 204)
        produto.refresh_from_db()
        self.assertFalse(produto.ativo)
        self.assertIsNotNone(produto.imagem)

    def test_imagem_pode_ser_anexada_e_removida_na_edicao(self):
        self.assertEqual(self.cadastro(imagem=None).status_code, 201)
        produto = Produto.objects.get()
        url = f"{self.produtos_url}{produto.pk}/"
        self.assertEqual(self.client.patch(url, {"imagem": self.chave}, format="json").status_code, 200)
        produto.refresh_from_db()
        self.assertEqual(str(produto.imagem.attachment_key), str(self.chave))
        self.assertEqual(self.client.patch(url, {"imagem": None}, format="json").status_code, 200)
        produto.refresh_from_db()
        self.assertIsNone(produto.imagem)


@override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="test-model")
class GeminiSDKTests(SimpleTestCase):
    def test_sdk_serializa_schema_e_imagem_sem_acesso_a_rede(self):
        chamadas = []

        def responder(request):
            chamadas.append(json.loads(request.content))
            return httpx2.Response(200, json={
                "candidates": [{"content": {"role": "model", "parts": [{
                    "text": json.dumps({"nome": "Produto Teste", "preco": 12.9}),
                }]}, "finishReason": "STOP"}],
            })

        with genai.Client(api_key="test-key", http_options=types.HttpOptions(
            client_args={"transport": httpx2.MockTransport(responder)},
        )) as client:
            with patch("loja.services.ai_service.genai.Client", return_value=client):
                dados = analisar_produto(b"imagem", "image/png")
        self.assertEqual(dados["nome"], "Produto Teste")
        self.assertEqual(len(chamadas), 1)
        configuracao = chamadas[0]["generationConfig"]
        self.assertEqual(configuracao["responseMimeType"], "application/json")
        self.assertIn("nome", configuracao["responseSchema"]["properties"])
