# pg_dump and gpg come with the database image; curl is added for the upload.
FROM pgvector/pgvector:1.0.0-pg18
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --chmod=755 backup.sh restore.sh /usr/local/bin/
USER postgres
ENTRYPOINT []
CMD ["sh", "-c", "while true; do backup.sh || echo 'backup failed'; sleep 86400; done"]
