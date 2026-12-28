# Gerenciador

Backend Django/DRF para gerenciamento de estoque. A análise de fotografias pelo
Gemini sugere dados para revisão; somente o cadastro confirmado salva um produto.

## Configuração

Use Python 3.12 ou 3.13. Instale as dependências com `pdm sync` ou
`pip install -r requirements.txt`. O `python-magic` requer a biblioteca de sistema
libmagic (`libmagic1` no Debian/Ubuntu).

Configure no `.env` da raiz, sem versionar a chave:

```dotenv
GEMINI_API_KEY=sua-chave
GEMINI_MODEL=identificador-do-modelo-disponivel-na-sua-conta
GEMINI_TIMEOUT_MS=45000
```

Escolha um modelo com entrada de imagem e saída estruturada. O backend utiliza
`google-genai` com `generate_content`, `Part.from_bytes` e schema Pydantic,
conforme a [documentação do SDK](https://googleapis.github.io/python-genai/).

Execute a partir da raiz:

```bash
pdm run python gerenciador/manage.py migrate
pdm run python gerenciador/manage.py runserver
```

As migrations adicionam a imagem opcional ao produto e o responsável pelo upload.
Imagens anteriores à migration permanecem sem responsável e não podem ser
analisadas ou anexadas pela API até receberem um responsável por administração
confiável; alternativamente, faça um novo upload.

## Cadastro a partir de fotografia

Upload, análise e confirmação usam `Authorization: Bearer <access_token>` e
exigem `is_staff`, seguindo a permissão atual de cadastro de produtos.
O login permanece em `POST /api/v1/auth/login/`.

1. Envie a fotografia para `POST /api/media/images/` como `multipart/form-data`,
   no campo `file`. O campo `description` é opcional. São aceitas imagens JPEG e
   PNG ou WebP válidas de até 10 MiB. A resposta `201` inclui `attachment_key` e `url`.
   O endpoint `GET` lista somente as imagens do vendedor autenticado.
2. Envie a chave para `POST /api/v1/produtos/analisar-imagem/`:

   ```json
   {"imagem": "<attachment_key>"}
   ```

   Exemplo de resposta `200`:

   ```json
   {
     "nome": "Produto identificado",
     "marca": 1,
     "nome_marca": "Marca existente",
     "tipo": "Bebida",
     "capacidade": 500,
     "preco": "12.90",
     "quantidade": null,
     "imagem": "<attachment_key>"
   }
   ```

   Essa etapa não cria produtos nem marcas. Os campos desconhecidos retornam
   `null`. `marca` é o ID de uma marca ativa com nome correspondente; quando não
   há uma correspondência única, retorna `null` e `nome_marca` preserva o nome
   identificado para revisão. A quantidade em estoque precisa ser informada
   pelo vendedor; uma fotografia não determina o saldo do estoque. O preço só é
   sugerido quando está visível. A capacidade segue o modelo atual, em ml.
3. Preencha o formulário no frontend com a resposta e permita alterações.
   Depois da confirmação do vendedor, envie os campos de cadastro para
   `POST /api/v1/produtos/`:

   ```json
   {
     "nome": "Produto revisado",
     "marca": 1,
     "tipo": "Bebida",
     "capacidade": 500,
     "preco": "15.90",
     "quantidade": 3,
     "imagem": "<attachment_key>"
   }
   ```

   Informe uma marca cadastrada, nome, preço positivo e quantidade não negativa.
   Se a marca não existir, seu cadastro continua usando `POST /api/v1/marcas/`.
   `nome_marca` é apenas informativo e não precisa ser enviado na confirmação.
   Os campos de imagem são opcionais: o cadastro manual continua funcionando.

No `PATCH /api/v1/produtos/<id>/`, `imagem` aceita a chave de uma imagem do próprio
vendedor ou `null` para remover o vínculo. Nas leituras, `imagem` é um objeto com
`url`, `description` e `uploaded_on`, ou `null` quando não há imagem.

A análise devolve `400` para chave inválida, arquivo indisponível ou imagem não
permitida; `401`/`403` para falta de permissão; `503` para configuração ausente;
e `502` para falha do provedor ou resposta inválida. Uma falha na análise não
remove o upload, que pode ser reutilizado em uma nova tentativa ou no cadastro
manual.

## Arquivos e validação

Os arquivos ficam em `gerenciador/media/`, fora do Git, e usam `/media/` nas URLs.
O Django serve esses arquivos em desenvolvimento com `DEBUG=True`. Em produção,
no Render, `MEDIA_ROOT` aponta para o disco persistente montado em `/var/data`, e
o Django serve os arquivos pela rota `/media/`. Esse servidor de arquivos é
adequado para o porte atual do projeto; para maior tráfego, migre para um storage
de objetos/CDN. O disco do Render é pago, pertence a uma única instância e
desabilita deploys sem interrupção; faça backup dos uploads importantes.

## Deploy no Render

O Blueprint `render.yaml` configura a API Django/Gunicorn, PostgreSQL privado,
migrations em `preDeployCommand`, arquivos estáticos via WhiteNoise e um disco de
1 GB para uploads. Como discos persistentes só estão disponíveis em serviços
pagos, o deploy exige plano pago para o serviço web e para o banco. O banco
definido é o menor plano pago e pode ser aumentado conforme o uso.

1. Importe este repositório no Render como Blueprint; ele detecta `render.yaml`.
  Confirme os recursos e custos antes de provisionar.
2. Na configuração inicial do Blueprint, informe `FRONTEND_URL` com a origem
  completa do site publicado na Vercel (por exemplo,
  `https://meu-gerenciador.vercel.app`), `GEMINI_API_KEY` e `GEMINI_MODEL`.
  O Render gera `SECRET_KEY` e configura banco, hosts, migrations e disco.
3. Na Vercel, configure `NEXT_PUBLIC_API_URL` com a URL do serviço Render mais
  `/api/v1`, por exemplo `https://gerenciador-api.onrender.com/api/v1`, e faça
  o deploy do frontend.
4. Se trocar o domínio da Vercel, atualize `FRONTEND_URL` no Render. Para liberar
  domínios de preview, configure também `CORS_ALLOWED_ORIGINS` como uma lista
  separada por vírgulas. Não use `*` em produção.

O `DATABASE_URL` do Blueprint usa a conexão privada do Render. O `.python-version`
fixa Python 3.13, compatível com `pyproject.toml`. Os arquivos de mídia existentes
no banco local não são enviados automaticamente para o disco remoto; faça uma
migração/back-up separado, se precisar preservá-los. Acesso à rota `/media/` é
público: não envie imagens sensíveis.

Para um deploy manual em vez do Blueprint, use o diretório `backend` como raiz,
`pip install -r requirements.txt` como comando de build, rode
`cd gerenciador && python manage.py collectstatic --no-input` no build e
`cd gerenciador && python manage.py migrate --noinput` antes de iniciar. Inicie
com `cd gerenciador && gunicorn config.wsgi:application --bind 0.0.0.0:$PORT`.
Monte o disco em `/var/data` e defina `MEDIA_ROOT=/var/data/media`.

As variáveis locais de exemplo estão em `.env.example`; não reutilize a chave
local em produção nem versiona arquivos `.env`.

```bash
cd gerenciador
pdm run python manage.py test loja uploader
pdm run python manage.py check
pdm run python manage.py makemigrations --check --dry-run
```

Os testes usam banco e mídia temporários. O Gemini é simulado, incluindo um teste
que executa a serialização real do SDK com transporte HTTP local, sem acesso à
rede ou consumo da API.
