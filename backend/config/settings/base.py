import os
from datetime import timedelta
from pathlib import Path

from corsheaders.defaults import default_headers as _cors_default_headers
from decouple import Csv, config

from config.env import environment_is_explicit, resolve_environment

BASE_DIR = Path(__file__).resolve().parents[2]

SECRET_KEY = config("DJANGO_SECRET_KEY", default="unsafe-dev-key")
SETTINGS_MODULE = os.getenv("DJANGO_SETTINGS_MODULE", "")

# `DJANGO_ENV` decide o DEBUG. Quando ela existe, um `DJANGO_DEBUG` divergente
# é ignorado de propósito: manter as duas em sincronia era a origem de um bug
# silencioso — ambiente "de desenvolvimento" com `DJANGO_DEBUG=False` ligava os
# cookies `Secure`, e o login parava de funcionar em HTTP sem dizer por quê.
# Sem `DJANGO_ENV`, `DJANGO_DEBUG` continua valendo (compatibilidade).
ENVIRONMENT = resolve_environment()
_ENVIRONMENT_DEBUG = ENVIRONMENT == "development"
DEBUG = _ENVIRONMENT_DEBUG if environment_is_explicit() else config(
    "DJANGO_DEBUG", default=_ENVIRONMENT_DEBUG, cast=bool
)
ALLOWED_HOSTS = config("DJANGO_ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())
# O healthcheck do Docker roda dentro do próprio container e bate em
# localhost:8000 — se o DJANGO_ALLOWED_HOSTS de produção só tiver o domínio
# público (comum, já que localhost não é exposto por fora), o healthcheck
# recebe 400 (DisallowedHost) e o container nunca fica "healthy". A porta do
# backend é publicada só em loopback por padrão (ver BACKEND_BIND no
# docker-compose.yml), então liberar localhost/127.0.0.1 aqui não amplia a
# superfície de ataque nesse cenário padrão.
for _host in ("localhost", "127.0.0.1"):
    if _host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_host)

INSTALLED_APPS = [
    "daphne",
    "unfold",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "corsheaders",
    "drf_spectacular",
    "channels",
    "apps.core",
    "apps.accounts",
    "apps.restaurants",
    "apps.images",
    "apps.customers",
    "apps.menu",
    "apps.promotions",
    "apps.orders",
    "apps.kitchen",
    "apps.payments",
    "apps.invoices",
    "apps.stock",
    "apps.printers",
    "apps.reports",
    "apps.data_exchange",
    "apps.integrations",
    "apps.poscontrole",
    "apps.sla",
    "apps.notifications",
    "apps.imports",
    "apps.bulk_jobs",
    "apps.cardapio_consumo",
    "apps.realtime",
    "apps.synchronization",
    "apps.inbound_nfe",
    "apps.assets",
]

MIDDLEWARE = [
    # Antes de tudo, para medir tudo: Server-Timing em toda resposta e a
    # requisição lenta no log, separando banco de aplicação.
    "apps.core.tempo_da_requisicao.TempoDaRequisicaoMiddleware",
    # Os avisos de tempo real da requisição saem juntos, numa conexão só, no
    # fim dela (`realtime/envio_em_lote.py`). Eram 261 conexões numa venda.
    "apps.realtime.envio_em_lote.RealtimeEmLoteMiddleware",
    # O mais externo: qualquer erro sob /api/ (view, middleware ou 404 HTML do
    # Django) sai no envelope {success, status_code, error}.
    "apps.core.envelope.ApiErrorEnvelopeMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.middleware.TenantMiddleware",
    # Depois do tenant: a deduplicação é por conta, então precisa da conta já
    # resolvida em `request.account`.
    "apps.core.idempotency.IdempotencyMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.TenantResponseSafetyMiddleware",
]

#: Acima disto (ms) a requisição vai para o log (`apps/core/tempo_da_requisicao.py`).
REQUISICAO_LENTA_MS = config("REQUISICAO_LENTA_MS", default=500, cast=int)

ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"
WSGI_APPLICATION = "config.wsgi.application"

# Este backend serve o Django admin (o app fica no frontend Vue). Apos o login
# sem `?next=`, redireciona para a home do admin em vez do default /accounts/profile/,
# que nao existe e retornava "pagina nao encontrada".
LOGIN_REDIRECT_URL = "/admin/"
LOGIN_URL = "/admin/login/"
FIRST_ACCESS_TOKEN = config("DJANGO_FIRST_ACCESS_TOKEN", default="")
FRONTEND_URL = config("FRONTEND_URL", default="http://localhost:5173").rstrip("/")
# O endereço público da API nesta instalação (o mesmo API_URL do build do
# painel). A nuvem o devolve em `/pdv/config/` como IP server nuvem: sem IP
# local, o PDV e o app do garçom mandam tudo direto para ele.
API_URL = config("API_URL", default="")

EMAIL_BACKEND = config("DJANGO_EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = config("DJANGO_EMAIL_HOST", default="localhost")
EMAIL_PORT = config("DJANGO_EMAIL_PORT", default=587, cast=int)
EMAIL_HOST_USER = config("DJANGO_EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("DJANGO_EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = config("DJANGO_EMAIL_USE_TLS", default=True, cast=bool)
EMAIL_USE_SSL = config("DJANGO_EMAIL_USE_SSL", default=False, cast=bool)
DEFAULT_FROM_EMAIL = config("DJANGO_DEFAULT_FROM_EMAIL", default="StarChef <no-reply@localhost>")
PASSWORD_RESET_TIMEOUT_MINUTES = config("PASSWORD_RESET_TIMEOUT_MINUTES", default=30, cast=int)

# Focus NFe. Estes valores servem somente para popular FocusNfeConfig na
# migracao e no signal de criacao de Account. A integracao em runtime consulta
# exclusivamente a configuracao persistida da conta.
FOCUS_NFE_MASTER_TOKEN = config("FOCUS_NFE_MASTER_TOKEN", default="")
FOCUS_NFE_PRODUCTION_URL = config("FOCUS_NFE_PRODUCTION_URL", default="https://api.focusnfe.com.br").rstrip("/")
FOCUS_NFE_HOMOLOGATION_URL = config(
    "FOCUS_NFE_HOMOLOGATION_URL", default="https://homologacao.focusnfe.com.br"
).rstrip("/")
FOCUS_NFE_TIMEOUT_SECONDS = config("FOCUS_NFE_TIMEOUT_SECONDS", default=30, cast=int)
FOCUS_NFE_AUTO_SYNC = config("FOCUS_NFE_AUTO_SYNC", default=True, cast=bool)
FOCUS_NFE_COMPANY_DRY_RUN = config("FOCUS_NFE_COMPANY_DRY_RUN", default=False, cast=bool)
FOCUS_NFE_WEBHOOK_URL = config("FOCUS_NFE_WEBHOOK_URL", default="")
FOCUS_NFE_WEBHOOK_AUTHORIZATION = config("FOCUS_NFE_WEBHOOK_AUTHORIZATION", default="")
FOCUS_NFE_WEBHOOK_AUTHORIZATION_HEADER = config(
    "FOCUS_NFE_WEBHOOK_AUTHORIZATION_HEADER", default="Authorization"
)

# Envelope do A1 para o StarChef Desktop (apps/invoices/envelope_do_certificado.py): chave Ed25519 (PEM) que
# assina cada envelope; o Comunicador Fiscal confere com a pública que traz. Sem ela, o A1 vai como antes (sem
# envelope). Numa variável de ambiente de uma linha, as quebras podem vir como "\n".
STARCHEF_A1_ENVELOPE_KEY = config("STARCHEF_A1_ENVELOPE_KEY", default="").replace("\\n", "\n")

# Emissor ACBrLib (docs/FISCAL_ACBRLIB.md): o comunicador da PROPRIA instalacao.
# A URL muda entre a loja e a nuvem — cada uma aponta para o seu container.
ACBRLIB_URL = config("ACBRLIB_URL", default="").rstrip("/")
ACBRLIB_TOKEN = config("ACBRLIB_TOKEN", default="")
# Maior que o prazo da SEFAZ: um timeout curto transforma uma nota autorizada
# em "nao sei se emitiu", o estado mais caro de todos.
ACBRLIB_TIMEOUT = config("ACBRLIB_TIMEOUT", default=40, cast=int)

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]

USE_SQLITE_DATABASE = config("USE_SQLITE_DATABASE", default=DEBUG, cast=bool)

# Row Level Security por conta, imposta pelo PostgreSQL (ver `apps/core/rls.py`).
# Desligada por padrão: ligar exige que as políticas já estejam instaladas
# (`manage.py install_rls`) E que os processos de fundo que varrem todas as
# contas estejam dentro de `rls.escopo_da_plataforma()`. Ligar antes disso faz
# consulta legítima devolver zero linha.
RLS_ENABLED = config("RLS_ENABLED", default=False, cast=bool)


def _e_celery():
    """Este processo é um worker Celery?

    Pelo `argv` porque a decisão é do PROCESSO, não da instalação: o mesmo
    container roda gunicorn, `manage.py` e `celery` com o mesmo `.env`, e só o
    último não pode usar pool. Uma variável de ambiente exigiria acertar isso
    em cada `docker-compose` de cada loja — e errar em silêncio.

    `manage.py sync_worker` fica de fora de propósito: é um processo só, com
    threads e sem `fork()`, então o pool serve.
    """
    import sys

    return os.path.basename(sys.argv[0] if sys.argv else "").startswith("celery")


def _nome_da_aplicacao():
    """`starchef-<processo>[-<máquina>]`: quem é cada sessão no banco.

    A máquina é o hostname do container; num RDS compartilhado por várias VPS,
    é o que separa uma da outra. O Postgres corta em 63 caracteres.
    """
    import socket
    import sys

    argv = [os.path.basename(a) for a in sys.argv[:3]]
    if _e_celery():
        processo = "beat" if "beat" in sys.argv else "celery"
    elif "manage.py" in argv and len(sys.argv) > 1:
        processo = sys.argv[1]
    else:
        processo = "web"
    return f"starchef-{processo}-{socket.gethostname()}"[:63]


def build_database_settings(use_sqlite):
    if use_sqlite:
        # Ancora o SQLite em BASE_DIR sempre. Um SQLITE_DB_NAME relativo seria
        # resolvido contra o cwd, criando bancos diferentes conforme o diretorio
        # de onde o comando roda (raiz vs backend/). Aqui garantimos um unico local.
        sqlite_name = config("SQLITE_DB_NAME", default="db.sqlite3")
        sqlite_path = Path(sqlite_name)
        if not sqlite_path.is_absolute():
            sqlite_path = BASE_DIR / sqlite_path
        return {
            "DATABASES": {
                "default": {
                    "ENGINE": "django.db.backends.sqlite3",
                    "NAME": str(sqlite_path),
                    # SQLite fora da configuracao padrao devolve
                    # "database is locked" (500) com dois PDVs vendendo ao mesmo
                    # tempo — e o PDV, a Balanca Rapida e o painel batem no
                    # mesmo processo o tempo todo. Tres ajustes resolvem:
                    #
                    # - WAL: leitor nao bloqueia escritor. No modo padrao
                    #   (rollback journal) qualquer SELECT em andamento derruba
                    #   um INSERT concorrente na hora.
                    # - timeout: quanto esperar por um lock antes de desistir.
                    #   O padrao do Django e 5s, curto para o replay da fila
                    #   offline, que sobe dezenas de operacoes em rajada.
                    # - transaction_mode IMMEDIATE: pega o lock de escrita ao
                    #   ABRIR a transacao. Em DEFERRED (padrao), uma transacao
                    #   que le e depois escreve tenta subir para escritora no
                    #   meio — e essa promocao falha na hora, sem respeitar o
                    #   `timeout`. E a causa mais comum de "database is locked"
                    #   em Django, e o motivo de a opcao existir desde o 5.1.
                    #
                    # `synchronous=NORMAL` e o par recomendado do WAL: durabilidade
                    # equivalente para queda de processo, sem fsync a cada commit.
                    "OPTIONS": {
                        "timeout": config("SQLITE_LOCK_TIMEOUT", default=30, cast=int),
                        "transaction_mode": "IMMEDIATE",
                        "init_command": (
                            "PRAGMA journal_mode=WAL;"
                            "PRAGMA synchronous=NORMAL;"
                            "PRAGMA temp_store=MEMORY;"
                            "PRAGMA mmap_size=134217728;"
                            "PRAGMA cache_size=-32000;"
                        ),
                    },
                }
            }
        }

    # POOL DE CONEXÕES. O app roda em ASGI (gunicorn + UvicornWorker): cada
    # request sincrona vai para uma thread NOVA, e uma conexão persistente
    # (`CONN_MAX_AGE` > 0) fica presa nessa thread quando ela é descartada.
    # Sob carga, 4 workers estouraram os 100 `max_connections` do Postgres em
    # minutos ("sorry, too many clients already") e até o login virou 500 —
    # o banco continuou saturado depois que a carga parou. Com o pool nativo
    # (Django 5.1 + psycopg 3), cada worker mantém no máximo POSTGRES_POOL_MAX
    # conexões e devolve ao pool no fim da request; `CONN_MAX_AGE` tem de ser
    # 0 nesse modo. Dimensione: workers × POSTGRES_POOL_MAX < max_connections.
    #
    # O POOL NÃO SOBREVIVE A UM `fork()`, E POR ISSO NÃO VALE PARA O CELERY.
    #
    # `DatabaseWrapper._connection_pools` é atributo de CLASSE: existe um pool
    # por processo, e o `fork()` do Celery copia esse objeto para cada filho.
    # Só que `ConnectionPool` abre conexões com THREADS de fundo, e `fork()`
    # não copia thread nenhuma além da que chamou. No filho, o pool fica sem
    # quem o abasteça: todo pedido de conexão espera por um trabalhador que
    # nunca vai rodar, e estoura em `PoolTimeout: couldn't get a connection
    # after 10.00 sec`. Foi exatamente o que derrubou os workers em produção —
    # as tarefas "terminavam" em 10,003s sem ter tocado no banco.
    #
    # O modelo do Celery também não precisa de pool: cada filho prefork atende
    # UMA tarefa por vez, então uma conexão persistente por processo é o
    # desenho certo — que é o que `CONN_MAX_AGE` dá.
    #
    # O pool continua valendo onde ele foi feito para valer: o servidor ASGI,
    # que é thread por request.
    pool_pedido = config("POSTGRES_POOL", default=True, cast=bool)
    if pool_pedido and _e_celery():
        # O Celery fica sem pool, e NÃO herda o `POSTGRES_CONN_MAX_AGE` do
        # ambiente: aquele valor costuma ser 0 porque o pool exige que seja —
        # aplicá-lo aqui trocaria o travamento por uma conexão nova a cada
        # tarefa, e o beat dispara tarefa a cada poucos segundos.
        #
        # Uma conexão persistente por filho é o desenho certo do prefork, e
        # `CONN_HEALTH_CHECKS` (ligado quando não há pool) cuida de a conexão
        # não ser reusada depois de o banco a ter derrubado.
        pool = None
        conn_max_age = config("POSTGRES_CELERY_CONN_MAX_AGE", default=60, cast=int)
    elif pool_pedido:
        pool = {
            "min_size": config("POSTGRES_POOL_MIN", default=2, cast=int),
            "max_size": config("POSTGRES_POOL_MAX", default=10, cast=int),
            # Espera por uma conexão livre antes de falhar: pico curto vira
            # fila, não erro.
            "timeout": config("POSTGRES_POOL_TIMEOUT", default=10, cast=int),
        }
        conn_max_age = 0
    else:
        pool = None
        conn_max_age = config("POSTGRES_CONN_MAX_AGE", default=60, cast=int)
    usar_pool = pool is not None

    return {
        "DATABASES": {
            "default": {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": config("POSTGRES_DB", default="starchef"),
                "USER": config("POSTGRES_USER", default="starchef"),
                "PASSWORD": config("POSTGRES_PASSWORD", default="starchef"),
                "HOST": config("POSTGRES_HOST", default="localhost"),
                "PORT": config("POSTGRES_PORT", default="5432"),
                "CONN_MAX_AGE": conn_max_age,
                "CONN_HEALTH_CHECKS": config("POSTGRES_CONN_HEALTH_CHECKS", default=not usar_pool, cast=bool),
                "OPTIONS": {
                    **({"pool": pool} if pool else {}),
                    # Sem isto, um banco INALCANÇÁVEL (firewall/security group
                    # que descarta o pacote em vez de recusar, VPN caída, host
                    # errado) não devolve erro nenhum: o socket fica esperando
                    # e o comando trava até alguém apertar Ctrl+C. Foi
                    # exatamente esse o sintoma ao rodar `manage.py migrate`
                    # apontando para o RDS a partir de uma máquina fora da
                    # lista de liberação.
                    #
                    # Com o timeout, a falha aparece em segundos e diz qual é:
                    # "connection timeout expired". Um banco realmente no ar
                    # responde em milissegundos, então 5s não atrapalha
                    # ninguém — nem o boot do container em produção.
                    "connect_timeout": config("POSTGRES_CONNECT_TIMEOUT", default=5, cast=int),
                    # Aparece no `pg_stat_activity`. No incidente de 18/12/2026
                    # havia 34 sessões ativas no RDS e nada dizia de qual VPS
                    # nem de qual processo vinha cada uma.
                    "application_name": config(
                        "POSTGRES_APPLICATION_NAME", default=_nome_da_aplicacao()
                    ),
                },
            }
        }
    }


globals().update(build_database_settings(USE_SQLITE_DATABASE))

REDIS_URL = config("REDIS_URL", default="redis://localhost:6379/0")
USE_LOCAL_MEMORY_SERVICES = config("USE_LOCAL_MEMORY_SERVICES", default=DEBUG, cast=bool)

def build_runtime_service_settings(use_local_memory):
    if use_local_memory:
        return {
            "CACHES": {
                "default": {
                    "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                    "LOCATION": "starchef-local-cache",
                }
            },
            "CHANNEL_LAYERS": {
                "default": {
                    "BACKEND": "channels.layers.InMemoryChannelLayer",
                }
            },
            "CELERY_BROKER_URL": "memory://",
            "CELERY_RESULT_BACKEND": "cache+memory://",
            "CELERY_TASK_ALWAYS_EAGER": True,
            "CELERY_TASK_EAGER_PROPAGATES": True,
        }

    return {
        "CACHES": {
            "default": {
                "BACKEND": "django.core.cache.backends.redis.RedisCache",
                "LOCATION": REDIS_URL,
            }
        },
        "CHANNEL_LAYERS": {
            "default": {
                "BACKEND": "channels_redis.core.RedisChannelLayer",
                "CONFIG": {"hosts": [REDIS_URL]},
            }
        },
        "CELERY_BROKER_URL": config("CELERY_BROKER_URL", default="redis://localhost:6379/1"),
        "CELERY_RESULT_BACKEND": config("CELERY_RESULT_BACKEND", default="redis://localhost:6379/2"),
        "CELERY_TASK_ALWAYS_EAGER": False,
        "CELERY_TASK_EAGER_PROPAGATES": False,
    }


globals().update(build_runtime_service_settings(USE_LOCAL_MEMORY_SERVICES))

# Ninguém lê resultado de tarefa: guardá-lo era ~40 mil chaves/dia no Redis
# (só o beat), 1 dia cada, até o teto de memória (`noeviction` = erro).
CELERY_TASK_IGNORE_RESULT = True
# Uma tarefa reservada por processo. Com o padrão (4), o filho preso numa
# chamada lenta ao provedor fiscal segurava mais três tarefas na mão — o
# dispatch da cozinha entre elas — enquanto o outro filho ficava ocioso.
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 30 * 60
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "America/Sao_Paulo"
from celery.schedules import crontab  # noqa: E402

CELERY_BEAT_SCHEDULE = {
    "bulk-jobs-recover": {
        "task": "bulk_jobs.recover",
        "schedule": 60.0,
    },
    # 10 s: a rodada imediata sai na própria escrita, e as leituras do KDS e
    # da fila de impressão também liberam (`liberar_rodadas_vencidas_na_leitura`).
    # Isto é só a rodada AGENDADA para daqui a minutos.
    "dispatch-due-kitchen-batches": {
        "task": "orders.dispatch_due_kitchen_batches",
        "schedule": 10.0,
    },
    # Nota pendente (contingencia, espera, conciliacao) volta a ser
    # transmitida sozinha: a NFC-e em contingencia tem 24 h (FISCAL_ACBRLIB.md).
    "invoices-reprocess-pending": {
        "task": "invoices.reprocess_pending",
        "schedule": 120.0,
    },
    # Na loja com ACBrLib: a venda paga que chegou sem nota pela sincronizacao.
    "invoices-emitir-pagos-sem-nota": {
        "task": "invoices.emitir_pagos_sem_nota",
        "schedule": 60.0,
    },
    # O ZIP da exportação de XML vale 24 h; depois some do armazenamento.
    "invoices-limpar-exportacoes-xml": {"task": "invoices.limpar_exportacoes_xml", "schedule": 3600.0},
    # Cardápio de consumo: baixa do dia (passado o horário de cada um) e o
    # aviso de véspera do que vai faltar.
    "cardapio-consumo-executar": {"task": "cardapio_consumo.executar_vencidos", "schedule": 600.0},
    "cardapio-consumo-aviso-de-vespera": {"task": "cardapio_consumo.avisar_faltas_de_amanha",
                                          "schedule": crontab(hour=16, minute=0)},
    "inbound-nfe-aviso-de-prazo": {"task": "apps.inbound_nfe.tasks_manifestacao.avisar_prazos_de_manifestacao",
                                   "schedule": crontab(hour=9, minute=0)},
    # Consulta automática na SEFAZ a cada 5 horas
    "sync-inbound-nfe-sefaz": {"task": "apps.inbound_nfe.tasks.sync_all_inbound_nfe", "schedule": 5 * 3600.0},
    # POS Controle: a busca de vendas é a rede de segurança do webhook, e o
    # catálogo vai só com o que mudou (`apps/poscontrole/catalogo.py`).
    "poscontrole-buscar-vendas": {"task": "poscontrole.buscar_vendas", "schedule": 120.0},
    "poscontrole-enviar-catalogos": {"task": "poscontrole.enviar_catalogos", "schedule": 900.0},
    # Reserva do webhook do Smart TEF (`apps/poscontrole/tasks.py`).
    "poscontrole-smarttef-consultar": {"task": "poscontrole.smarttef_consultar", "schedule": 120.0},
}

# ── Sincronização backend-to-backend ─────────────────────────────────────────
# As variáveis ficam em `config/settings/sync.py` porque são muitas e mudam
# juntas. As periódicas só entram no beat quando SYNC_ENABLED: sem isso, um
# backend comum ficaria acordando tarefas de sincronização a cada 10 segundos
# para descobrir que não há nada a fazer.
from config.settings.sync import *  # noqa: E402,F401,F403
from config.settings import sync as _sync  # noqa: E402

if _sync.SYNC_ENABLED:
    CELERY_BEAT_SCHEDULE.update(_sync.SYNC_BEAT_SCHEDULE)
    if _sync.SYNC_NODE_TYPE == "local":
        # Avisar as lojas é papel da nuvem; na loja a tarefa acordava a cada
        # 10 s para descobrir isso e voltar.
        CELERY_BEAT_SCHEDULE.pop("sync-notify-pending", None)

# Tique atrasado vence em vez de acumular (ver `agenda.py`).
from config.settings.agenda import com_prazo  # noqa: E402

com_prazo(CELERY_BEAT_SCHEDULE)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        # Lê o JWT do header Authorization (compat) OU do cookie httpOnly.
        "apps.core.authentication.CookieJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
        "apps.core.permissions.HasTenantAccess",
        "apps.core.permissions.HasModulePermission",
    ),
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardResultsSetPagination",
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "apps.data_exchange.filters.AdvancedFieldFilterBackend",
        "rest_framework.filters.SearchFilter",
        # A coluna da tela, em todos os registros (`apps/core/ordenacao.py`).
        "apps.core.ordenacao.OrdenacaoPorColuna",
    ),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
    # Rate limiting global: toda requisição passa por Anon/UserRateThrottle. Os
    # limites vêm de env (default: 60/min anônimo, 2000/h por usuário) para poder
    # ajustar em produção sem redeploy. Escopos sensíveis (login, refresh de token,
    # aprovação de caixa) têm limites próprios definidos nas views.
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        # Terminal do PDV logado não tem limite — ver apps.core.throttling.
        "apps.core.throttling.TerminalAwareUserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": config("THROTTLE_RATE_ANON", default="60/min"),
        "user": config("THROTTLE_RATE_USER", default="2000/hour"),
        # Login: por IP + conta (a loja inteira sai por um IP só); o teto do
        # IP é largo e só segura varredura de muitas contas.
        "login": config("THROTTLE_RATE_LOGIN", default="10/min"),
        "login_ip": config("THROTTLE_RATE_LOGIN_IP", default="120/min"),
        # O refresh só funciona com um refresh token válido e assinado, então
        # não há senha para adivinhar aqui; o limite é por IP, e todos os
        # terminais da loja dividem o mesmo.
        "token_refresh": config("THROTTLE_RATE_TOKEN_REFRESH", default="300/min"),
        "password_reset": config("THROTTLE_RATE_PASSWORD_RESET", default="5/min"),
        "password_reset_confirm": config("THROTTLE_RATE_PASSWORD_RESET_CONFIRM", default="10/min"),
        "device_poll": config("THROTTLE_RATE_DEVICE_POLL", default="180/min"),
        # Sem efeito hoje: o terminal logado passa direto (apps.core.throttling).
        # Para voltar a ter teto, o mixin precisa usar terminal_scope de novo.
        "terminal_user": config("THROTTLE_RATE_TERMINAL_USER", default="200000/hour"),
        "terminal_device_poll": config("THROTTLE_RATE_TERMINAL_DEVICE_POLL", default="18000/min"),
        "cash_approval": config("THROTTLE_RATE_CASH_APPROVAL", default="10/min"),
        # Matrícula de nó: aceita usuário e senha no corpo, então é alvo de
        # força bruta como qualquer login. Limite mais apertado que o do login
        # normal porque uma instalação legítima faz isso uma vez.
        "sync_enroll": config("THROTTLE_RATE_SYNC_ENROLL", default="5/hour"),
        # Pedido de credencial de emissão: a loja pede quando vai emitir e
        # guarda em memória por alguns minutos. Folgado para o uso legítimo,
        # estreito para quem varra com um token capturado.
        "sync_credentials": "60/hour",
        # Transmissão da nota pela nuvem: uma venda, um pedido. O teto é do
        # balcão mais cheio que a gente espera, não do uso médio.
        "sync_fiscal": config("THROTTLE_RATE_SYNC_FISCAL", default="600/hour"),
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=1),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    # Trocar a senha invalida imediatamente access/refresh tokens anteriores.
    "CHECK_REVOKE_TOKEN": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "StarChef API",
    "DESCRIPTION": "API REST versionada para gestao de restaurantes.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

CORS_ALLOWED_ORIGINS = config(
    "DJANGO_CORS_ALLOWED_ORIGINS",
    default="http://localhost:5173,http://127.0.0.1:5173",
    cast=Csv(),
)
CORS_ALLOW_CREDENTIALS = True
# A identidade do terminal e o restaurante da sidebar viajam em cabeçalhos em
# toda requisição, inclusive leitura, então precisam valer para qualquer rota,
# não só para abertura de caixa. Sem isso o navegador falha no preflight antes
# mesmo de a requisição chegar à view, e o axios só reporta "CORS error".
# `x-auth-scope` diz de qual sessão a requisição é (painel ou editor do
# storefront). Sem ele na allowlist o preflight falha e o editor não consegue
# nem tentar autenticar — o navegador barra antes de a view rodar.
CORS_ALLOW_HEADERS = (*_cors_default_headers, "x-terminal-id", "x-terminal-name", "x-auth-scope", "x-restaurant-id")
# Necessário para o Django aceitar mutações vindas do front (cookies) cross-origin.
CSRF_TRUSTED_ORIGINS = config(
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    default=",".join(CORS_ALLOWED_ORIGINS),
    cast=Csv(),
)

# ── Cookies de autenticação (tokens JWT em httpOnly) ─────────────────────────
# Access/refresh vivem em cookies httpOnly (não expostos ao JS). `sc_session` é
# uma flag legível que sinaliza sessão ativa. Em prod use HTTPS (Secure=True).
JWT_AUTH_COOKIE = config("DJANGO_JWT_AUTH_COOKIE", default="sc_access")
JWT_AUTH_REFRESH_COOKIE = config("DJANGO_JWT_REFRESH_COOKIE", default="sc_refresh")
AUTH_SESSION_COOKIE = "sc_session"

# O editor do storefront usa nomes PRÓPRIOS de cookie. Os dois aplicativos
# batem no mesmo backend, então os cookies chegam no mesmo domínio: com o mesmo
# nome, entrar no editor derrubaria a sessão do painel aberta na outra aba (e
# vice-versa). Nomes distintos deixam as duas sessões coexistirem — quem escolhe
# qual usar é o header `X-Auth-Scope` (ver `apps/core/authentication.py`).
STOREFRONT_JWT_AUTH_COOKIE = config("DJANGO_STOREFRONT_JWT_AUTH_COOKIE", default="sf_access")
STOREFRONT_JWT_REFRESH_COOKIE = config("DJANGO_STOREFRONT_JWT_REFRESH_COOKIE", default="sf_refresh")
STOREFRONT_AUTH_SESSION_COOKIE = "sf_session"
AUTH_COOKIE_SECURE = config("DJANGO_AUTH_COOKIE_SECURE", default=not DEBUG, cast=bool)
AUTH_COOKIE_SAMESITE = config("DJANGO_AUTH_COOKIE_SAMESITE", default="Lax")
AUTH_COOKIE_DOMAIN = config("DJANGO_AUTH_COOKIE_DOMAIN", default="")  # "" -> host-only

# Cookies do Django (sessão/CSRF) seguros em produção.
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
# A sessão do Django existe SÓ para o /admin (o app usa JWT em cookie próprio).
# Restringir o path faz o navegador nem enviar o `sessionid` para /api/**: logar
# no /admin no mesmo navegador não pode influenciar a identidade da API. O
# TenantMiddleware também ignora a sessão (autentica sempre pelo JWT) — isto
# aqui é a mesma garantia um nível antes, no navegador.
SESSION_COOKIE_PATH = "/admin/"

# O `ModelBackend` continua sendo o caminho normal e vem PRIMEIRO: quem tem
# usuário no banco entra por ele. O segundo só responde no nó LOCAL, em
# development, com a sincronização ligada — e existe porque uma loja recém
# instalada tem banco vazio: sem ele, ninguém consegue abrir o /admin dela para
# ver por que a carga não chegou. Ver apps/synchronization/auth_backend.py.
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "apps.synchronization.auth_backend.LocalConsoleBackend",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── Armazenamento de mídia (uploads) ─────────────────────────────────────────
# Teto do arquivo aceito no acervo de imagens (`apps.images.validation`).
IMAGE_UPLOAD_MAX_BYTES = config("IMAGE_UPLOAD_MAX_BYTES", default=8 * 1024 * 1024, cast=int)
# Quem decide o destino é `apps.core.storage.MediaStorageService`, e não estas
# variáveis diretamente: bucket vazio mantém tudo em MEDIA_ROOT (o modo de
# desenvolvimento); bucket preenchido usa S3/R2 via django-storages.
#
# Credencial faltando NÃO quebra o boot. O backend real só é construído na
# primeira gravação, e é lá que o erro aparece — como resposta 503 com o nome
# das variáveis que faltam. Um deploy com variável esquecida degrada o upload
# de imagem; não tira o sistema do ar.
AWS_STORAGE_BUCKET_NAME = config("AWS_STORAGE_BUCKET_NAME", default="")
AWS_ACCESS_KEY_ID = config("AWS_ACCESS_KEY_ID", default="")
AWS_SECRET_ACCESS_KEY = config("AWS_SECRET_ACCESS_KEY", default="")
AWS_S3_ENDPOINT_URL = config("AWS_S3_ENDPOINT_URL", default="") or None
AWS_S3_REGION_NAME = config("AWS_S3_REGION_NAME", default="auto")
AWS_S3_CUSTOM_DOMAIN = config("AWS_S3_CUSTOM_DOMAIN", default="") or None
AWS_S3_FILE_OVERWRITE = False
AWS_DEFAULT_ACL = None
AWS_QUERYSTRING_AUTH = config("AWS_QUERYSTRING_AUTH", default=False, cast=bool)
AWS_S3_OBJECT_PARAMETERS = {"CacheControl": "public, max-age=31536000, immutable"}

STORAGES = {
    "default": {"BACKEND": "apps.core.storage.MediaStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

UNFOLD = {
    "SITE_TITLE": "StarChef Admin",
    "SITE_HEADER": "StarChef",
    "SITE_SUBHEADER": "Gestao operacional do restaurante",
    "SITE_SYMBOL": "restaurant",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": True,
        "navigation": [
            {
                "title": "Plataforma (SaaS)",
                "separator": True,
                "items": [
                    {"title": "Contas", "icon": "apartment", "link": "/admin/accounts/account/"},
                    {"title": "Planos", "icon": "workspace_premium", "link": "/admin/accounts/plan/"},
                    {"title": "Assinaturas", "icon": "card_membership", "link": "/admin/accounts/subscription/"},
                    {"title": "Config global", "icon": "settings", "link": "/admin/accounts/globalsystemconfig/"},
                ],
            },
            {
                "title": "Acesso & Auditoria",
                "separator": True,
                "items": [
                    {"title": "Usuarios", "icon": "group", "link": "/admin/auth/user/"},
                    {"title": "Perfis de usuario", "icon": "badge", "link": "/admin/accounts/userprofile/"},
                    {"title": "Perfis de acesso", "icon": "admin_panel_settings", "link": "/admin/accounts/role/"},
                    {"title": "Permissoes", "icon": "key", "link": "/admin/accounts/permission/"},
                    {"title": "Auditoria", "icon": "manage_search", "link": "/admin/core/auditlog/"},
                ],
            },
            {
                "title": "Cadastros base",
                "separator": True,
                "items": [
                    {"title": "Restaurantes", "icon": "storefront", "link": "/admin/restaurants/restaurant/"},
                    {"title": "Filiais", "icon": "store", "link": "/admin/restaurants/branch/"},
                    {"title": "Clientes", "icon": "person", "link": "/admin/customers/customer/"},
                    {"title": "Enderecos de clientes", "icon": "location_on", "link": "/admin/customers/customeraddress/"},
                ],
            },
            {
                "title": "Operacao",
                "separator": True,
                "collapsible": True,
                "items": [
                    {"title": "Pedidos", "icon": "receipt_long", "link": "/admin/orders/order/"},
                    {"title": "Itens do pedido", "icon": "restaurant_menu", "link": "/admin/orders/orderitem/"},
                    {"title": "Rodadas de producao", "icon": "layers", "link": "/admin/orders/orderbatch/"},
                    {"title": "Mesas", "icon": "table_restaurant", "link": "/admin/restaurants/table/"},
                    {"title": "Setores de mesa", "icon": "grid_view", "link": "/admin/restaurants/tablesector/"},
                    {"title": "Comandas", "icon": "receipt", "link": "/admin/restaurants/command/"},
                    {"title": "Estacoes KDS", "icon": "kitchen", "link": "/admin/kitchen/kdsstation/"},
                    {"title": "Caixa", "icon": "point_of_sale", "link": "/admin/payments/cashregister/"},
                    {"title": "Mov. de caixa", "icon": "account_balance_wallet", "link": "/admin/payments/cashmovement/"},
                ],
            },
            {
                "title": "Cardapio",
                "separator": True,
                "collapsible": True,
                "items": [
                    {"title": "Produtos", "icon": "fastfood", "link": "/admin/menu/product/"},
                    {"title": "Categorias", "icon": "category", "link": "/admin/menu/productcategory/"},
                    {"title": "Variacoes", "icon": "tune", "link": "/admin/menu/productvariation/"},
                    {"title": "Adicionais", "icon": "add_circle", "link": "/admin/menu/productaddon/"},
                    {"title": "Ingredientes", "icon": "nutrition", "link": "/admin/menu/ingredient/"},
                    {"title": "Receitas", "icon": "menu_book", "link": "/admin/menu/recipe/"},
                ],
            },
            {
                "title": "Hardware",
                "separator": True,
                "collapsible": True,
                "items": [
                    {"title": "Impressoras", "icon": "print", "link": "/admin/printers/printer/"},
                    {"title": "Balancas", "icon": "scale", "link": "/admin/printers/scale/"},
                    {"title": "Leituras da balanca", "icon": "monitor_weight", "link": "/admin/printers/scalereading/"},
                    {"title": "Jobs de impressao", "icon": "list_alt", "link": "/admin/printers/printjob/"},
                ],
            },
            {
                "title": "Modulo E-commerce",
                "separator": True,
                "collapsible": True,
                "items": [
                    {"title": "Catalogos (curadoria)", "icon": "book_online", "link": "/admin/menu/menu/"},
                    {"title": "Itens do catalogo", "icon": "format_list_bulleted", "link": "/admin/menu/menuitem/"},
                ],
            },
            {
                "title": "Modulo Entrega",
                "separator": True,
                "collapsible": True,
                "items": [
                    {"title": "Zonas de entrega", "icon": "map", "link": "/admin/restaurants/deliveryzone/"},
                    {"title": "Entregadores", "icon": "two_wheeler", "link": "/admin/restaurants/deliveryman/"},
                ],
            },
            {
                "title": "Modulo Financeiro",
                "separator": True,
                "collapsible": True,
                "items": [
                    {"title": "Formas de pagamento", "icon": "credit_card", "link": "/admin/payments/paymentmethod/"},
                    {"title": "Pagamentos", "icon": "payments", "link": "/admin/payments/payment/"},
                    {"title": "Notas fiscais", "icon": "description", "link": "/admin/invoices/invoice/"},
                    {"title": "Config fiscal", "icon": "settings_applications", "link": "/admin/invoices/fiscalconfig/"},
                    {"title": "Perfis fiscais", "icon": "rule", "link": "/admin/invoices/fiscalprofile/"},
                ],
            },
            {
                "title": "Modulo Logistica",
                "separator": True,
                "collapsible": True,
                "items": [
                    {"title": "Movimentacoes de estoque", "icon": "inventory_2", "link": "/admin/stock/stockmovement/"},
                    {"title": "Locais de estoque", "icon": "warehouse", "link": "/admin/stock/stocklocation/"},
                    {"title": "Notas de Entrada (SEFAZ)", "icon": "shield", "link": "/admin/inbound_nfe/inboundnfe/"},
                    {"title": "Documentos DF-e (docZip)", "icon": "description", "link": "/admin/inbound_nfe/dfedistributiondocument/"},
                    {"title": "Estado Sync DF-e", "icon": "sync", "link": "/admin/inbound_nfe/dfesyncstate/"},
                    {"title": "Mapeamento Fornecedor", "icon": "join_inner", "link": "/admin/inbound_nfe/supplieritemmapping/"},
                ],
            },
        ],
    },
}

try:
    import pythonjsonlogger.jsonlogger  # noqa: F401
    _json_formatter_cls = "pythonjsonlogger.jsonlogger.JsonFormatter"
except ImportError:
    _json_formatter_cls = "logging.Formatter"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": _json_formatter_cls,
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
        }
    },
    "root": {
        "handlers": ["console"],
        "level": os.getenv("DJANGO_LOG_LEVEL", "INFO"),
    },
}
