import datetime
import time
import configparser
import random
import logging
import smtplib
from email.mime.text import MIMEText
from iqoptionapi.stable_api import IQ_Option
from iqoptionapi.constants import ACTIVES as TRADABLE_ACTIVES
import pandas as pd
import os
from Report_Processor import ReportProcessor

class TradingBot:
    def __init__(self):
        self.direction = None
        self.config = self.load_config()
        try:
            self.email = os.getenv('IQO_EMAIL', self.config['IQOption']['email'])
            self.password = os.getenv('IQO_PASSWORD', self.config['IQOption']['password'])
            self.account_type = self.config['IQOption']['accountType']
            self.global_amount = float(self.config['Trading']['amount'])
            self.martingale = float(self.config['Trading']['martingale'])
            self.total_profit = 0
            if self.account_type == 'PRACTICE':
                self.demo_balance = float(self.config['Trading']['demo_initial_balance'])

            self.short_period = int(self.config['Trading']['short_period'])
            self.long_period = int(self.config['Trading']['long_period'])
            self.strategy = self.config['Trading']['default_strategy']
            self.pair = None
            self.duration = int(self.config['Trading']['duration'])


            # Determine if running in Docker or Windows
            mode = os.getenv('MODE', 'windows')

            if mode == 'docker':
                self.excel_directory = '/app/REPORTING'
                self.log_directory = '/app/Logging'
            else:
                self.excel_directory = self.config['Paths']['excel_directory']
                self.log_directory = self.config['Paths']['log_directory']

            # Initialize top assets dynamically
            self.top_assets = [value for key, value in self.config['top_assets'].items()]

            # Ensure directories exist
            os.makedirs(self.excel_directory, exist_ok=True)
            os.makedirs(self.log_directory, exist_ok=True)

            # Initialize logging
            random_number = random.randint(1000, 9999)
            # Initialize logging with a unique log file name
            log_file = os.path.join(self.log_directory, f'trading_log_{random_number}.log')
            handlers = [
                logging.FileHandler(log_file),
                logging.StreamHandler()
            ]
            logging.basicConfig(level=logging.INFO,
                                format='%(asctime)s - %(levelname)s - %(message)s',
                                handlers=handlers)

            self.report_processor = ReportProcessor(self.excel_directory)

            self.connect_api()

        except KeyError as e:
            raise KeyError(f"Missing key in config.ini: {e}")

    def load_windows_environment(self,config):
        config.read('config.ini')
        mode = config['Environment']['mode']
        # Construct the filename based on mode
        config_filename = f'config-{mode.lower()}.ini'
        # Read configuration from the constructed filename
        config.read(config_filename)

    def load_docker_environment(self,config):
        config_file = os.getenv('CONFIG_FILE', 'config.ini')
        if os.path.exists(config_file):
            return config.read(config_file)
        else:
            raise FileNotFoundError(f"Configuration file {config_file} not found.")

    def load_config(self):
        # Load configuration from a file
        config = configparser.ConfigParser()
        mode = os.getenv('MODE', 'windows')
        if mode == 'docker':
            self.load_docker_environment(config)
        else:
            self.load_windows_environment(config)
        return config

    def init_favorite_asset(self):

        if self.pair is not None and self.is_pair_open(self.pair):
            return self.pair
        elif self.pair is None or (self.pair is not None and not self.is_pair_open(self.pair)):

            logging.info("Initializing favorite asset...")
            for top_asset in self.top_assets:
                if self.is_pair_open(top_asset):
                    logging.info(f"Top asset {top_asset} is open.")
                    return top_asset
                else:
                    logging.info(f"Top asset {top_asset} is not open. Fetching available pairs with payouts.")

            # Check for OTC versions of top assets if no highest payout pair found
            for asset in self.top_assets:
                otc_pair = f"{asset}-OTC"
                if self.is_pair_open(otc_pair):
                    logging.info(f"No high payout pairs found. Selecting first available OTC pair: {otc_pair}")
                    return otc_pair

            # If no OTC version is open, pick the first available pair
            available_pairs = self.fetch_available_pairs_with_payouts()
            if available_pairs:
                logging.info(f"No OTC pairs available. Selecting first available pair: {available_pairs[0]}")
                return available_pairs[0]

            # If no top asset is open, check for the highest payout
            highest_payout_pair = self.get_highest_payout_pair()
            if highest_payout_pair:
                logging.info(f"No top assets are open. Highest payout pair is {highest_payout_pair}.")
                return highest_payout_pair

        logging.error("No suitable asset found.")
        return None

    def get_turbo_actives(self):
        try:
            init_v2 = self.api.get_all_init_v2()
            if init_v2 is None:
                return {}
            return init_v2.get("turbo", {}).get("actives", {})
        except Exception as e:
            logging.error(f"Error fetching turbo actives: {e}")
            return {}

    def clean_turbo_name(self, name):
        return name.replace("front.", "").removesuffix("-op")

    def is_turbo_open(self, active):
        now = time.time()
        enabled = active.get("enabled", True)
        suspended = active.get("is_suspended", False)
        in_schedule = any(start < now < end for start, end in active.get("schedule", []))
        return bool(enabled and not suspended and in_schedule)

    def fetch_available_pairs_with_payouts(self, max_retries=3, delay=2):
        for attempt in range(max_retries):
            try:
                actives = self.get_turbo_actives()
                available_pairs = []
                for active in actives.values():
                    pair = self.clean_turbo_name(active["name"])
                    if pair not in TRADABLE_ACTIVES:
                        continue
                    if self.is_turbo_open(active):
                        available_pairs.append(pair)
                logging.info(f"Available pairs: {available_pairs}")
                return available_pairs
            except Exception as e:
                logging.error(
                    f"Error fetching available pairs with payouts: {e}. Retrying in {delay} seconds... (Attempt {attempt + 1}/{max_retries})")
                time.sleep(delay)
        logging.error(f"Failed to fetch available pairs with payouts after {max_retries} attempts.")
        return []

    def get_payout(self, pair, max_retries=3, delay=5):
        for attempt in range(max_retries):
            try:
                actives = self.get_turbo_actives()
                for active in actives.values():
                    if self.clean_turbo_name(active["name"]) == pair:
                        payout = active.get("option", {}).get("profit", {}).get("commission")
                        logging.info(f"Payout for {pair}: {payout}")
                        return payout
                logging.warning(f"No payout information found for {pair}.")
                return None
            except Exception as e:
                logging.error(
                    f"Error fetching payout for {pair}: {e}. Retrying in {delay} seconds... (Attempt {attempt + 1}/{max_retries})")
                time.sleep(delay)
        logging.error(f"Failed to fetch payout for {pair} after {max_retries} attempts.")
        return None

    def get_highest_payout_pair(self, max_retries=3, delay=5):
        for attempt in range(max_retries):
            try:
                available_pairs = self.fetch_available_pairs_with_payouts()
                highest_payout = 0
                highest_payout_pair = None
                for pair in available_pairs:
                    payout = self.get_payout(pair)
                    if payout and payout > highest_payout:
                        highest_payout = payout
                        highest_payout_pair = pair
                if highest_payout_pair:
                    logging.info(f"Highest payout pair: {highest_payout_pair} with payout {highest_payout}")
                    return highest_payout_pair
            except Exception as e:
                logging.error(
                    f"Error fetching highest payout pair: {e}. Retrying in {delay} seconds... (Attempt {attempt + 1}/{max_retries})")
                time.sleep(delay)

        # If no high payout pairs found, log an error and return None
        logging.error(f"Failed to determine highest payout pair after {max_retries} attempts.")
        return None

    def is_pair_open(self, pair, max_retries=3, delay=5):
        for attempt in range(max_retries):
            try:
                actives = self.get_turbo_actives()
                for active in actives.values():
                    if self.clean_turbo_name(active["name"]) == pair:
                        is_open = self.is_turbo_open(active)
                        logging.info(f"Is pair {pair} open: {is_open}")
                        return is_open
                logging.info(f"Pair {pair} not found in turbo actives.")
                return False
            except Exception as e:
                logging.error(
                    f"Error checking if pair {pair} is open: {e}. Retrying in {delay} seconds... (Attempt {attempt + 1}/{max_retries})")
                time.sleep(delay)
        logging.error(f"Failed to determine if pair {pair} is open after {max_retries} attempts.")
        return False

    def connect_api(self):
        try:
            # Connect to the IQ Option API with a watchdog: the websocket API
            # can hang forever when IQ Option servers are unreachable (silent
            # network drops). Fail fast so restart policy + healthcheck act.
            import threading

            result = {}

            def do_connect():
                try:
                    self.api = IQ_Option(self.email, self.password)
                    result["value"] = self.api.connect()
                except Exception as e:
                    result["error"] = e

            conn_thread = threading.Thread(target=do_connect, daemon=True)
            conn_thread.start()
            conn_thread.join(timeout=90)

            if conn_thread.is_alive():
                raise RuntimeError("Timed out connecting to IQ Option after 90s")

            if "error" in result:
                raise result["error"]

            status, reason = result["value"]

            if not status:
                logging.error(f'Failed to connect: {reason}')
                raise RuntimeError(f'Failed to connect to IQ Option: {reason}')

            if reason == "2FA":
                logging.error("2FA is enabled but interactive input is unavailable in this environment")
                raise RuntimeError("2FA login required - not supported in headless mode")

            return True

        except RuntimeError:
            raise
        except Exception as e:
            logging.exception(f'Exception occurred while connecting: {e}')
            raise RuntimeError(f'Exception while connecting: {e}')

    def send_email(self, subject, body):
        # Function to send email notifications
        msg = MIMEText(body)
        msg['Subject'] = subject
        msg['From'] = self.smtp_user
        msg['To'] = self.notification_email

        try:
            with smtplib.SMTP_SSL(self.smtp_server, self.smtp_port) as server:
                server.login(self.smtp_user, self.smtp_password)
                server.sendmail(self.smtp_user, self.notification_email, msg.as_string())
            logging.info(f"Notification sent: {subject}")
        except Exception as e:
            logging.error(f"Failed to send email notification: {e}")

    def get_balance(self):
        if self.account_type == 'REAL':
            self.api.change_balance(self.account_type)
            return self.api.get_balance()
        elif self.account_type == 'PRACTICE':
            return self.demo_balance
        else:
            raise ValueError("Unsupported account type")

    def moving_average(self, data, period):
        return sum(data[-period:]) / period if len(data) >= period else 0

    def check_trade_result(self, trade_id, max_retries=3, retry_delay=2):
        retries = 0
        while retries < max_retries:
            try:
                profit = self.api.check_win_v2(trade_id, retry_delay)
                if profit is not None:
                    result = 'win' if profit > 0 else 'lose'
                    return result, profit
                else:
                    logging.warning("Failed to retrieve trade result, retrying...")
                    time.sleep(retry_delay)
            except Exception as e:
                logging.error(f"Error checking trade result: {e}, retrying...")
                time.sleep(retry_delay)
            retries += 1
        logging.error("Max retries exceeded, unable to retrieve trade result")
        return None, None

    def determine_trading_direction(self):
        """
        Determines the trading direction based on moving average crossover.
        """

        end_time = time.time()  # Current time
        size = max(self.short_period, self.long_period)  # Number of candlesticks needed

        try:
            # Fetch the candlestick data
            candles = self.api.get_candles(self.pair, self.duration * 60, size, end_time)

            # Check if we have enough data for analysis
            if len(candles) < size:
                logging.warning("Not enough data for analysis")
                return None

            # Extract the closing prices from the candles
            close_prices = [candle['close'] for candle in candles]

            # Calculate short and long moving averages
            short_ma = self.moving_average(close_prices, self.short_period)
            long_ma = self.moving_average(close_prices, self.long_period)

            # Determine the trading direction based on moving average crossover
            if short_ma > long_ma:
                direction = "call"  # Buy
            else:
                direction = "put"  # Sell

            logging.info(f"Trading direction determined: {direction}")
            return direction

        except Exception as e:
            logging.error(f"Error determining trading direction: {e}")
            return None

    def sleep_until_next_interval(self):
        """
        Sleeps until the start of the next interval based on the specified duration.
        """
        try:
            # Get the current time
            current_time = datetime.datetime.now()

            # Calculate the time for the start of the next interval
            next_interval = (current_time + datetime.timedelta(minutes=self.duration)).replace(second=0, microsecond=0)

            # Calculate the sleep duration
            sleep_duration = (next_interval - current_time).total_seconds()

            # Sleep until the next interval
            if sleep_duration > 0:
                logging.info(f"Sleeping for {sleep_duration} seconds until the next interval.")
                time.sleep(sleep_duration)
            else:
                logging.warning("Sleep duration is non-positive. Skipping sleep.")

        except Exception as e:
            logging.error(f"Error during sleep operation: {e}")

    def handle_trade_result(self, trade_id):
        """
        Handles the result of an already executed trade and adjusts the trading parameters accordingly.
        """
        logging.info(
            f"Handling result for trade with Trade ID {trade_id}. Direction: {self.direction}, Asset: {self.pair}, Amount: {self.global_amount}")

        # Wait for the trade to complete (duration + 10 seconds buffer)
        time.sleep(self.duration * 60 + 2)

        try:
            result, profit = self.check_trade_result(trade_id)

            if profit is not None:

                result_str = 'Win' if profit > 0 else 'Loss'

                logging.info(
                    f"Trade result: {result_str} for Trade ID {trade_id}.  Profit : {profit}. New Balance: {self.get_balance()} . Total profit : {self.total_profit} ")

                if profit < 0:

                    self.handle_loss(profit)

                else:

                    self.handle_win(profit)

                timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

                self.report_processor.log_trade_result(trade_id, self.direction, self.global_amount, result_str,
                                                       self.get_balance(),
                                                       profit, self.duration,timestamp,self.strategy,self.total_profit)

            else:
                logging.error("Failed to retrieve trade result")

        except Exception as e:
            logging.error(f"Error handling trade result: {e}")

    def handle_loss(self, profit):
        """
        Handles the adjustments required after a loss.
        """
        if self.account_type == 'PRACTICE':

            # Update demo balance
            self.demo_balance -= abs(profit)
            self.total_profit -= abs(profit)

        if 2 * (self.martingale * self.global_amount) <= self.get_balance():
            self.apply_martingale()
        else:
            self.reset_global_amount()

    def reset_global_amount(self):
        """
        Resets the global amount to the initial value specified in the config.
        """
        self.global_amount = float(self.config['Trading']['amount'])

    def apply_martingale(self):
        """
        Applies the Martingale strategy to the global amount.
        """
        self.global_amount *= self.martingale
        logging.info(f"Martingale applied. New amount for the next trade: {self.global_amount}")

    def handle_win(self, trade_result):
        """
        Handles the adjustments required after a win.
        """
        self.reset_global_amount()
        self.demo_balance += abs(trade_result)
        self.total_profit += abs(trade_result)
        logging.info(f"Trade was successful. Resetting amount to {self.global_amount} for the next trade.")

    def buy_turbo(self, amount, pair, direction, duration):
        actives = self.get_turbo_actives()
        for active in actives.values():
            if self.clean_turbo_name(active["name"]) == pair:
                active_id = active["id"]
                req_id = "buy"
                try:
                    self.api.api.buy_multi_option[req_id]["id"] = None
                except Exception:
                    pass
                self.api.api.buyv3(amount, active_id, direction, duration, req_id)
                start_t = time.time()
                trade_id = None
                while trade_id is None:
                    try:
                        if "message" in self.api.api.buy_multi_option[req_id]:
                            return False, self.api.api.buy_multi_option[req_id]["message"]
                    except Exception:
                        pass
                    try:
                        trade_id = self.api.api.buy_multi_option[req_id]["id"]
                    except Exception:
                        pass
                    if time.time() - start_t >= 5:
                        logging.error("**warning** buy late 5 sec")
                        return False, None
                logging.info(f"Buy placed for {pair}: trade id {trade_id}")
                return True, trade_id
        return False, f"Pair {pair} not found in turbo actives"

    def unleash_the_beast(self):

        try:
            while True:

                self.pair = self.init_favorite_asset()

                if self.pair is not None:

                    self.sleep_until_next_interval()

                    self.direction = self.determine_trading_direction()

                    if self.direction is not None:

                        status, trade_id = self.buy_turbo(self.global_amount, self.pair, self.direction,
                                                           self.duration)

                        if status:

                            self.handle_trade_result(trade_id)

                        else:
                            logging.error(f"Trade execution failed: {trade_id}")

        except Exception as e:
            logging.error(f"An error occurred: {e}")
            self.report_processor.log_trade_result('Trade ID', 'Direction', 'Amount', 'Trade Result', 'Balance',
                                                   'Profit', 'Duration',
                                                   'Timestamp', 'Strategy', 'Total profit')
            time.sleep(2)  # Wait before retrying in case of an error

if __name__ == "__main__":
    bot = TradingBot()
    bot.unleash_the_beast()
