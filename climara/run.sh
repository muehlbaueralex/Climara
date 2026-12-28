#!/usr/bin/with-contenv bashio
# Legacy shim: service now runs via s6-overlay (rootfs/etc/s6-overlay/s6-rc.d/climara/run).
exec /etc/s6-overlay/s6-rc.d/climara/run
