# Caddy with one extra module, per-address request limits (Apache-2.0), pinned to a commit.
FROM caddy:2-builder-alpine@sha256:9b3b78b3c3217d80a9c3b1ed0bef225f88a08b13b6ab49d2acb9c25236ce2d8b AS build
RUN xcaddy build v2.11.9 \
 --with github.com/mholt/caddy-ratelimit@5625512f24f6f59d6f64fb3aafe5eecff0b286db \
 --replace golang.org/x/net=golang.org/x/net@v0.64.0 \
 --replace github.com/klauspost/compress=github.com/klauspost/compress@v1.20.2 \
 && (setcap -r /usr/bin/caddy || true)
# Without the file capability, the program also starts in a container that drops every capability.

FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
RUN apk upgrade --no-cache && mkdir -p /data /config && chown -R 1000:1000 /data /config
COPY --from=build /usr/bin/caddy /usr/bin/caddy
USER 1000:1000
