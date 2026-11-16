#!/bin/sh
# Every backend container starts here: bring the app database up to date, point the connections at the target
# databases as the containers see them, then run the container's command (the API, the worker or beat).
set -e
alembic upgrade head
python -m selectai seed-connections
exec "$@"
