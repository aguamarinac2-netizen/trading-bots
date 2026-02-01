"""
MA20 Short Strategy Scanner (15-minute scan interval)
Monitors Binance Futures and detects when price crosses below 20 MA
"""

import os
import time
from datetime import datetime
import pandas as pd
from binance.client import Client
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Binance API credentials
API_KEY = os.getenv('BINANCE_API_KEY', '')
API_SECRET = os.getenv('BINANCE_API_SECRET', '')

# Strategy settings
MA_PERIOD = 20
KLINE_INTERVAL = Client.KLINE_INTERVAL_15MINUTE  # Check every 15 minutes
KLINE_LIMIT = 30  # Fetch enough candles for MA calculation
SCAN_INTERVAL = 900  # Scan every 15 minutes (900 seconds)
MIN_VOLUME_USDT = 1000000  # Minimum 24h volume in USDT


def get_binance_client():
    """Initialize Binance client."""
    return Client(API_KEY, API_SECRET)


def get_active_futures_symbols(client):
    """Get all active USDT perpetual futures with minimum volume."""
    exchange_info = client.futures_exchange_info()
    symbols = []

    # Get 24h volume data
    tickers = client.futures_ticker()
    volume_dict = {t['symbol']: float(t['quoteVolume']) for t in tickers}

    for symbol_info in exchange_info['symbols']:
        if (symbol_info['status'] == 'TRADING' and
            symbol_info['contractType'] == 'PERPETUAL' and
            symbol_info['quoteAsset'] == 'USDT'):

            symbol = symbol_info['symbol']
            volume_24h = volume_dict.get(symbol, 0)

            # Filter by minimum volume
            if volume_24h >= MIN_VOLUME_USDT:
                symbols.append(symbol)

    return symbols


def calculate_ma(data, period):
    """Calculate Simple Moving Average."""
    return data.rolling(window=period).mean()


def get_klines(client, symbol):
    """Fetch recent kline data for a symbol."""
    try:
        klines = client.futures_klines(
            symbol=symbol,
            interval=KLINE_INTERVAL,
            limit=KLINE_LIMIT
        )

        df = pd.DataFrame(klines, columns=[
            'open_time', 'open', 'high', 'low', 'close', 'volume',
            'close_time', 'quote_volume', 'trades', 'taker_buy_base',
            'taker_buy_quote', 'ignore'
        ])

        df['close'] = pd.to_numeric(df['close'])
        df['open_time'] = pd.to_datetime(df['open_time'], unit='ms')

        return df
    except Exception as e:
        print(f"Error fetching {symbol}: {e}")
        return None


def check_ma_cross_below(df):
    """
    Check if a BEARISH candle is completely below MA20 after previous candle was above.
    INTERPRETACIÓN A:
    1. Current candle is bearish (close < open) - vela bajista/roja
    2. Current OPEN < MA20 - toda la vela está por debajo
    3. Current CLOSE < MA20 - toda la vela está por debajo
    4. Previous candle closed >= MA20 - confirma que hubo cruce desde arriba
    This ensures the bearish candle is fully below MA20 after crossing down.
    """
    if df is None or len(df) < MA_PERIOD + 2:
        return False

    # Calculate MA20
    df['ma20'] = calculate_ma(df['close'], MA_PERIOD)
    
    # Add open price to dataframe
    df['open'] = pd.to_numeric(df['open'])

    # Get current candle data (last completed candle)
    current_open = df['open'].iloc[-1]
    current_close = df['close'].iloc[-1]
    current_ma20 = df['ma20'].iloc[-1]
    
    # Get previous candle data
    prev_close = df['close'].iloc[-2]
    prev_ma20 = df['ma20'].iloc[-2]
    
    # INTERPRETACIÓN A CONDITIONS:
    # 1. Bearish candle (close < open)
    is_bearish = current_close < current_open
    
    # 2. Current OPEN below MA20 (entire candle below)
    open_below_ma = current_open < current_ma20
    
    # 3. Current CLOSE below MA20 (entire candle below)
    close_below_ma = current_close < current_ma20
    
    # 4. Previous candle was at or above MA20 (confirms cross from above)
    prev_above_ma = prev_close >= prev_ma20
    
    # All four conditions must be true for signal
    if is_bearish and open_below_ma and close_below_ma and prev_above_ma:
        return True
    
    return False


def scan_for_signals(client, symbols):
    """Scan all symbols for MA20 cross below signals."""
    signals = []

    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Scanning {len(symbols)} symbols for MA20 cross below...")

    for i, symbol in enumerate(symbols):
        # Show progress
        if (i + 1) % 50 == 0:
            print(f"  Progress: {i + 1}/{len(symbols)}")

        df = get_klines(client, symbol)

        if check_ma_cross_below(df):
            current_price = df['close'].iloc[-1]
            ma20 = df['ma20'].iloc[-1]

            signal = {
                'symbol': symbol,
                'price': current_price,
                'ma20': ma20,
                'time': datetime.now(),
                'below_pct': ((current_price - ma20) / ma20) * 100
            }
            signals.append(signal)
            print(f"\n⚠️  SIGNAL DETECTED: {symbol}")
            print(f"    Price: ${current_price:.4f}")
            print(f"    MA20: ${ma20:.4f}")
            print(f"    Below MA by: {signal['below_pct']:.2f}%")

    return signals


def wait_for_next_candle_close():
    """Wait until the next 15-minute candle closes (00, 15, 30, 45 minutes)."""
    from datetime import timedelta

    now = datetime.now()

    # Calculate minutes until next 15-minute mark
    current_minute = now.minute
    minutes_past = current_minute % 15
    minutes_until_next = 15 - minutes_past if minutes_past > 0 else 15

    # Calculate next scan time
    next_scan = now.replace(second=0, microsecond=0) + timedelta(minutes=minutes_until_next)

    # Calculate wait time and ensure it's never negative
    wait_seconds = (next_scan - datetime.now()).total_seconds()
    wait_seconds = max(0, wait_seconds)  # Never sleep negative

    return next_scan, wait_seconds


def main():
    """Main scanner loop."""
    print("=" * 70)
    print("      MA20 SHORT STRATEGY SCANNER")
    print("      Synced to 15-Minute Candle Closes")
    print("      Scans at: 00:00, 00:15, 00:30, 00:45, etc.")
    print("=" * 70)

    # Initialize client
    client = get_binance_client()

    # Test connection
    try:
        client.futures_ping()
        print("\n[OK] Connected to Binance Futures")
    except Exception as e:
        print(f"\n[ERROR] Could not connect to Binance: {e}")
        return

    # Get symbols to monitor
    print("\n[INFO] Fetching active futures symbols...")
    symbols = get_active_futures_symbols(client)
    print(f"[OK] Monitoring {len(symbols)} symbols with sufficient volume")
    print(f"[INFO] Minimum 24h volume: ${MIN_VOLUME_USDT:,.0f}")
    print(f"[INFO] Timeframe: 15-minute candles")
    print(f"[INFO] MA Period: {MA_PERIOD}")
    print(f"[INFO] Detection: MA20 cross below on closed candle")

    print("\n" + "=" * 70)
    print("Syncing with 15-minute candle closes...")
    print("=" * 70)

    # Main loop
    first_run = True
    while True:
        try:
            # Wait for next 15-minute mark
            next_scan, wait_seconds = wait_for_next_candle_close()

            if first_run:
                print(f"\n⏰ Current time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                print(f"⏰ Next scan at: {next_scan.strftime('%Y-%m-%d %H:%M:%S')}")
                print(f"⏰ Waiting {int(wait_seconds)} seconds ({wait_seconds/60:.1f} minutes)...")
                first_run = False

            # Wait until next candle close (ensure non-negative)
            if wait_seconds > 0:
                time.sleep(wait_seconds)

            # Small delay to ensure candle is closed
            time.sleep(2)

            print(f"\n{'=' * 70}")
            print(f"🔍 SCANNING at {datetime.now().strftime('%H:%M:%S')}")
            print(f"{'=' * 70}")

            # Scan for signals
            signals = scan_for_signals(client, symbols)

            if signals:
                print(f"\n{'=' * 70}")
                print(f"  ⚠️  FOUND {len(signals)} COINS THAT CROSSED BELOW MA20")
                print(f"{'=' * 70}")

                for signal in signals:
                    print(f"\n{signal['symbol']}:")
                    print(f"  Price: ${signal['price']:.4f}")
                    print(f"  MA20: ${signal['ma20']:.4f}")
                    print(f"  Below by: {signal['below_pct']:.2f}%")
                    print(f"  Time: {signal['time'].strftime('%H:%M:%S')}")

                # Save signals to file for executor
                save_signals_to_file(signals)
            else:
                print(f"\n✅ No coins crossed below MA20 in this candle")

            # Show next scan time
            next_scan, wait_seconds = wait_for_next_candle_close()
            print(f"\n⏰ Next scan at: {next_scan.strftime('%H:%M:%S')} ({wait_seconds/60:.1f} minutes from now)")
            print(f"{'=' * 70}\n")

        except KeyboardInterrupt:
            print("\n\n[INFO] Scanner stopped by user.")
            break
        except Exception as e:
            print(f"\n[ERROR] Scan error: {e}")
            print("Retrying at next 15-minute mark...")
            next_scan, wait_seconds = wait_for_next_candle_close()
            print(f"Next attempt at: {next_scan.strftime('%H:%M:%S')}")
            if wait_seconds > 0:
                time.sleep(wait_seconds)


def save_signals_to_file(signals):
    """Save detected signals to a file for the executor."""
    with open('signals.txt', 'a') as f:
        for signal in signals:
            f.write(f"{signal['time'].strftime('%Y-%m-%d %H:%M:%S')},{signal['symbol']},{signal['price']},{signal['ma20']}\n")
    print(f"\n[INFO] Signals saved to signals.txt")


if __name__ == "__main__":
    main()
