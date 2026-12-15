FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir /data && chown 10001:10001 /data
COPY messenger ./messenger
USER 10001:10001
ENTRYPOINT ["python","-B","-m","messenger","/run/private/service.json","--bind","0.0.0.0","--db","/data/notices.sqlite"]
