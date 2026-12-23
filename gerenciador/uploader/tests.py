import tempfile
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile, TemporaryUploadedFile
from django.test import override_settings
from PIL import Image as PillowImage
from rest_framework.test import APITestCase

from uploader.helpers.files import get_content_type
from uploader.models import Image


class ImageUploadTests(APITestCase):
    url = "/api/media/images/"

    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.vendedor = get_user_model().objects.create_user(username="vendedor", is_staff=True)
        self.client.force_authenticate(self.vendedor)

    def foto(self, formato="PNG"):
        foto = BytesIO()
        PillowImage.new("RGB", (8, 8), "blue").save(foto, format=formato)
        return foto.getvalue()

    def test_formatos_permitidos_sao_detectados_pelo_conteudo(self):
        for formato, extensao in (("PNG", ".png"), ("JPEG", ".jpg"), ("WEBP", ".webp")):
            with self.subTest(formato=formato):
                foto = SimpleUploadedFile("nome-errado.jpg", self.foto(formato), "text/plain")
                resposta = self.client.post(self.url, {"file": foto}, format="multipart")
                self.assertEqual(resposta.status_code, 201, resposta.data)
                imagem = Image.objects.get(attachment_key=resposta.data["attachment_key"])
                self.assertTrue(imagem.file.name.endswith(extensao))
                self.assertEqual(imagem.uploaded_by, self.vendedor)
                self.assertTrue(resposta.data["url"].startswith("/media/images/"))

    def test_arquivos_corrompidos_e_formatos_nao_permitidos_sao_rejeitados(self):
        for conteudo in (b"nao e uma imagem", b"RIFF\x00\x00\x00\x00WEBP", self.foto("GIF")):
            with self.subTest(conteudo=conteudo[:10]):
                resposta = self.client.post(self.url, {
                    "file": SimpleUploadedFile("foto.png", conteudo, "image/png"),
                }, format="multipart")
                self.assertEqual(resposta.status_code, 400)
        self.assertFalse(Image.objects.exists())

    @override_settings(IMAGE_UPLOAD_MAX_SIZE=1)
    def test_limite_de_tamanho_e_verificado_antes_de_salvar(self):
        resposta = self.client.post(self.url, {
            "file": SimpleUploadedFile("foto.png", self.foto(), "image/png"),
        }, format="multipart")
        self.assertEqual(resposta.status_code, 400)
        self.assertFalse(Image.objects.exists())

    @override_settings(FILE_UPLOAD_MAX_MEMORY_SIZE=1)
    def test_upload_temporario_em_disco_pode_ser_lido_depois(self):
        resposta = self.client.post(self.url, {
            "file": SimpleUploadedFile("foto.png", self.foto(), "image/png"),
        }, format="multipart")
        self.assertEqual(resposta.status_code, 201, resposta.data)
        imagem = Image.objects.get(attachment_key=resposta.data["attachment_key"])
        with imagem.file.open("rb") as arquivo:
            self.assertEqual(arquivo.read(), self.foto())

    def test_content_file_nao_precisa_de_content_type(self):
        imagem = Image.objects.create(
            uploaded_by=self.vendedor, file=ContentFile(self.foto(), name="foto.png"),
        )
        self.assertTrue(imagem.file.name.endswith(".png"))

    def test_deteccao_de_mime_preserva_posicao_do_arquivo(self):
        foto = BytesIO(self.foto())
        foto.seek(10)
        self.assertEqual(get_content_type(foto), "image/png")
        self.assertEqual(foto.tell(), 10)
        with TemporaryUploadedFile("foto.png", "image/png", len(self.foto()), None) as arquivo:
            arquivo.write(self.foto())
            arquivo.seek(10)
            self.assertEqual(get_content_type(arquivo), "image/png")
            self.assertEqual(arquivo.tell(), 10)
