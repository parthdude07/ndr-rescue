FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home desk && mkdir /data && chown desk /data
COPY main.py service.py dialog.py tms.py groq_intent.py ./
COPY web web
USER desk
ENV DB_PATH=/data/rescue.db
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "main:create", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]
