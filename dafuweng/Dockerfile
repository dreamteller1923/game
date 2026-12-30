FROM python:3.12-slim
WORKDIR /app
COPY engine.py bot.py server.py ./
COPY static ./static
RUN useradd -r app && mkdir /data && chown app /data
USER app
ENV MODE=cloud PORT=8221 DATA_DIR=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8221
CMD ["python", "server.py"]
