#!/bin/sh
# Container start: migrate, load the stadium master data, create the admin user, then serve.
# Every step is idempotent, so a restart of the container is safe. Stop on the first failing step.
set -e

python /opt/django-app/manage.py migrate

# seed_stadium also creates the test accounts (seed_accounts), which need TEST_ACCOUNT_PASSWORD
python /opt/django-app/manage.py seed_stadium

# fails on every start after the first one (user already exists), which is expected
python /opt/django-app/manage.py createsuperuser --noinput --username admin --email admin@localhost || true

exec python /opt/django-app/run_gunicorn.py -w 4 -b 0.0.0.0:8000 swd_django_demo.wsgi:application
