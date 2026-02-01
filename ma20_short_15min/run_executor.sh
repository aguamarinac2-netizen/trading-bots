#!/bin/bash
cd /home/ubuntu/trading-bots/ma20_short_15min
source venv/bin/activate
export PYTHONUNBUFFERED=1
python -u executor.py
