FROM python:3.12-slim-trixie AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 HOME=/tmp TOKENIZERS_PARALLELISM=false
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libstdc++6 && rm -rf /var/lib/apt/lists/*

FROM base AS evaluation
COPY tools/eval-lock.txt .
RUN pip install --no-cache-dir -r eval-lock.txt && pip check
# Text-only evaluation. Drop the unused ImageMath native extension (CVE-2026-137940).
RUN rm -f /usr/local/lib/python3.12/site-packages/PIL/_imagingmath*.so && python -c "import importlib.util; assert importlib.util.find_spec('PIL._imagingmath') is None"
COPY tools tools
USER 10001:10001
CMD ["python","-m","tools.evaluate"]

FROM base AS runtime
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check
COPY models models
RUN sha256sum -c models/SHA256SUMS
COPY app app
COPY tools/__init__.py tools/live.py ./tools/
USER 10001:10001
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8080","--no-access-log","--no-proxy-headers"]

FROM runtime AS check
USER root
COPY tests/requirements.txt test-requirements.txt
RUN pip install --no-cache-dir -r test-requirements.txt && pip check
COPY tools/challenge_data tools/challenge_data
COPY tools/challenge.py tools/challenge.json ./tools/
COPY tests tests
USER 10001:10001
CMD ["python","-m","pytest","-q","-p","no:cacheprovider"]

FROM runtime AS final
