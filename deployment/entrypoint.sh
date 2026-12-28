#!/bin/sh
# Container start-up: wait for MySQL, create tables, optionally seed demo data, start gunicorn.
set -e
python - <<'PY'
import os, time, sys
from sqlalchemy import create_engine, text
url = os.environ["DATABASE_URL"]
for i in range(60):
    try:
        with create_engine(url).connect() as c:
            c.execute(text("SELECT 1")); break
    except Exception as e:
        print("waiting for database...", i, flush=True); time.sleep(2)
else:
    sys.exit("database never became available")
PY
export FLASK_APP=backend.run
# create_app() validates the configuration, so unsafe production settings stop the container here.
flask init-db
if [ "${SEED_DEMO:-0}" = "1" ]; then
  python -m backend.seed        # refuses outside development; set -e stops start-up on any error
fi
exec gunicorn --bind 0.0.0.0:8000 --workers 2 --access-logfile - "backend.run:app"
