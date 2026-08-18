import os
import csv
import logging
from datetime import datetime

import pandas as pd
from openpyxl import Workbook, load_workbook


class ReportProcessor:
    """Writes trade reports (Excel + CSV) into a reporting directory."""

    def __init__(self, excel_directory):
        self.excel_directory = excel_directory
        os.makedirs(self.excel_directory, exist_ok=True)

    @staticmethod
    def _daily_stem():
        return datetime.now().strftime("%Y-%m-%d")

    @property
    def excel_file(self):
        return os.path.join(self.excel_directory, f"trading_report_{self._daily_stem()}.xlsx")

    @property
    def csv_file(self):
        return os.path.join(self.excel_directory, f"trading_report_{self._daily_stem()}.csv")

    @staticmethod
    def _columns():
        return ["trade_id", "direction", "amount", "result", "balance",
                "profit", "duration", "timestamp", "strategy", "total_profit"]

    def _load_or_create(self, path):
        if os.path.exists(path):
            try:
                return load_workbook(path)
            except Exception as e:
                logging.error(f"Failed to load workbook {path}: {e}. Creating a new one.")
        wb = Workbook()
        ws = wb.active
        ws.title = "Trades"
        ws.append(self._columns())
        return wb

    def _save_excel(self, row):
        try:
            wb = self._load_or_create(self.excel_file)
            ws = wb.active
            ws.append(row)
            wb.save(self.excel_file)
        except Exception as e:
            logging.error(f"Failed to write Excel report: {e}")

    def _save_csv(self, row):
        try:
            file_exists = os.path.exists(self.csv_file)
            with open(self.csv_file, "a", newline="") as f:
                writer = csv.writer(f)
                if not file_exists:
                    writer.writerow(self._columns())
                writer.writerow(row)
        except Exception as e:
            logging.error(f"Failed to write CSV report: {e}")

    def log_trade_result(self, trade_id, direction, amount, result, balance,
                         profit, duration, timestamp, strategy, total_profit):
        row = [trade_id, direction, amount, result, balance,
               profit, duration, timestamp, strategy, total_profit]
        self._save_excel(row)
        self._save_csv(row)
        logging.info(f"Trade logged: {trade_id} {result} profit={profit} total={total_profit}")

    def get_daily_summary(self):
        try:
            if os.path.exists(self.csv_file):
                df = pd.read_csv(self.csv_file)
                return {
                    "trades": len(df),
                    "wins": int((df["result"] == "Win").sum()),
                    "losses": int((df["result"] == "Loss").sum()),
                    "net_profit": round(df["profit"].sum(), 2),
                }
        except Exception as e:
            logging.error(f"Failed to read summary: {e}")
        return {"trades": 0, "wins": 0, "losses": 0, "net_profit": 0.0}
