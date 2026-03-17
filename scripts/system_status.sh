#!/usr/bin/env bash
# System status report for Jarvis

echo "=== Jetson System Status ==="

# CPU
echo "CPU: $(nproc) cores"
if [ -f /proc/loadavg ]; then
    echo "Load: $(cut -d' ' -f1-3 /proc/loadavg)"
fi

# Memory
if command -v free &>/dev/null; then
    MEM=$(free -m | awk '/Mem:/ {printf "%.0f%% used (%dMB / %dMB)", $3/$2*100, $3, $2}')
    echo "Memory: $MEM"
fi

# Disk
DISK=$(df -h / | awk 'NR==2 {print $5 " used (" $3 " / " $2 ")"}')
echo "Disk: $DISK"

# GPU (Jetson)
if [ -f /sys/devices/gpu.0/load ]; then
    GPU_LOAD=$(cat /sys/devices/gpu.0/load)
    echo "GPU Load: $((GPU_LOAD / 10))%"
fi

# Temperature
if command -v sensors &>/dev/null; then
    TEMP=$(sensors 2>/dev/null | grep -oP '\+\d+\.\d+°C' | head -1)
    echo "Temperature: ${TEMP:-N/A}"
elif [ -f /sys/class/thermal/thermal_zone0/temp ]; then
    TEMP=$(cat /sys/class/thermal/thermal_zone0/temp)
    echo "Temperature: $((TEMP / 1000))°C"
fi

# Uptime
echo "Uptime: $(uptime -p 2>/dev/null || uptime)"

echo "==========================="
