#!/usr/bin/env bash
cd "$(dirname "$0")"
source .venv/bin/activate

if [ "$1" = "sim" ]; then
    python3 data_logger.py --mode sim --step 300 --live
else
    PORT=$(ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null | head -n 1)
    PORT=${PORT:-/dev/ttyACM0}
    python3 data_logger.py --mode serial --port "$PORT" --baud 9600 --live
fi
