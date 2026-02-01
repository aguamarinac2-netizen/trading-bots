#!/bin/bash
echo "======================================================================"
echo "      MA20 SHORT STRATEGY BOT - 15-MINUTE SCAN INTERVAL"
echo "======================================================================"
echo ""

cd /home/ubuntu/trading-bots/ma20_short_15min

# Activate virtual environment
source venv/bin/activate

echo "Starting Scanner and Executor..."
echo ""

# Start scanner in background
echo "[1/2] Starting Scanner..."
python scanner.py &
SCANNER_PID=$!
echo "Scanner started with PID: $SCANNER_PID"

sleep 3

# Start executor in background
echo "[2/2] Starting Executor..."
python executor.py &
EXECUTOR_PID=$!
echo "Executor started with PID: $EXECUTOR_PID"

echo ""
echo "======================================================================"
echo "Bot is now running!"
echo ""
echo "Scanner PID: $SCANNER_PID"
echo "Executor PID: $EXECUTOR_PID"
echo ""
echo "To stop the bot:"
echo "  kill $SCANNER_PID $EXECUTOR_PID"
echo ""
echo "Or press Ctrl+C to stop this script"
echo "======================================================================"

# Wait for processes
wait
