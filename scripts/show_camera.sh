#!/usr/bin/env bash
# Show front gate camera RTSP stream
# Uses ffplay (from ffmpeg) to display the stream

RTSP_URL="${1:-rtsp://192.168.1.100:554/stream1}"

echo "Opening camera stream: $RTSP_URL"

if command -v ffplay &>/dev/null; then
    ffplay -fflags nobuffer -flags low_delay -framedrop \
        -window_title "Front Gate Camera" \
        "$RTSP_URL" 2>/dev/null &
    echo "Camera stream opened (PID: $!)"
elif command -v vlc &>/dev/null; then
    vlc --no-audio "$RTSP_URL" &
    echo "Camera stream opened with VLC (PID: $!)"
else
    echo "No video player found. Install ffmpeg or vlc."
    exit 1
fi
