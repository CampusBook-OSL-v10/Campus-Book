# OWNER: Amna Durrani (F2024266095) - Sprint 2
# Build stage: compile campusbookd. Run stage: only the binary and netcat (for the healthcheck).
FROM debian:bookworm-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends g++ make && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY core/ .
RUN make

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends netcat-openbsd && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --no-create-home app && mkdir -p /run/campusbook && chown app /run/campusbook
COPY --from=build /src/campusbookd /usr/local/bin/campusbookd
USER app
# The socket lives in /run/campusbook, a volume shared with the backend container.
# 0666 is acceptable because only these two containers mount that volume.
CMD ["campusbookd", "--socket", "/run/campusbook/core.sock", "--socket-mode", "0666", "--workers", "8"]
