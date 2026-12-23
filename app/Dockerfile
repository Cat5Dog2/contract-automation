FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ソースコードは compose.yaml で /app にマウントする
CMD ["flask", "run", "--host", "0.0.0.0", "--port", "8000", "--reload"]
