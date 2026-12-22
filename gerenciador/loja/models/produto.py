from django.db import models
from django.conf import settings
from loja.models.marca import Marca
from loja.managers.produto_manager import ProdutoManager
from uploader.models import Image

class Produto(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="produtos")
    nome = models.CharField(max_length=100)
    tipo = models.CharField(max_length=35, null=True, blank=True)
    capacidade = models.IntegerField(null=True, blank=True)
    preco = models.DecimalField(max_digits=10, decimal_places=2)
    quantidade = models.IntegerField()
    imagem = models.ForeignKey(
        Image,
        related_name='+',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
    )
    marca = models.ForeignKey(Marca, on_delete=models.PROTECT, related_name="produtos")
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    objects = ProdutoManager()

    def save(self, *args, **kwargs): # Sobrescrições de métodos (save, delete, etc) são usadas nas models quando independem de http ou entradas, sendo válidas para todos os lugares onde forem chamados (API, admin, etc)
        if self.quantidade == 0:
            self.ativo = False
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        self.ativo = False
        self.save()

    @property
    def valor_total(self):
        return self.preco * self.quantidade

    def __str__(self):
        return f'{self.nome} {self.tipo} {self.capacidade}ml'