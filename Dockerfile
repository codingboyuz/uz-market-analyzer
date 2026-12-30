# UZ Market Analyzer — backend image (api, worker, migrate, copy-db).
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Tashkent

WORKDIR /app

# Avval faqat bog'liqliklar (kesh qatlami), keyin kod
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install ".[postgres]"

# root'siz foydalanuvchi; data/ (ML hisobotlari, yangilik modellari) va reports/ volume bo'ladi
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin uzma \
    && mkdir -p /app/data /app/reports \
    && chown -R uzma:uzma /app/data /app/reports
USER uzma

CMD ["uzma", "worker", "--with-bot"]
