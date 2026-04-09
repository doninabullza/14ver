import sqlite3
import pandas as pd
import os

class DBManager:
    def __init__(self):
        self.db_path = os.path.join(os.getcwd(), "bull_data.db")
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.cursor = self.conn.cursor()
        self.create_tables()

    def create_tables(self):
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS ohlcv (code TEXT, date TEXT, open INTEGER, high INTEGER, low INTEGER, close INTEGER, volume INTEGER, PRIMARY KEY (code, date))''')
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS forward_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, code TEXT, name TEXT, action TEXT, price INTEGER, is_valid INTEGER DEFAULT 1)''')

        try:
            self.cursor.execute("ALTER TABLE forward_logs ADD COLUMN qty INTEGER DEFAULT 0")
        except: pass

        self.cursor.execute('''CREATE TABLE IF NOT EXISTS position_settings (code TEXT PRIMARY KEY, name TEXT, buy_type TEXT, buy_time TEXT, hold_days INTEGER, profit_rate REAL, loss_rate REAL)''')

        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS realized_pnl (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date_str TEXT,
                exec_time TEXT,
                code TEXT,
                name TEXT,
                sell_price INTEGER,
                buy_price INTEGER,
                qty INTEGER,
                profit_rate REAL,
                profit_amount INTEGER
            )
        ''')
        try:
            self.cursor.execute("ALTER TABLE realized_pnl ADD COLUMN exec_time TEXT DEFAULT ''")
        except: pass

        self.conn.commit()

    def save_raw_data(self, df):
        if df is not None and not df.empty:
            df.to_sql('ohlcv', self.conn, if_exists='append', index=False)

    def save_forward_log(self, timestamp, code, name, action, price, qty):
        self.cursor.execute('''INSERT INTO forward_logs (timestamp, code, name, action, price, qty, is_valid) VALUES (?, ?, ?, ?, ?, ?, 1)''', (timestamp, code, name, action, price, qty))
        self.conn.commit()

    def get_today_forward_logs(self, today_date):
        query = f"SELECT id, timestamp, code, name, action, price, qty FROM forward_logs WHERE is_valid = 1 AND timestamp LIKE '{today_date}%' ORDER BY timestamp DESC"
        return pd.read_sql(query, self.conn)

    def delete_forward_log(self, log_id):
        self.cursor.execute(f"UPDATE forward_logs SET is_valid = 0 WHERE id = {log_id}")
        self.conn.commit()

    def save_position_setting(self, code, name, buy_type, buy_time, hold_days, profit_rate, loss_rate):
        self.cursor.execute('''INSERT OR REPLACE INTO position_settings (code, name, buy_type, buy_time, hold_days, profit_rate, loss_rate) VALUES (?, ?, ?, ?, ?, ?, ?)''', (code, name, buy_type, buy_time, hold_days, profit_rate, loss_rate))
        self.conn.commit()

    def get_position_settings(self):
        return pd.read_sql("SELECT * FROM position_settings", self.conn)

    def delete_position_setting(self, code):
        self.cursor.execute("DELETE FROM position_settings WHERE code = ?", (code,))
        self.conn.commit()

    # [에러 해결됨] 파라미터 10개가 완벽히 일치하도록 동기화
    def save_realized_pnl(self, date_str, exec_time, code, name, sell_price, buy_price, qty, profit_rate, profit_amount):
        self.cursor.execute('''
            INSERT INTO realized_pnl (date_str, exec_time, code, name, sell_price, buy_price, qty, profit_rate, profit_amount)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (date_str, exec_time, code, name, sell_price, buy_price, qty, profit_rate, profit_amount))
        self.conn.commit()

    def get_today_realized_pnl(self, today_date):
        query = f"SELECT * FROM realized_pnl WHERE date_str = '{today_date}' ORDER BY id DESC"
        return pd.read_sql(query, self.conn)