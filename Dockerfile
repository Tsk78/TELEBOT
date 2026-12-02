FROM python:3.12-slim

WORKDIR /app
COPY requirements-bot.txt .
RUN pip install --no-cache-dir -r requirements-bot.txt

COPY *.py ./

# Everything the bot saves goes on the persistent disk mounted here
ENV DATA_DIR=/data \
    PYTHONUNBUFFERED=1

CMD ["python", "bot.py"]
