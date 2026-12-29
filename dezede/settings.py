import os
import re

from django.utils.safestring import mark_safe

os.environ['USE_COMPRESSOR'] = 'True'

from noridjango.settings import *

gettext = lambda s: s


SITE_URL = '/'

ADMINS = (
    ('Bertrand Bordage', 'bordage.bertrand@gmail.com'),
    ('Cécile Hauchemaille', 'cecile@noripyt.com'),
    ('Auto-maintenance', 'maintenance@noripyt.com'),
)
MANAGERS = ADMINS

SEND_BROKEN_LINK_EMAILS = True
IGNORABLE_404_URLS = (
    re.compile(r'^/favicon\.ico/?$'),
)

MAINTENANCE_MODE = False
MAINTENANCE_IGNORE_URLS = (
    r'^/admin/.*$',
)

DATABASES = {
    'default': {
        'ENGINE': 'django.contrib.gis.db.backends.postgis',
        'NAME': 'dezede',
        'USER': 'dezede',
        'CONN_MAX_AGE': None,
        'CONN_HEALTH_CHECKS': True,
    },
}
DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'

SITE_ID = 1

DATA_UPLOAD_MAX_NUMBER_FIELDS = 10_000

STORAGES['staticfiles']["BACKEND"] = 'dezede.storage.NonStrictManifestStaticFilesStorage'
STATICFILES_DIRS = (
    str(BASE_DIR / 'dezede/static'),
    str(BASE_DIR / 'public/static'),
)


INSTALLED_APPS = [
    'dezede',
    'noridjango',
    'common',
    'accounts',
    'exporter',

    'wagtail_notes',
    'wagtail_draftail_tables',
    'wagtail_linksnippet',
    'wagtailfontawesomesvg',
    'wagtail.api.v2',
    'wagtail.contrib.forms',
    'wagtail.contrib.redirects',
    'wagtail.embeds',
    'wagtail.sites',
    'accounts.apps.CustomWagtailUsersConfig',
    'wagtail.search',
    'wagtail.snippets',
    'wagtail.documents',
    'wagtail.images',
    'wagtail.admin',
    'wagtail',
    'wagtail.contrib.settings',
    'modelcluster',
    'taggit',

    'super_inlines.grappelli_integration',
    'super_inlines',
    *INSTALLED_APPS[3:],
    'django.contrib.sites',
    'django.contrib.humanize',
    'django.contrib.gis',

    'allauth',
    'allauth.account',
    'allauth.socialaccount',

    'django_rq',
    'correspondence',
    'libretto',
    'dossiers',
    'examens',
    'afo',
    'tree',
    'el_pagination',
    'tablature',
    'tinymce',
    'grappelli.dashboard',
    'grappelli',
    'rest_framework',
    'crispy_forms',
    'ajax_select',
    'range_slider',
    'easy_thumbnails',
    'reversion',
    'django.contrib.admin',
    'static_grouper',
]

MIDDLEWARE = [
    *MIDDLEWARE,
    'django.middleware.locale.LocaleMiddleware',
    'dezede.middlewares.MaintenanceModeMiddleware',
    'dezede.middlewares.CorsHeadersMiddleware',
    'dezede.middlewares.MaxFieldsMiddleware',
    'dezede.middlewares.CountryBlockMiddleware',
    'wagtail.contrib.redirects.middleware.RedirectMiddleware',
]

TEMPLATES = TEMPLATES[1:]  # We have Jinja2, but we don’t want to use it for frontend templates.
TEMPLATES[0]['OPTIONS']['context_processors'] = [
    'dezede.context_processors.site',
    'django.template.context_processors.i18n',
    'django.template.context_processors.media',
    'django.template.context_processors.static',
    *TEMPLATES[0]['OPTIONS']['context_processors'],
]

LOCALE_PATHS = ['locale']

DATE_FORMAT = 'l j F Y'

TIME_FORMAT = 'H:i'

GRAPPELLI_INDEX_DASHBOARD = 'dezede.dashboard.CustomIndexDashboard'
GRAPPELLI_ADMIN_TITLE = mark_safe('<a href="/">Dezède</a>')

AUTH_USER_MODEL = 'accounts.HierarchicUser'
AUTHENTICATION_BACKENDS = (
    'django.contrib.auth.backends.ModelBackend',
    'allauth.account.auth_backends.AuthenticationBackend',
)
ACCOUNT_ADAPTER = 'accounts.adapter.HierarchicUserAdapter'
ACCOUNT_SIGNUP_FORM_CLASS = 'accounts.forms.HierarchicUserSignupForm'
ACCOUNT_EMAIL_REQUIRED = True
# With this on, a repeated e-mail gets no form error: allauth mails the owner
# instead, in a text it has no French translation for. Telling the visitor is
# worth revealing that an account exists.
ACCOUNT_PREVENT_ENUMERATION = False
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_EMAIL_VERIFICATION = 'mandatory'
ACCOUNT_CONFIRM_EMAIL_ON_GET = True
ACCOUNT_EMAIL_CONFIRMATION_EXPIRE_DAYS = 7
ACCOUNT_EMAIL_SUBJECT_PREFIX = EMAIL_SUBJECT_PREFIX
ACCOUNT_FORMS = {
    'login': 'accounts.forms.LoginForm',
}
LOGIN_URL = '/connexion'
LOGIN_REDIRECT_URL = '/'
ACCOUNT_LOGOUT_ON_GET = True

EMAIL_HOST = 'ssl0.ovh.net'
EMAIL_PORT = 587
EMAIL_TIMEOUT = 30

# Workaround to fix Open Street Map 403 errors on tiles.
SECURE_REFERRER_POLICY = 'origin-when-cross-origin'

TINYMCE_DEFAULT_CONFIG = {
    'plugins': 'fullscreen preview link charmap nonbreaking searchreplace smallcaps lists table',
    'menubar': False,
    'toolbar': [
        'fullscreen preview | selectall cut copy paste | undo redo | link unlink | charmap nonbreaking | searchreplace',
        'removeformat blocks | smallcaps bold italic underline strikethrough | alignleft aligncenter alignright | bullist numlist outdent indent blockquote | subscript superscript',
        'table tabledelete | tableprops tablerowprops tablecellprops | tableinsertrowbefore tableinsertrowafter tabledeleterow | tableinsertcolbefore tableinsertcolafter tabledeletecol',
    ],
    # Only the heading levels the Wagtail editors offer. TinyMCE's default
    # list also has h1, h5, h6 and "Preformatted=pre".
    'block_formats': 'Paragraphe=p;Titre 2=h2;Titre 3=h3;Titre 4=h4',
    'min_width': 800,
    'width': 800,
    'max_width': 1024,
    'min_height': 200,
    'height': 399,
    'max_height': 1024,
    'resize': 'both',
    # TinyMCE's default is 40px, but most stored indents use 30px steps.
    'indentation': '30px',
    'entity_encoding': 'raw',
    'element_format': 'html',
    'branding': False,
}

THUMBNAIL_ALIASES = {
    '': {
        'avatar': {'size': (96, 96)},
        'thumbnail': {'size': (192, 192)},
        'small': {'size': (1140, 840)},
        'medium': {'size': (2000, 2000)},
    },
}

CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': 'unix:///var/run/redis/redis-server.sock',
        'KEY_PREFIX': '2Z',
        'TIMEOUT': None,  # seconds
    },
    'renditions': {
        # TODO: Cache renditions using Memcached.
        'BACKEND': 'django.core.cache.backends.dummy.DummyCache',
    },
}

CRISPY_TEMPLATE_PACK = 'bootstrap3'

COMPRESS_PRECOMPILERS = (
    ('text/less', f"{NPM_BINARY_PATH / 'lessc'} --math=always {{infile}} {{outfile}}"),
)
COMPRESS_PARSER = 'compressor.parser.LxmlParser'

AJAX_LOOKUP_CHANNELS = {
    'lieu': ('libretto.lookups', 'LieuLookup'),
    'ensemble': ('libretto.lookups', 'EnsembleLookup'),
    'individu': ('libretto.lookups', 'IndividuLookup'),
    'individu__prenoms': ('libretto.lookups', 'IndividuPrenomsLookup'),
    'ensemble__particule_nom': ('libretto.lookups', 'EnsembleParticuleNomLookup'),
    'oeuvre': ('libretto.lookups', 'OeuvreLookup'),
    'oeuvre__prefixe_titre': ('libretto.lookups', 'OeuvrePrefixeTitreLookup'),
    'oeuvre__coordination': ('libretto.lookups', 'OeuvreCoordinationLookup'),
    'oeuvre__prefixe_titre_secondaire': ('libretto.lookups',
                                         'OeuvrePrefixeTitreSecondaireLookup'),
    'oeuvre__coupe': ('libretto.lookups', 'OeuvreCoupeLookup'),
    'oeuvre__tempo': ('libretto.lookups', 'OeuvreTempoLookup'),
    'elementdeprogramme__autre': ('libretto.lookups',
                                  'ElementDeProgrammeAutreLookup'),
    'source__titre': ('libretto.lookups', 'SourceTitreLookup'),
    'source__lieu_conservation': ('libretto.lookups',
                                  'SourceLieuConservationLookup'),
}

REST_FRAMEWORK = {
    'UNICODE_JSON': False,
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',
    ),
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend'
    ],
    'DEFAULT_THROTTLE_CLASSES': (
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle'
    ),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 10,
}

RQ_QUEUES = {
    'default': {
        'USE_REDIS_CACHE': 'default',
        'DEFAULT_TIMEOUT': 8*60*60,  # seconds
    },
}
# The job class also applies to the jobs already in the queue.
RQ = {'JOB_CLASS': 'common.utils.export_job.LockAwareJob'}

EL_PAGINATION_PREVIOUS_LABEL = '<i class="fa fa-angle-left"></i>'
EL_PAGINATION_NEXT_LABEL = '<i class="fa fa-angle-right"></i>'

LOGGING = {
    **LOGGING,
    'formatters': {
        **LOGGING['formatters'],
        'rq_console': {
            'format': '%(asctime)s %(message)s',
            'datefmt': '%H:%M:%S',
        },
    },
    'handlers': {
        **LOGGING['handlers'],
        'rq_console': {
            'level': 'DEBUG',
            'class': 'rq.logutils.ColorizingStreamHandler',
            'formatter': 'rq_console',
            'exclude': ['%(asctime)s'],
        },
    },
    'loggers': {
        **LOGGING['loggers'],
        'rq.worker': {
            'handlers': ['rq_console', 'mail_admins'],
            'level': 'DEBUG',
        },
    }
}

if DEBUG:
    INSTALLED_APPS = INSTALLED_APPS + [
        'django_extensions',
        'wagtail.contrib.styleguide',
    ]
    DEBUG_TOOLBAR_PANELS = [
        'debug_toolbar.panels.history.HistoryPanel',
        'debug_toolbar.panels.versions.VersionsPanel',
        'debug_toolbar.panels.timer.TimerPanel',
        'debug_toolbar.panels.settings.SettingsPanel',
        'debug_toolbar.panels.headers.HeadersPanel',
        'debug_toolbar.panels.request.RequestPanel',
        'debug_toolbar.panels.sql.SQLPanel',
        'debug_toolbar.panels.staticfiles.StaticFilesPanel',
        'debug_toolbar.panels.templates.TemplatesPanel',
        'debug_toolbar.panels.cache.CachePanel',
        'debug_toolbar.panels.signals.SignalsPanel',
        'debug_toolbar.panels.logging.LoggingPanel',
        'debug_toolbar.panels.redirects.RedirectsPanel',
        'debug_toolbar.panels.profiling.ProfilingPanel',
    ]
else:
    ACCOUNT_DEFAULT_HTTP_PROTOCOL = 'https'

#
# Wagtail settings
#

WAGTAIL_AUTOSAVE_INTERVAL = 0
WAGTAILADMIN_NOTIFICATION_INCLUDE_SUPERUSERS = False
WAGTAIL_SITE_NAME = constants.PROJECT_VERBOSE
WAGTAILEMBEDS_RESPONSIVE_HTML = True
WAGTAIL_ENABLE_UPDATE_CHECK = False
WAGTAILIMAGES_MAX_UPLOAD_SIZE = constants.UPLOAD_MAX_BYTES
WAGTAILADMIN_BASE_URL = f'http://{constants.DOMAIN}' if DEBUG else f'https://{constants.DOMAIN}'
WAGTAILADMIN_PERMITTED_LANGUAGES = LANGUAGES
WAGTAIL_WORKFLOW_ENABLED = False

WAGTAILSEARCH_BACKENDS = {
    'default': {
        'BACKEND': 'dezede.search_backend.FixedPostgresSearchBackend',
        'SEARCH_CONFIG': 'french_unaccent_including_stopwords',
        'AUTOCOMPLETE_SEARCH_CONFIG': 'simple_unaccent',
    },
}

WAGTAILADMIN_RICH_TEXT_EDITORS = {
    # Letter.description and the text blocks of LetterIndex and LetterCorpus.
    # TODO: once the table feature is committed, give 'default' the features of 'presentation'
    # (no strikethrough or indent, plus align-right), delete 'presentation', and make the
    # Source and Dossier presentation fields use 'default'.
    "default": {
        "WIDGET": "wagtail_draftail_tables.widgets.TableDraftailRichTextArea",
        'OPTIONS': {
            'features': [
                'h2', 'h3', 'h4', 'bold', 'italic', 'strikethrough', 'ol', 'ul', 'superscript', 'small-caps',
                'hr', 'link', 'document-link', 'image', 'embed', 'table',
                'blockquote', 'note-anchor', 'note-reference', 'nbsp', 'indent',
                'individu-link', 'ensemble-link', 'lieu-link', 'oeuvre-link', 'partie-link', 'evenement-link', 'source-link',
            ],
            'table_cell_features': [
                'bold', 'italic', 'strikethrough', 'superscript', 'small-caps',
                'link', 'document-link', 'nbsp',
                'individu-link', 'ensemble-link', 'lieu-link', 'oeuvre-link', 'partie-link', 'evenement-link', 'source-link',
            ],
        },
    },
    # Letter.transcription and Source.transcription.
    'transcription': {
        'WIDGET': 'wagtail_draftail_tables.widgets.TableDraftailRichTextArea',
        'OPTIONS': {
            'features': [
                'h2', 'h3', 'h4', 'bold', 'italic', 'underline', 'strikethrough', 'ol', 'ul', 'superscript', 'small-caps',
                'hr', 'blockquote', 'image', 'table', 'note-anchor', 'note-reference',
                # Link has to be after notes, otherwise link replaces all notes after saving.
                'link',
                'align-center', 'align-right', 'indent', 'nbsp',
                'individu-link', 'ensemble-link', 'lieu-link', 'oeuvre-link', 'partie-link', 'evenement-link', 'source-link',
            ],
            'table_cell_features': [
                'bold', 'italic', 'underline', 'strikethrough', 'superscript', 'small-caps',
                'link', 'nbsp',
                'individu-link', 'ensemble-link', 'lieu-link', 'oeuvre-link', 'partie-link', 'evenement-link', 'source-link',
            ],
        },
    },
    # Letter.edition, the printed text.
    'edition': {
        'WIDGET': 'wagtail.admin.rich_text.DraftailRichTextArea',
        'OPTIONS': {
            'features': ['italic'],
        }
    },
    # Profiles for the HTML fields that move from TinyMCE to RichTextField; no field uses them yet.
    # TODO: add 'profession-link' and 'dossier-link' to every profile once registered.
    # notes_publiques and notes_privees of every model, Individu.biographie, Lieu.historique,
    # Etat.message and the HierarchicUser texts. Every user writes in them, so this is the
    # most limited profile.
    'notes': {
        'WIDGET': 'wagtail.admin.rich_text.DraftailRichTextArea',
        'OPTIONS': {
            'features': [
                'h2', 'h3', 'h4', 'bold', 'italic', 'strikethrough', 'ol', 'ul',
                'superscript', 'small-caps', 'link', 'nbsp',
                'individu-link', 'ensemble-link', 'lieu-link', 'oeuvre-link', 'partie-link', 'evenement-link', 'source-link',
            ],
        },
    },
    # The six presentation fields of Source and Dossier (presentation, contexte, publications,
    # developpements, sources_et_protocole, bibliographie). To be merged into 'default'.
    'presentation': {
        # TODO: add 'table' once the table feature lands.
        'WIDGET': 'wagtail.admin.rich_text.DraftailRichTextArea',
        'OPTIONS': {
            'features': [
                'h2', 'h3', 'h4', 'bold', 'italic', 'ol', 'ul',
                'superscript', 'small-caps', 'blockquote', 'hr',
                'image', 'embed', 'document-link', 'note-anchor', 'note-reference',
                # Link has to be after notes, otherwise link replaces all notes after saving.
                'link',
                'align-right', 'nbsp',
                'individu-link', 'ensemble-link', 'lieu-link', 'oeuvre-link', 'partie-link', 'evenement-link', 'source-link',
            ],
        },
    },
    # Level.help_message and TakenLevel.transcription.
    'examens': {
        # Pupils' answers are graded tag by tag against Source.transcription.
        # TODO: add 'table' once the table feature lands.
        'WIDGET': 'wagtail.admin.rich_text.DraftailRichTextArea',
        'OPTIONS': {
            'features': [
                'h2', 'h3', 'h4', 'bold', 'italic', 'underline', 'strikethrough', 'ol', 'ul',
                'superscript', 'small-caps', 'blockquote', 'link',
                'align-center', 'align-right', 'indent', 'nbsp',
                'individu-link', 'ensemble-link', 'lieu-link', 'oeuvre-link', 'partie-link', 'evenement-link', 'source-link',
            ],
        },
    },
}

# Custom settings

BLOCKED_COUNTRIES = [
    # Sorted by biggest offenders first.
    'SG', 'HK', 'VN', 'IN', 'IQ', 'BD', 'CN', 'AR', 'SA',
    'ZA', 'TR', 'PK', 'VE', 'UZ', 'KE', 'EC', 'CO', 'UA', 'RU',
    'JO', 'UY', 'PY', 'NP', 'CL', 'JM', 'EG', 'ET', 'AE', 'KZ',
    'PH', 'HN', 'TT', 'CR', 'AZ', 'PA', 'OM', 'PE', 'BO', 'IR',
    'BB', 'AL', 'ID',
]
