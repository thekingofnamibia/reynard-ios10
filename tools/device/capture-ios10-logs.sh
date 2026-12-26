#!/bin/bash
# Capture iPad syslog and crash reports for Reynard iOS 10 debugging.
#
# Usage:
#   tools/device/capture-ios10-logs.sh [--out DIR] [--udid UDID]
#                                      [--duration SECONDS] [--match TEXT]
#
# Environment:
#   LIBIDEVICE_BIN  Directory with idevicesyslog/idevicecrashreport/ideviceinfo
#                   (default: search PATH).
#
# The script keeps crash reports on the device (-k) and saves them under
# DIR/crash. Syslog is saved to DIR/syslog-<timestamp>.log.
# On Windows Git Bash, set LIBIDEVICE_BIN to the folder that contains
# idevicesyslog.exe and the other libimobiledevice tools.

set -euo pipefail

OUT="${HOME:-.}/reynard-ios10-logs"
UDID=""
DURATION=""
MATCH=""

usage() {
	sed -n '2,16p' "$0"
}

while [ $# -gt 0 ]; do
	case "$1" in
		--out)
			OUT="$2"
			shift 2
			;;
		--udid)
			UDID="$2"
			shift 2
			;;
		--duration)
			DURATION="$2"
			shift 2
			;;
		--match)
			MATCH="$2"
			shift 2
			;;
		-h|--help)
			usage
			exit 0
			;;
		*)
			echo "Unknown argument: $1" >&2
			usage >&2
			exit 2
			;;
	esac
done

find_tool() {
	local name="$1"
	if [ -n "${LIBIDEVICE_BIN:-}" ] && [ -x "$LIBIDEVICE_BIN/$name" ]; then
		echo "$LIBIDEVICE_BIN/$name"
		return 0
	fi
	if command -v "$name" >/dev/null 2>&1; then
		command -v "$name"
		return 0
	fi
	return 1
}

SYSLOG="$(find_tool idevicesyslog || true)"
CRASH="$(find_tool idevicecrashreport || true)"
INFO="$(find_tool ideviceinfo || true)"
if [ -z "$SYSLOG" ] && [ -z "$CRASH" ]; then
	echo "No libimobiledevice tools found." >&2
	echo "Install libimobiledevice (idevicesyslog, idevicecrashreport, ideviceinfo) or set LIBIDEVICE_BIN." >&2
	exit 1
fi

mkdir -p "$OUT/crash"
STAMP="$(date +%Y%m%d-%H%M%S)"
UDID_ARGS=()
if [ -n "$UDID" ]; then
	UDID_ARGS=(-u "$UDID")
fi

if [ -n "$INFO" ]; then
	echo "=== device info ==="
	"$INFO" "${UDID_ARGS[@]}" > "$OUT/device-info-$STAMP.txt" || true
fi

if [ -n "$CRASH" ]; then
	echo "=== crash reports ==="
	"$CRASH" "${UDID_ARGS[@]}" -k -e "$OUT/crash" || true
fi

if [ -n "$SYSLOG" ]; then
	LOG="$OUT/syslog-$STAMP.log"
	echo "=== syslog: $LOG ==="
	SYSLOG_ARGS=(--no-colors "${UDID_ARGS[@]}")
	if [ -n "$MATCH" ]; then
		SYSLOG_ARGS+=(-m "$MATCH")
	fi
	if [ -n "$DURATION" ]; then
		echo "Capturing for $DURATION seconds."
		if command -v timeout >/dev/null 2>&1; then
			timeout "$DURATION" "$SYSLOG" "${SYSLOG_ARGS[@]}" > "$LOG" || true
		else
			"$SYSLOG" "${SYSLOG_ARGS[@]}" > "$LOG" &
			PID=$!
			sleep "$DURATION"
			kill "$PID" 2>/dev/null || true
		fi
	else
		echo "Press Ctrl+C to stop."
		"$SYSLOG" "${SYSLOG_ARGS[@]}" | tee "$LOG"
	fi
fi

echo "Logs saved in $OUT"
