SECRET_KEY = 'tests'
# `runserver` serves the static files only in debug mode.
DEBUG = True
USE_TZ = True
ALLOWED_HOSTS = ['*']
ROOT_URLCONF = 'wagtail_draftail_tables.tests.urls'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': '/tmp/wagtail_draftail_tables.sqlite3',
    },
}

INSTALLED_APPS = [
    'wagtail_draftail_tables',
    'wagtail_draftail_tables.tests.testapp',
    'wagtail.contrib.forms',
    'wagtail.contrib.redirects',
    'wagtail.embeds',
    'wagtail.sites',
    'wagtail.users',
    'wagtail.snippets',
    'wagtail.documents',
    'wagtail.images',
    'wagtail.search',
    'wagtail.admin',
    'wagtail',
    'modelcluster',
    'taggit',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

MIDDLEWARE = [
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
]

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]

STATIC_URL = '/static/'
MEDIA_ROOT = '/tmp/media'
MEDIA_URL = '/media/'
WAGTAIL_SITE_NAME = 'Tests'
WAGTAILADMIN_BASE_URL = 'http://localhost'

from wagtail_draftail_tables.tests.editors import WAGTAILADMIN_RICH_TEXT_EDITORS  # noqa: E402,F401
