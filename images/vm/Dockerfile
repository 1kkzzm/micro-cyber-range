# Node VM nhẹ (issue #91 / A18): QEMU chạy TRONG container, guest = CirrOS (kernel Linux đầy đủ, ~20 MB).
# Orchestrator gắn ethN vào netns của container như mọi node khác; entrypoint nối ethN <-> tapN của QEMU
# bằng tc mirred (L2 trong suốt) và cấu hình IP/route BÊN TRONG guest qua seed NoCloud.
# Có /dev/kvm thì chạy KVM, không có thì tự rơi về TCG (chậm hơn nhiều). Xem docs/04 §11.

# --- Stage 1: tải guest (ghim SHA256) + lấy kernel/initrd ra để boot thẳng (patch-guest.sh) -----------
FROM alpine:3.21 AS guest
# Lấy từ https://download.cirros-cloud.net/0.6.3/SHA256SUMS
ARG CIRROS_VERSION=0.6.3
ARG CIRROS_SHA256=7d6355852aeb6dbcd191bcda7cd74f1536cfe5cbf8a10495a7283a8396e4b75b
RUN apk add --no-cache qemu-img e2fsprogs-extra sfdisk jq cpio gzip
RUN wget -q -O /base.qcow2 \
      "https://download.cirros-cloud.net/${CIRROS_VERSION}/cirros-${CIRROS_VERSION}-x86_64-disk.img" \
 && echo "${CIRROS_SHA256}  /base.qcow2" | sha256sum -c -
COPY patch-guest.sh /patch-guest.sh
RUN sh /patch-guest.sh

# --- Stage 2: runtime ----------------------------------------------------------------------------------
FROM alpine:3.21
RUN apk add --no-cache bash coreutils jq iproute2 qemu-system-x86_64 qemu-img xorriso socat
COPY --from=guest /out/ /vm/
RUN chmod 0444 /vm/*
COPY entrypoint.sh vm-console /usr/local/bin/
RUN chmod 0755 /usr/local/bin/entrypoint.sh /usr/local/bin/vm-console

LABEL org.opencontainers.image.title="cyberrange/vm"
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
