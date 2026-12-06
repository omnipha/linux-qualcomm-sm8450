#!/usr/bin/env bash
# Robust fastboot runner for the realme GT 2 Pro bootloader.
#
# Problem this solves: after some fastboot invocations the device keeps
# enumerating (18d1:d00d, "b45e5986 fastboot") but every bulk transfer hangs
# ("Cannot send after transport endpoint shutdown" / USBDEVFS_BULK blocks).
# Toggling the USB "authorized" flag re-enumerates the endpoint and makes the
# bootloader answer again.
#
# usage: fbexec.sh <logfile> <fastboot args...>
#   exits 0 when the command reported OKAY/success, 1 otherwise.
set -u

LOG="$1"; shift

log() { echo "$(date -Is) $*" >>"$LOG"; }

usb_reset() {
	sudo sh -c 'echo 0 > /sys/bus/usb/devices/1-1/authorized' >/dev/null 2>&1
	sleep 3
	sudo sh -c 'echo 1 > /sys/bus/usb/devices/1-1/authorized' >/dev/null 2>&1
	sleep 6
}

device_present() {
	timeout 6 fastboot devices 2>/dev/null | grep -q .
}

for attempt in $(seq 1 12); do
	pkill -9 -x fastboot >/dev/null 2>&1
	sleep 1

	if ! device_present; then
		log "attempt $attempt: device not visible, waiting"
		sleep 4
		continue
	fi

	log "attempt $attempt: fastboot $*"
	out="$(timeout 45 fastboot "$@" 2>&1)"
	rc=$?
	pkill -9 -x fastboot >/dev/null 2>&1
	echo "$out" >>"$LOG"

	if [ "$rc" -eq 0 ] && echo "$out" | grep -qiE "OKAY|setting current slot|successfully|Sending|total time"; then
		log "attempt $attempt: SUCCESS"
		exit 0
	fi

	log "attempt $attempt: rc=$rc, resetting USB endpoint"
	usb_reset
done

log "FAILED after all attempts: fastboot $*"
exit 1
