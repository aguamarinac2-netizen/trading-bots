"""
MA20 Short Strategy Executor
Automatically executes SHORT trades when scanner detects MA20 cross below
"""

import os
import time
from datetime import datetime
from binance.client import Client
from binance.exceptions import BinanceAPIException
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Binance API credentials
API_KEY = os.getenv('BINANCE_API_KEY', '')
API_SECRET = os.getenv('BINANCE_API_SECRET', '')

# Trading parameters
POSITION_SIZE_USDT = 30  # $30 USD per trade
STOP_LOSS_USDT = 5  # $5 stop loss
TAKE_PROFIT_USDT = 5  # $5 take profit
LEVERAGE = 10  # 10x leverage for futures

# Risk management
MAX_OPEN_POSITIONS = 5  # Maximum number of concurrent positions
COOLDOWN_MINUTES = 60  # Don't trade same symbol within 60 minutes


class TradeExecutor:
    def __init__(self):
        self.client = Client(API_KEY, API_SECRET)
        self.active_positions = {}
        self.trade_history = []
        self.cooldown_tracker = {}  # Track when we last traded each symbol

    def connect(self):
        """Test connection to Binance Futures."""
        try:
            self.client.futures_ping()
            print("[OK] Connected to Binance Futures")
            return True
        except Exception as e:
            print(f"[ERROR] Connection failed: {e}")
            return False

    def set_leverage(self, symbol, leverage):
        """Set leverage for a symbol."""
        try:
            self.client.futures_change_leverage(symbol=symbol, leverage=leverage)
            return True
        except BinanceAPIException as e:
            if e.code == -4028:  # Leverage not changed
                return True
            print(f"[WARNING] Could not set leverage for {symbol}: {e}")
            return False

    def get_symbol_precision(self, symbol):
        """Get price and quantity precision for a symbol."""
        try:
            info = self.client.futures_exchange_info()
            for s in info['symbols']:
                if s['symbol'] == symbol:
                    price_precision = 0
                    quantity_precision = 0

                    for f in s['filters']:
                        if f['filterType'] == 'PRICE_FILTER':
                            tick_size = float(f['tickSize'])
                            price_precision = len(str(tick_size).rstrip('0').split('.')[-1])
                        elif f['filterType'] == 'LOT_SIZE':
                            step_size = float(f['stepSize'])
                            quantity_precision = len(str(step_size).rstrip('0').split('.')[-1])

                    return price_precision, quantity_precision
        except Exception as e:
            print(f"[ERROR] Could not get precision for {symbol}: {e}")
        return 2, 3  # Default precision

    def calculate_quantity(self, symbol, entry_price):
        """Calculate quantity based on position size and leverage."""
        # With leverage, we can control more with less
        notional_value = POSITION_SIZE_USDT * LEVERAGE
        quantity = notional_value / entry_price

        # Round to symbol's quantity precision
        _, qty_precision = self.get_symbol_precision(symbol)
        quantity = round(quantity, qty_precision)

        return quantity

    def check_cooldown(self, symbol):
        """Check if symbol is in cooldown period."""
        if symbol in self.cooldown_tracker:
            time_since_trade = (datetime.now() - self.cooldown_tracker[symbol]).total_seconds() / 60
            if time_since_trade < COOLDOWN_MINUTES:
                return False, COOLDOWN_MINUTES - time_since_trade
        return True, 0

    def place_short_order(self, symbol, entry_price):
        """Place a SHORT market order with stop loss and take profit."""
        try:
            # Check if we can trade this symbol
            can_trade, cooldown_remaining = self.check_cooldown(symbol)
            if not can_trade:
                print(f"[SKIP] {symbol} is in cooldown ({cooldown_remaining:.0f} min remaining)")
                return None

            # Check max positions limit
            if len(self.active_positions) >= MAX_OPEN_POSITIONS:
                print(f"[SKIP] Maximum positions ({MAX_OPEN_POSITIONS}) reached")
                return None

            # Set leverage
            if not self.set_leverage(symbol, LEVERAGE):
                print(f"[ERROR] Could not set leverage for {symbol}")
                return None

            # Calculate quantity
            quantity = self.calculate_quantity(symbol, entry_price)

            if quantity <= 0:
                print(f"[ERROR] Invalid quantity calculated for {symbol}")
                return None

            # Get precision for prices
            price_precision, _ = self.get_symbol_precision(symbol)

            # Calculate stop loss and take profit prices
            # For SHORT: SL is ABOVE entry, TP is BELOW entry
            stop_loss_price = entry_price + (STOP_LOSS_USDT / quantity)
            take_profit_price = entry_price - (TAKE_PROFIT_USDT / quantity)

            # Round prices
            stop_loss_price = round(stop_loss_price, price_precision)
            take_profit_price = round(take_profit_price, price_precision)

            print(f"\n{'='*70}")
            print(f"EXECUTING SHORT TRADE: {symbol}")
            print(f"{'='*70}")
            print(f"Entry Price: ${entry_price:.{price_precision}f}")
            print(f"Quantity: {quantity}")
            print(f"Position Size: ${POSITION_SIZE_USDT} USDT (with {LEVERAGE}x leverage)")
            print(f"Stop Loss: ${stop_loss_price:.{price_precision}f} (+${STOP_LOSS_USDT})")
            print(f"Take Profit: ${take_profit_price:.{price_precision}f} (-${TAKE_PROFIT_USDT})")

            # Place market SHORT order
            order = self.client.futures_create_order(
                symbol=symbol,
                side='SELL',
                type='MARKET',
                quantity=quantity,
                leverage=LEVERAGE
            )

            print(f"[OK] Market order placed: Order ID {order['orderId']}")

            # Place stop loss order (STOP_MARKET)
            sl_order = self.client.futures_create_order(
                symbol=symbol,
                side='BUY',  # BUY to close SHORT
                type='STOP_MARKET',
                stopPrice=stop_loss_price,
                closePosition=True
            )

            print(f"[OK] Stop Loss set at ${stop_loss_price:.{price_precision}f}")

            # Place take profit order (TAKE_PROFIT_MARKET)
            tp_order = self.client.futures_create_order(
                symbol=symbol,
                side='BUY',  # BUY to close SHORT
                type='TAKE_PROFIT_MARKET',
                stopPrice=take_profit_price,
                closePosition=True
            )

            print(f"[OK] Take Profit set at ${take_profit_price:.{price_precision}f}")
            print(f"{'='*70}\n")

            # Track position
            self.active_positions[symbol] = {
                'entry_price': entry_price,
                'quantity': quantity,
                'entry_time': datetime.now(),
                'stop_loss': stop_loss_price,
                'take_profit': take_profit_price,
                'order_id': order['orderId'],
                'sl_order_id': sl_order['orderId'],
                'tp_order_id': tp_order['orderId']
            }

            # Add to cooldown
            self.cooldown_tracker[symbol] = datetime.now()

            # Log trade
            self.log_trade(symbol, entry_price, quantity, stop_loss_price, take_profit_price)

            return order

        except BinanceAPIException as e:
            print(f"[ERROR] Binance API error for {symbol}: {e}")
            return None
        except Exception as e:
            print(f"[ERROR] Unexpected error for {symbol}: {e}")
            return None

    def check_positions(self):
        """Check and update status of active positions."""
        try:
            positions = self.client.futures_position_information()

            for symbol in list(self.active_positions.keys()):
                for pos in positions:
                    if pos['symbol'] == symbol:
                        position_amt = float(pos['positionAmt'])

                        # If position is closed (amount = 0)
                        if position_amt == 0:
                            print(f"[INFO] Position closed: {symbol}")

                            # Check if it was TP or SL
                            entry_info = self.active_positions[symbol]
                            pnl = float(pos['unRealizedProfit'])

                            if pnl > 0:
                                print(f"[WIN] Take Profit hit! PnL: ${pnl:.2f}")
                            else:
                                print(f"[LOSS] Stop Loss hit! PnL: ${pnl:.2f}")

                            # Remove from active positions
                            del self.active_positions[symbol]

        except Exception as e:
            print(f"[ERROR] Error checking positions: {e}")

    def log_trade(self, symbol, entry, quantity, sl, tp):
        """Log trade to file."""
        with open('trades_log.txt', 'a') as f:
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            f.write(f"{timestamp},{symbol},{entry},{quantity},{sl},{tp}\n")

    def display_status(self):
        """Display current status of active positions."""
        if not self.active_positions:
            return

        print(f"\n{'='*70}")
        print(f"ACTIVE POSITIONS: {len(self.active_positions)}/{MAX_OPEN_POSITIONS}")
        print(f"{'='*70}")

        for symbol, info in self.active_positions.items():
            elapsed = (datetime.now() - info['entry_time']).total_seconds() / 60
            print(f"\n{symbol}:")
            print(f"  Entry: ${info['entry_price']:.4f}")
            print(f"  Quantity: {info['quantity']}")
            print(f"  Stop Loss: ${info['stop_loss']:.4f}")
            print(f"  Take Profit: ${info['take_profit']:.4f}")
            print(f"  Time: {elapsed:.0f} minutes ago")

        print(f"{'='*70}\n")


def read_signals_file():
    """Read new signals from the signals file."""
    if not os.path.exists('signals.txt'):
        return []

    signals = []
    try:
        with open('signals.txt', 'r') as f:
            lines = f.readlines()

        for line in lines:
            parts = line.strip().split(',')
            if len(parts) >= 3:
                signals.append({
                    'time': parts[0],
                    'symbol': parts[1],
                    'price': float(parts[2])
                })

        # Clear the file after reading
        open('signals.txt', 'w').close()

    except Exception as e:
        print(f"[ERROR] Could not read signals file: {e}")

    return signals


def main():
    """Main executor loop."""
    print("=" * 70)
    print("      MA20 SHORT STRATEGY EXECUTOR")
    print("      Automated Trading Bot - SHORT when price crosses below MA20")
    print("=" * 70)
    print(f"\nTrading Parameters:")
    print(f"  Position Size: ${POSITION_SIZE_USDT} USDT")
    print(f"  Leverage: {LEVERAGE}x")
    print(f"  Stop Loss: ${STOP_LOSS_USDT}")
    print(f"  Take Profit: ${TAKE_PROFIT_USDT}")
    print(f"  Max Positions: {MAX_OPEN_POSITIONS}")
    print(f"  Cooldown: {COOLDOWN_MINUTES} minutes")
    print("=" * 70)

    # Initialize executor
    executor = TradeExecutor()

    # Connect
    if not executor.connect():
        print("[FATAL] Could not connect to Binance. Exiting.")
        return

    print("\n[OK] Executor is running...")
    print("[INFO] Waiting for signals from scanner...")
    print("[INFO] Make sure scanner.py is running in another terminal!")
    print("\nPress Ctrl+C to stop\n")

    # Main loop
    while True:
        try:
            # Read new signals
            signals = read_signals_file()

            if signals:
                print(f"\n[SIGNAL] Received {len(signals)} new signal(s)")

                for signal in signals:
                    print(f"\nProcessing: {signal['symbol']} @ ${signal['price']}")
                    executor.place_short_order(signal['symbol'], signal['price'])
                    time.sleep(2)  # Small delay between orders

            # Check status of active positions
            executor.check_positions()

            # Display status every loop
            if executor.active_positions:
                executor.display_status()

            # Wait before next check
            time.sleep(10)

        except KeyboardInterrupt:
            print("\n\n[INFO] Executor stopped by user.")
            if executor.active_positions:
                print(f"\n[WARNING] You have {len(executor.active_positions)} active positions!")
                print("Please manage them manually or restart the executor.")
            break
        except Exception as e:
            print(f"\n[ERROR] Executor error: {e}")
            time.sleep(10)


if __name__ == "__main__":
    main()
