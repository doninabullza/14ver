import sys
import os
import time
import traceback
import importlib.util
import pandas as pd
import numpy as np
import warnings
import io

warnings.filterwarnings('ignore', message='The NumPy module was reloaded')

from PyQt5.QtWidgets import *
from PyQt5 import uic
from PyQt5.QtCore import pyqtSlot, QEventLoop, Qt, QTimer
from PyQt5.QtGui import QBrush, QColor

try:
    import sqlite3
except ImportError:
    app = QApplication(sys.argv)
    QMessageBox.critical(None, "환경 오류", "아나콘다 32비트 환경에 sqlite3.dll 파일이 없습니다.")
    sys.exit(1)

from kiwoom import Kiwoom
from database import DBManager
import matplotlib.pyplot as plt
import mplfinance as mpf
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
import matplotlib.font_manager as fm

plt.rcParams['font.family'] = 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False


def my_excepthook(type, value, tback):
    sys.__excepthook__(type, value, tback)
    try:
        error_msg = "".join(traceback.format_exception(type, value, tback))
        with open("crash_log.txt", "a", encoding="utf-8") as f:
            f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] 강제 종료 원인:\n{error_msg}\n")
    except:
        pass


sys.excepthook = my_excepthook

# =========================================================================
# UI 파일 원본 100% 보존 & 에러 자동 우회 로직
# =========================================================================
with open("BULL.ui", "r", encoding="utf-8") as f:
    xml_data = f.read()
    xml_data = xml_data.replace("Qt::AlignmentFlag::", "Qt::")

form_class = uic.loadUiType(io.StringIO(xml_data))[0]


class BULL_Brain(QMainWindow, form_class):
    def __init__(self):
        super().__init__()
        self.setupUi(self)

        self.k = Kiwoom()
        self.db = DBManager()
        self.tr_event_loop = QEventLoop()

        self.deposit = 0  # [V14] 예수금 저장 변수 추가

        self.tab_managers = {
            "0150": {
                "name": "1. 스캘핑/데이", "cond_ui": "combo_scalping_plugin", "strat_ui": "combo_scalping_plugin_2",
                "btn_search": "btn_search_only", "btn_auto": "btn_start_auto",
                "spin_amt": "spin_buy_amount", "spin_profit": "spin_profit_rate", "spin_loss": "spin_loss_rate",
                "spin_hold": "spin_time_cut",
                "tbl_search": "table_searched", "tbl_port": "table_portfolio",
                "tbl_pnl": "table_tab_pnl", "btn_pnl": "btn_tab_pnl",
                "btn_manual_buy": "btn_manual_buy", "btn_manual_sell": "btn_manual_sell",
                "is_searching": False, "is_auto": False, "active_cond_name": ""
            },
            "0151": {
                "name": "2. 상한가 트래킹", "cond_ui": "combo_cond_2", "strat_ui": "combo_strategy_2",
                "btn_search": "btn_search_only_2", "btn_auto": "btn_start_auto_2",
                "spin_amt": "spin_buy_amount_2", "spin_profit": "spin_profit_rate_2", "spin_loss": "spin_loss_rate_2",
                "spin_hold": "spin_time_cut_2",
                "tbl_search": "table_searched_2", "tbl_port": "table_portfolio_2",
                "tbl_pnl": "table_tab_pnl_2", "btn_pnl": "btn_tab_pnl_2",
                "btn_manual_buy": "btn_manual_buy_2", "btn_manual_sell": "btn_manual_sell_2",
                "is_searching": False, "is_auto": False, "active_cond_name": ""
            },
            "0152": {
                "name": "3. 종가베팅", "cond_ui": "combo_cond_3", "strat_ui": "combo_strategy_3",
                "btn_search": "btn_search_only_3", "btn_auto": "btn_start_auto_3",
                "spin_amt": "spin_buy_amount_3", "spin_profit": "spin_profit_rate_3", "spin_loss": "spin_loss_rate_3",
                "spin_hold": "spin_time_cut_3",
                "tbl_search": "table_searched_3", "tbl_port": "table_portfolio_3",
                "tbl_pnl": "table_tab_pnl_3", "btn_pnl": "btn_tab_pnl_3",
                "btn_manual_buy": "btn_manual_buy_3", "btn_manual_sell": "btn_manual_sell_3",
                "is_searching": False, "is_auto": False, "active_cond_name": ""
            },
            "0153": {
                "name": "4. 주도주 눌림", "cond_ui": "combo_cond_4", "strat_ui": "combo_strategy_4",
                "btn_search": "btn_search_only_4", "btn_auto": "btn_start_auto_4",
                "spin_amt": "spin_buy_amount_4", "spin_profit": "spin_profit_rate_4", "spin_loss": "spin_loss_rate_4",
                "spin_hold": "spin_time_cut_4",
                "tbl_search": "table_searched_4", "tbl_port": "table_portfolio_4",
                "tbl_pnl": "table_tab_pnl_4", "btn_pnl": "btn_tab_pnl_4",
                "btn_manual_buy": "btn_manual_buy_4", "btn_manual_sell": "btn_manual_sell_4",
                "is_searching": False, "is_auto": False, "active_cond_name": ""
            }
        }

        self.condition_dict = {}
        self.pending_orders = {}
        self.acc_portfolio = {}
        self.unexecuted_orders = {}
        self.chart_target_code = ""
        self.chart_target_name = ""

        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self.auto_monitoring_loop)

        self.db_update_timer = QTimer(self)
        self.db_update_timer.timeout.connect(self.request_next_db_data)
        self.db_update_list = []
        self.is_updating_db = False
        self.total_update_cnt = 0
        self.current_update_cnt = 0
        self.hourly_req_count = 0

        self.setup_tables()
        self.setup_ui_defaults()
        self.load_strategy_plugins()
        self.bind_tab_buttons()

        self.tabWidget_strategies.currentChanged.connect(self.update_tab_style)
        self.update_tab_style(0)

        self.k.kiwoom.OnEventConnect.connect(self.login_slot)
        self.k.kiwoom.OnReceiveTrData.connect(self.trdata_slot)
        self.k.kiwoom.OnReceiveChejanData.connect(self.chejan_slot)
        self.k.kiwoom.OnReceiveConditionVer.connect(self.condition_ver_slot)
        self.k.kiwoom.OnReceiveTrCondition.connect(self.tr_condition_slot)
        self.k.kiwoom.OnReceiveRealCondition.connect(self.real_condition_slot)

        self.btn_refresh_account.clicked.connect(self.request_account_evaluation)

        try:
            self.btn_update_db.clicked.connect(self.download_raw_db)
        except:
            pass
        try:
            self.btn_run_backtest.clicked.connect(self.run_backtest)
        except:
            pass
        try:
            self.btn_load_logs.clicked.connect(self.load_forward_logs)
        except:
            pass
        try:
            self.btn_delete_log.clicked.connect(self.delete_forward_log)
        except:
            pass

        self.log_message("키움증권 로그인 서버에 접속합니다... [버전: 26.04.09_14번]")
        self.k.kiwoom.dynamicCall("CommConnect()")

    def update_tab_style(self, index):
        if index <= 3:
            bg_color = "red"
            text_color = "white"
        else:
            bg_color = "yellow"
            text_color = "black"

        style = f"""
        QTabBar::tab {{ padding: 10px 15px; font-family: 'Malgun Gothic'; font-size: 9pt; }}
        QTabBar::tab:selected {{ 
            background-color: {bg_color}; 
            color: {text_color};
            font-weight: bold; 
            border: 1px solid #c0c0c0; 
            border-bottom: none; 
        }}
        """
        self.tabWidget_strategies.setStyleSheet(style)

    def setup_ui_defaults(self):
        # [V14] 자동매수한도(만원) spinBox 설정 연동
        if hasattr(self, 'spinBox'):
            self.spinBox.setMinimum(0)
            self.spinBox.setMaximum(100000)
            self.spinBox.setSingleStep(50)
            self.spinBox.setValue(100)

        for scr_no, tm in self.tab_managers.items():
            spin_amt = getattr(self, tm["spin_amt"], None)
            if spin_amt:
                spin_amt.setMinimum(10)
                spin_amt.setMaximum(100000)
                spin_amt.setSingleStep(10)
                spin_amt.setValue(50)

            spin_hold = getattr(self, tm["spin_hold"], None)
            if spin_hold:
                spin_hold.setMinimum(0)
                spin_hold.setMaximum(1000)
                spin_hold.setSingleStep(1)
                spin_hold.setValue(1)

            spin_profit = getattr(self, tm["spin_profit"], None)
            if spin_profit:
                spin_profit.setMinimum(0.0)
                spin_profit.setMaximum(100.0)
                spin_profit.setSingleStep(0.5)
                spin_profit.setValue(3.0)

            spin_loss = getattr(self, tm["spin_loss"], None)
            if spin_loss:
                spin_loss.setMinimum(-100.0)
                spin_loss.setMaximum(0.0)
                spin_loss.setSingleStep(0.5)
                spin_loss.setValue(-2.0)

    def bind_tab_buttons(self):
        for scr_no, tm in self.tab_managers.items():
            btn_search = getattr(self, tm["btn_search"], None)
            if btn_search: btn_search.clicked.connect(lambda checked=False, s=scr_no: self.toggle_condition_search(s))

            btn_auto = getattr(self, tm["btn_auto"], None)
            if btn_auto: btn_auto.clicked.connect(lambda checked=False, s=scr_no: self.toggle_auto_trading(s))

            btn_m_buy = getattr(self, tm.get("btn_manual_buy", ""), None)
            if btn_m_buy: btn_m_buy.clicked.connect(lambda checked=False, s=scr_no: self.execute_tab_manual_buy(s))

            btn_m_sell = getattr(self, tm.get("btn_manual_sell", ""), None)
            if btn_m_sell: btn_m_sell.clicked.connect(lambda checked=False, s=scr_no: self.execute_tab_manual_sell(s))

            btn_pnl = getattr(self, tm.get("btn_pnl", ""), None)
            if btn_pnl: btn_pnl.clicked.connect(self.update_all_pnl_tables)

    def load_strategy_plugins(self):
        folder_path = "strategies"
        if not os.path.exists(folder_path): os.makedirs(folder_path)
        strategy_files = [f for f in os.listdir(folder_path) if f.endswith(".py") and f != "__init__.py"]
        strategy_names = [f.replace(".py", "") for f in strategy_files]
        strategy_combos = ['combo_backtest_plugin', 'combo_scalping_plugin_2', 'combo_strategy_2', 'combo_strategy_3',
                           'combo_strategy_4']
        for combo_name in strategy_combos:
            if hasattr(self, combo_name):
                combo_widget = getattr(self, combo_name)
                combo_widget.clear()
                if strategy_names:
                    combo_widget.addItems(strategy_names)
                else:
                    combo_widget.addItem("전략 파일 없음")

    def setup_tables(self):
        for tbl_name in ['table_backtest_result', 'table_forward_logs']:
            tbl = getattr(self, tbl_name, None)
            if tbl: tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)

        if hasattr(self, 'table_backtest_result'):
            self.table_backtest_result.setColumnCount(7)
            self.table_backtest_result.setHorizontalHeaderLabels(["진입시간", "매수가", "수량", "청산시간", "매도가", "수익률(%)", "결과"])
            for i in range(7): self.table_backtest_result.horizontalHeader().setSectionResizeMode(i,
                                                                                                  QHeaderView.Stretch)

        if hasattr(self, 'table_forward_logs'):
            self.table_forward_logs.setColumnCount(8)
            self.table_forward_logs.setHorizontalHeaderLabels(
                ["DB_ID", "선택", "체결 시간", "종목코드", "종목명", "구분", "체결가", "체결수량"])
            self.table_forward_logs.setColumnHidden(0, True)
            self.table_forward_logs.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
            for i in range(2, 8): self.table_forward_logs.horizontalHeader().setSectionResizeMode(i,
                                                                                                  QHeaderView.Stretch)

        for scr_no, tm in self.tab_managers.items():
            tbl_search = getattr(self, tm["tbl_search"], None)
            if tbl_search:
                tbl_search.setEditTriggers(QAbstractItemView.NoEditTriggers)
                tbl_search.setColumnCount(4)
                tbl_search.setHorizontalHeaderLabels(["시간", "종목코드", "종목명", "상태"])
                header = tbl_search.horizontalHeader()
                header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
                header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
                header.setSectionResizeMode(2, QHeaderView.Stretch)
                header.setSectionResizeMode(3, QHeaderView.ResizeToContents)

            tbl_port = getattr(self, tm["tbl_port"], None)
            if tbl_port:
                tbl_port.setEditTriggers(QAbstractItemView.NoEditTriggers)
                tbl_port.setColumnCount(9)
                tbl_port.setHorizontalHeaderLabels(
                    ["종목명", "매수구분", "체결시간", "보유(일)", "익절(%)", "손절(%)", "수량", "매입단가", "수익률(%)"])
                header = tbl_port.horizontalHeader()
                tbl_port.setColumnWidth(0, 110)
                header.setSectionResizeMode(0, QHeaderView.Fixed)
                for i in range(1, 9): header.setSectionResizeMode(i, QHeaderView.Stretch)
                tbl_port.cellDoubleClicked.connect(self.chart_popup_portfolio)

            tbl_pnl = getattr(self, tm.get("tbl_pnl", ""), None)
            if tbl_pnl:
                tbl_pnl.setEditTriggers(QAbstractItemView.NoEditTriggers)
                tbl_pnl.setColumnCount(8)
                tbl_pnl.setHorizontalHeaderLabels(["매도시간", "종목코드", "종목명", "매수구분", "매입단가", "매도단가", "수량", "실현수익금"])
                for i in range(8): tbl_pnl.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch)
                tbl_pnl.cellDoubleClicked.connect(lambda r, c, t=tbl_pnl: self.chart_popup_pnl_dynamic(r, c, t))

    def login_slot(self, errCode):
        if errCode == 0:
            self.log_message("✅ 키움증권 로그인 성공! [버전: 26.04.09_14번]")
            self.get_account_info()
            self.k.kiwoom.dynamicCall("GetConditionLoad()")
            self.update_all_pnl_tables()

    def condition_ver_slot(self, lRet, sMsg):
        if lRet == 1:
            condition_list = self.k.kiwoom.dynamicCall("GetConditionNameList()")
            if not condition_list: return
            conditions = condition_list.strip().split(';')
            self.condition_dict.clear()
            for tm in self.tab_managers.values():
                if hasattr(self, tm["cond_ui"]): getattr(self, tm["cond_ui"]).clear()

            for cond in conditions:
                if cond:
                    idx, name = cond.split('^')
                    self.condition_dict[name] = int(idx)
                    for tm in self.tab_managers.values():
                        if hasattr(self, tm["cond_ui"]): getattr(self, tm["cond_ui"]).addItem(name)

    def toggle_condition_search(self, target_screen):
        tm = self.tab_managers[target_screen]
        btn_search = getattr(self, tm["btn_search"], None)

        if not tm["is_searching"]:
            cond_name = ""
            if hasattr(self, tm["cond_ui"]) and getattr(self, tm["cond_ui"]).currentText():
                cond_name = getattr(self, tm["cond_ui"]).currentText()

            if not cond_name: return
            cond_idx = self.condition_dict.get(cond_name)
            if cond_idx is None: return

            tbl_search = getattr(self, tm["tbl_search"], None)
            if tbl_search: tbl_search.setRowCount(0)

            res = self.k.kiwoom.dynamicCall("SendCondition(QString, QString, int, int)", target_screen, cond_name,
                                            cond_idx, 1)
            if res == 1:
                tm["is_searching"] = True
                tm["active_cond_name"] = cond_name
                self.log_message(f"🔍 [{tm['name']}] '{cond_name}' 검색을 시작합니다.")
                if btn_search:
                    btn_search.setText(f"🔍 검색중")
                    btn_search.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold;")
        else:
            active_cond = tm["active_cond_name"]
            cond_idx = self.condition_dict.get(active_cond)

            if active_cond and cond_idx is not None:
                self.k.kiwoom.dynamicCall("SendConditionStop(QString, QString, int)", target_screen, active_cond,
                                          cond_idx)

            tm["is_searching"] = False
            tm["active_cond_name"] = ""
            self.log_message(f"⏹️ [{tm['name']}] 검색을 중지했습니다.")
            if btn_search:
                btn_search.setText("🔍 1차 종목검색")
                btn_search.setStyleSheet("")

    def tr_condition_slot(self, sScrNo, strCodeList, strConditionName, nIndex, nNext):
        try:
            if sScrNo not in self.tab_managers: return
            tm = self.tab_managers[sScrNo]
            tbl_search = getattr(self, tm["tbl_search"], None)

            if strCodeList:
                codes = strCodeList.split(';')
                for code in codes:
                    if code:
                        name = self.k.kiwoom.dynamicCall("GetMasterCodeName(QString)", code)
                        if tbl_search: self.insert_to_search_table(tbl_search, code, name, "최초포착")
        except Exception as e:
            pass

    # =========================================================================
    # [V14] 자동매수 로직 (예수금 90% 한도, 전체 탭 총액 한도, 1주 가격 초과 방어)
    # =========================================================================
    def real_condition_slot(self, strCode, strType, strConditionName, strConditionIndex):
        try:
            name = self.k.kiwoom.dynamicCall("GetMasterCodeName(QString)", strCode)
            target_scr = None
            for scr_no, tm in self.tab_managers.items():
                if tm["active_cond_name"] == strConditionName:
                    target_scr = scr_no
                    break

            if not target_scr: return
            tm = self.tab_managers[target_scr]

            if strType == "I":
                tbl_search = getattr(self, tm["tbl_search"], None)
                if tbl_search: self.insert_to_search_table(tbl_search, strCode, name, "신규 (I)")
                self.log_message(f"🎯 [{tm['name']}] 포착: {name}")

                if tm["is_auto"]:
                    MAX_HOLDINGS = 5

                    settings_df = self.db.get_position_settings()
                    managed_codes = set(
                        settings_df['code'].astype(str).str.zfill(6).tolist()) if not settings_df.empty else set()

                    current_managed_count = sum(1 for c in self.acc_portfolio if c in managed_codes)
                    pending_managed_count = sum(
                        1 for c, info in self.pending_orders.items() if c not in self.acc_portfolio)
                    total_managed = current_managed_count + pending_managed_count

                    if total_managed >= MAX_HOLDINGS: return
                    if strCode in self.acc_portfolio or strCode in self.pending_orders: return

                    try:
                        buy_amt_manwon = int(getattr(self, tm["spin_amt"]).value())
                        target_buy_amount = buy_amt_manwon * 10000
                        curr_price_str = self.k.kiwoom.dynamicCall("GetMasterLastPrice(QString)", strCode)
                        curr_price = abs(int(curr_price_str)) if curr_price_str else 0

                        # [V14 추가] 1주 가격이 설정한 매수금액을 넘어가는 종목은 원천 차단
                        if curr_price > target_buy_amount:
                            self.log_message(
                                f"⚠️ [{tm['name']}] 매수 거절: 1주 가격({curr_price:,}원)이 매수설정금({target_buy_amount:,}원) 초과 - {name}")
                            return

                        # [V14 추가] 예수금의 90% 와 자동매수한도(스핀박스) 비교하여 최종 한도 산출
                        deposit_limit = int(getattr(self, 'deposit', 0) * 0.9)
                        ui_limit_manwon = getattr(self, 'spinBox').value() if hasattr(self, 'spinBox') else 100
                        ui_limit = ui_limit_manwon * 10000
                        effective_limit = min(deposit_limit, ui_limit) if deposit_limit > 0 else ui_limit

                        # [V14 추가] 4개의 전략탭(자동매수)을 통해 진입된 모든 금액 합산
                        current_invested = 0
                        if not settings_df.empty:
                            auto_managed_df = settings_df[settings_df['buy_type'].str.contains("자동", na=False)]
                            auto_managed_codes = set(auto_managed_df['code'].astype(str).str.zfill(6).tolist())
                            for c, c_info in self.acc_portfolio.items():
                                if c in auto_managed_codes:
                                    current_invested += (c_info['매입가'] * c_info['보유수량'])

                        pending_invested = sum((int(getattr(self, self.tab_managers[p_info['buy_type'].split('_')[1]][
                            "spin_amt"]).value()) * 10000) for pc, p_info in self.pending_orders.items() if
                                               "자동" in p_info['buy_type'])

                        # 한도 초과 시 매수 진행 중단
                        if current_invested + pending_invested + target_buy_amount > effective_limit:
                            self.log_message(
                                f"⚠️ [{tm['name']}] 한도초과로 보류 (적용한도:{effective_limit:,}원 / 누적사용:{current_invested + pending_invested:,}원) - {name}")
                            return

                        qty = target_buy_amount // curr_price
                        if qty < 1: qty = 1
                    except:
                        return

                    try:
                        t_profit = float(getattr(self, tm["spin_profit"]).value())
                    except:
                        t_profit = 3.0
                    try:
                        t_loss = float(getattr(self, tm["spin_loss"]).value())
                    except:
                        t_loss = -2.0
                    try:
                        h_days = int(getattr(self, tm["spin_hold"]).value())
                    except:
                        h_days = 1

                    self.pending_orders[strCode] = {'buy_type': f'자동_{target_scr}', 'hold_days': h_days,
                                                    'profit_rate': t_profit, 'loss_rate': t_loss}
                    account = self.combo_account.currentText()
                    self.k.kiwoom.dynamicCall(
                        "SendOrder(QString, QString, QString, int, QString, int, int, QString, QString)",
                        ["자동매수", "4001", account, 1, strCode, qty, 0, "03", ""])

            elif strType == "D":
                tbl_search = getattr(self, tm["tbl_search"], None)
                if tbl_search: self.update_search_table_status(tbl_search, strCode, "이탈 (D)")
        except:
            pass

    def insert_to_search_table(self, table_widget, code, name, status):
        row_pos = table_widget.rowCount()
        table_widget.insertRow(row_pos)
        table_widget.setItem(row_pos, 0, QTableWidgetItem(time.strftime('%H:%M:%S')))
        table_widget.setItem(row_pos, 1, QTableWidgetItem(code))
        table_widget.setItem(row_pos, 2, QTableWidgetItem(name))
        status_item = QTableWidgetItem(status)
        status_item.setForeground(QBrush(QColor("red")))
        table_widget.setItem(row_pos, 3, status_item)
        table_widget.scrollToBottom()

    def update_search_table_status(self, table_widget, code, status):
        for row in range(table_widget.rowCount()):
            if table_widget.item(row, 1).text() == code:
                status_item = QTableWidgetItem(status)
                status_item.setForeground(QBrush(QColor("blue")))
                table_widget.setItem(row, 3, status_item)
                break

    def get_account_info(self):
        account_list = self.k.kiwoom.dynamicCall("GetLoginInfo(QString)", "ACCNO")
        self.combo_account.clear()
        self.combo_account.addItems(account_list.split(';')[:-1])
        self.request_account_evaluation()

    def request_account_evaluation(self):
        account = self.combo_account.currentText()
        if not account: return
        self.k.kiwoom.dynamicCall("SetInputValue(QString, QString)", "계좌번호", account)
        self.k.kiwoom.dynamicCall("SetInputValue(QString, QString)", "비밀번호", "0000")
        self.k.kiwoom.dynamicCall("SetInputValue(QString, QString)", "비밀번호입력매체구분", "00")
        self.k.kiwoom.dynamicCall("SetInputValue(QString, QString)", "조회구분", "2")
        self.k.kiwoom.dynamicCall("CommRqData(QString, QString, int, QString)", "계좌평가잔고내역요청", "opw00018", 0, "2000")

    def toggle_auto_trading(self, target_screen):
        tm = self.tab_managers[target_screen]
        tm["is_auto"] = not tm["is_auto"]
        btn_auto = getattr(self, tm["btn_auto"], None)

        if tm["is_auto"]:
            plugin_name = "미설정"
            if hasattr(self, tm["strat_ui"]) and getattr(self, tm["strat_ui"]).currentText() != "전략 파일 없음":
                plugin_name = getattr(self, tm["strat_ui"]).currentText()

            self.log_message(f"▶️ [{tm['name']}] '{plugin_name}' 자동매매 가동!")
            if btn_auto:
                btn_auto.setText(f"🤖 자동매매 ON")
                btn_auto.setStyleSheet("background-color: red; color: white; font-weight: bold;")
            if not self.auto_timer.isActive(): self.auto_timer.start(5000)
        else:
            self.log_message(f"⏹️ [{tm['name']}] 자동매매가 중지되었습니다.")
            if btn_auto:
                btn_auto.setText("🤖 2차 전략 자동매매")
                btn_auto.setStyleSheet("")
            is_any_auto_running = any(m.get("is_auto", False) for m in self.tab_managers.values())
            if not is_any_auto_running: self.auto_timer.stop()

    def auto_monitoring_loop(self):
        is_any_auto_running = any(tm.get("is_auto", False) for tm in self.tab_managers.values())
        if is_any_auto_running:
            self.request_account_evaluation()
            self.handle_unexecuted_orders()

    def handle_unexecuted_orders(self):
        current_time = time.time()
        TIMEOUT_SECONDS = 60
        for order_no in list(self.unexecuted_orders.keys()):
            info = self.unexecuted_orders[order_no]
            if current_time - info['order_time'] >= TIMEOUT_SECONDS:
                code, o_type = info['code'], info['order_type']
                account = self.combo_account.currentText()
                cancel_type = 3 if "매수" in o_type else 4
                cancel_name = "자동매수취소" if cancel_type == 3 else "자동매도취소"
                self.k.kiwoom.dynamicCall(
                    "SendOrder(QString, QString, QString, int, QString, int, int, QString, QString)",
                    [cancel_name, "4003", account, cancel_type, code, 0, 0, "03", order_no])
                del self.unexecuted_orders[order_no]

    def check_auto_sell_conditions(self):
        try:
            is_any_auto_running = any(tm.get("is_auto", False) for tm in self.tab_managers.values())
            if not is_any_auto_running: return

            settings_df = self.db.get_position_settings()
            if not settings_df.empty: settings_df['code'] = settings_df['code'].astype(str).str.zfill(6)
            current_time_str = time.strftime('%H%M')
            today_date = time.strftime('%Y-%m-%d')

            for code, info in self.acc_portfolio.items():
                if code in self.pending_orders: continue
                s_row = settings_df[settings_df['code'] == code]
                if s_row.empty: continue

                buy_type_full = s_row['buy_type'].iloc[0]
                target_scr = None
                for scr_no in self.tab_managers.keys():
                    if scr_no in buy_type_full:
                        target_scr = scr_no
                        break
                if target_scr and not self.tab_managers[target_scr]["is_auto"]: continue

                profit_rate = float(info['수익률(%)'])
                qty = int(info['보유수량'])
                target_profit = float(s_row['profit_rate'].iloc[0])
                target_loss = float(s_row['loss_rate'].iloc[0])
                hold_days = int(s_row['hold_days'].iloc[0])
                buy_time = str(s_row['buy_time'].iloc[0])

                is_profit_hit = (target_profit > 0) and (profit_rate >= target_profit)
                is_loss_hit = (target_loss < 0) and (profit_rate <= target_loss)
                is_time_cut = False
                buy_date = buy_time[:10] if (len(buy_time) >= 10 and '-' in buy_time) else today_date
                try:
                    delta = (pd.to_datetime(today_date) - pd.to_datetime(buy_date)).days
                    if delta >= hold_days and "1515" <= current_time_str < "1530": is_time_cut = True
                except:
                    pass

                if is_profit_hit or is_loss_hit or is_time_cut:
                    reason = "익절" if is_profit_hit else "손절" if is_loss_hit else "시간청산"
                    self.log_message(f"🔔 [자동청산] {info['종목명']} (현재수익: {profit_rate:.2f}%) - 사유: {reason}")
                    account = self.combo_account.currentText()
                    self.pending_orders[code] = {'buy_type': f'자동청산({reason})'}
                    self.k.kiwoom.dynamicCall(
                        "SendOrder(QString, QString, QString, int, QString, int, int, QString, QString)",
                        ["자동매도", "4002", account, 2, code, qty, 0, "03", ""])
        except Exception as e:
            pass

    # =========================================================================
    # [V14] 수동매수 시에도 1주당 가격 초과 방지 적용
    # =========================================================================
    def execute_tab_manual_buy(self, scr_no):
        tm = self.tab_managers[scr_no]
        tbl_search = getattr(self, tm["tbl_search"], None)
        if not tbl_search: return

        row = tbl_search.currentRow()
        if row < 0: return self.log_message(f"⚠️ [{tm['name']}] 매수할 종목을 검색창에서 선택하세요.")
        code = tbl_search.item(row, 1).text()
        name = tbl_search.item(row, 2).text()
        account = self.combo_account.currentText()

        try:
            buy_amt_manwon = int(getattr(self, tm["spin_amt"]).value())
            target_buy_amount = buy_amt_manwon * 10000
            curr_price_str = self.k.kiwoom.dynamicCall("GetMasterLastPrice(QString)", code)
            curr_price = abs(int(curr_price_str)) if curr_price_str else 0

            if curr_price > target_buy_amount:
                self.log_message(
                    f"⚠️ [{tm['name']}] 수동매수 불가: 1주 가격({curr_price:,}원)이 매수설정금({target_buy_amount:,}원) 초과 - {name}")
                return

            qty = target_buy_amount // curr_price
            if qty < 1: return
        except:
            return

        try:
            t_profit = float(getattr(self, tm["spin_profit"]).value())
        except:
            t_profit = 3.0
        try:
            t_loss = float(getattr(self, tm["spin_loss"]).value())
        except:
            t_loss = -2.0
        try:
            h_days = int(getattr(self, tm["spin_hold"]).value())
        except:
            h_days = 1

        self.pending_orders[code] = {'buy_type': f'수동_{scr_no}', 'hold_days': h_days, 'profit_rate': t_profit,
                                     'loss_rate': t_loss}
        self.k.kiwoom.dynamicCall("SendOrder(QString, QString, QString, int, QString, int, int, QString, QString)",
                                  ["수동매수", "4001", account, 1, code, qty, 0, "03", ""])

    def execute_tab_manual_sell(self, scr_no):
        tm = self.tab_managers[scr_no]
        tbl_port = getattr(self, tm["tbl_port"], None)
        if not tbl_port: return

        row = tbl_port.currentRow()
        if row < 0: return self.log_message(f"⚠️ [{tm['name']}] 매도할 종목을 잔고창에서 선택하세요.")
        name = tbl_port.item(row, 0).text()

        target_code, target_qty = None, 0
        for code, info in self.acc_portfolio.items():
            if info.get("종목명") == name:
                target_code, target_qty = code, info.get("보유수량", 0)
                break
        if not target_code or target_qty <= 0: return
        account = self.combo_account.currentText()

        sell_qty, ok = QInputDialog.getInt(self, "수동 분할 매도", f"[{name}] 매도 수량 입력 (최대: {target_qty}주)", target_qty, 1,
                                           target_qty, 1)
        if ok and sell_qty > 0:
            self.k.kiwoom.dynamicCall("SendOrder(QString, QString, QString, int, QString, int, int, QString, QString)",
                                      ["수동매도", "4002", account, 2, target_code, sell_qty, 0, "03", ""])

    def chejan_slot(self, sGubun, nItemCnt, sFIdList):
        try:
            if sGubun == "0":
                name = self.k.kiwoom.dynamicCall("GetChejanData(int)", 302).strip()
                code = self.k.kiwoom.dynamicCall("GetChejanData(int)", 9001).strip()
                if code.startswith('A'): code = code[1:]
                order_status = self.k.kiwoom.dynamicCall("GetChejanData(int)", 913).strip()
                order_type = self.k.kiwoom.dynamicCall("GetChejanData(int)", 905).strip()
                exec_qty = int(self.k.kiwoom.dynamicCall("GetChejanData(int)", 911).strip() or 0)
                order_no = self.k.kiwoom.dynamicCall("GetChejanData(int)", 9203).strip()
                unexecuted_qty_str = self.k.kiwoom.dynamicCall("GetChejanData(int)", 902).strip()
                unexecuted_qty = int(unexecuted_qty_str) if unexecuted_qty_str else 0

                try:
                    exec_price = abs(int(self.k.kiwoom.dynamicCall("GetChejanData(int)", 10).strip()))
                except:
                    exec_price = 0

                if unexecuted_qty > 0:
                    self.unexecuted_orders[order_no] = {'code': code, 'name': name, 'order_type': order_type,
                                                        'order_time': time.time(), 'unexecuted_qty': unexecuted_qty}
                elif order_no in self.unexecuted_orders:
                    del self.unexecuted_orders[order_no]

                if order_status == "체결":
                    exec_datetime = time.strftime('%Y-%m-%d %H:%M:%S')
                    action = "매수" if "매수" in order_type else "매도"
                    self.db.save_forward_log(exec_datetime, code, name, action, exec_price, exec_qty)

                    if action == "매수":
                        if code in self.pending_orders:
                            s = self.pending_orders[code]
                            self.db.save_position_setting(code, name, s['buy_type'], exec_datetime, s['hold_days'],
                                                          s['profit_rate'], s['loss_rate'])
                            del self.pending_orders[code]
                    elif action == "매도":
                        if code in self.pending_orders: del self.pending_orders[code]
                        buy_price = self.acc_portfolio[code]['매입가'] if code in self.acc_portfolio else 0
                        fees = int(exec_price * exec_qty * 0.0023)
                        profit_amt = ((exec_price - buy_price) * exec_qty) - fees if buy_price > 0 else 0
                        profit_rate = (profit_amt / (buy_price * exec_qty)) * 100 if buy_price > 0 else 0.0
                        self.db.save_realized_pnl(time.strftime('%Y-%m-%d'), time.strftime('%H:%M:%S'), code, name,
                                                  exec_price, buy_price, exec_qty, profit_rate, profit_amt)
                        self.update_all_pnl_tables()

                    self.request_account_evaluation()
        except:
            pass

    def trdata_slot(self, sScrNo, sRQName, sTrCode, sRecordName, sPrevNext):
        if sRQName == "계좌평가잔고내역요청":
            deposit = int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, 0,
                                                    "추정예탁자산").strip() or 0)
            self.deposit = deposit  # [V14] 실시간 예수금 업데이트 저장
            total_buy = int(
                self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, 0,
                                          "총매입금액").strip() or 0)
            total_eval = int(
                self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, 0,
                                          "총평가금액").strip() or 0)
            total_profit = int(
                self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, 0,
                                          "총평가손익금액").strip() or 0)
            total_rate = float(
                self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, 0,
                                          "총수익률(%)").strip() or 0.0)

            self.label_deposit.setText(f"D+2 예수금: {deposit:,}원")
            self.label_total_buy.setText(f"총매입: {total_buy:,}원")
            self.label_total_eval.setText(f"총평가: {total_eval:,}원")
            self.label_profit_rate.setText(f"총수익률: {total_rate:.2f}%")
            self.label_profit_rate_2.setText(f"총손익: {total_profit:,}원")

            rows = self.k.kiwoom.dynamicCall("GetRepeatCnt(QString, QString)", sTrCode, sRQName)
            self.acc_portfolio.clear()
            for i in range(rows):
                code = self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                 "종목번호").strip()
                if code.startswith('A'): code = code[1:]
                name = self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                 "종목명").strip()
                qty = int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                    "보유수량"))
                buy_price = int(
                    self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                              "매입가"))
                profit_rate = float(
                    self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                              "수익률(%)"))
                self.acc_portfolio[code] = {'종목명': name, '보유수량': qty, '매입가': buy_price, '수익률(%)': profit_rate}

            self.update_portfolio_table()
            is_any_auto_running = any(tm.get("is_auto", False) for tm in self.tab_managers.values())
            if is_any_auto_running: self.check_auto_sell_conditions()

        elif sRQName == "팝업차트_주식분봉조회":
            count = self.k.kiwoom.dynamicCall("GetRepeatCnt(QString, QString)", sTrCode, sRQName)
            data_list = []
            for i in range(min(count, 150)):
                d_str = self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                  "체결시간").strip()
                o = abs(
                    int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                  "시가")))
                h = abs(
                    int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                  "고가")))
                l = abs(
                    int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                  "저가")))
                c = abs(
                    int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                  "현재가")))
                v = int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                  "거래량"))
                data_list.append(
                    {'Date': pd.to_datetime(d_str, format='%Y%m%d%H%M%S'), 'Open': o, 'High': h, 'Low': l, 'Close': c,
                     'Volume': v})
            if data_list: self.draw_popup_chart(pd.DataFrame(data_list).set_index('Date').sort_index(),
                                                self.chart_target_code)

        elif sRQName == "주식일봉조회_전종목":
            count = self.k.kiwoom.dynamicCall("GetRepeatCnt(QString, QString)", sTrCode, sRQName)
            code = self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, 0,
                                             "종목코드").strip()
            data_list = []
            for i in range(count):
                date = self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                 "일자").strip()
                open_p = abs(
                    int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                  "시가")))
                high_p = abs(
                    int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                  "고가")))
                low_p = abs(
                    int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                  "저가")))
                close_p = abs(
                    int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                  "현재가")))
                vol = int(self.k.kiwoom.dynamicCall("GetCommData(QString, QString, int, QString)", sTrCode, sRQName, i,
                                                    "거래량"))
                data_list.append(
                    {'code': code, 'date': date, 'open': open_p, 'high': high_p, 'low': low_p, 'close': close_p,
                     'volume': vol})

            if data_list:
                df = pd.DataFrame(data_list)
                self.db.save_raw_data(df)

    def chart_popup_portfolio(self, row, column):
        name = self.sender().item(row, 0).text()
        target_code = ""
        for code, info in self.acc_portfolio.items():
            if info['종목명'] == name:
                target_code = code
                break
        if target_code: self.request_chart_data(target_code, name)

    def chart_popup_pnl_dynamic(self, row, column, table_widget):
        try:
            code = table_widget.item(row, 1).text()
            name = table_widget.item(row, 2).text()
            if code: self.request_chart_data(code, name)
        except:
            pass

    def request_chart_data(self, code, name):
        self.chart_target_code = code
        self.chart_target_name = name
        self.k.kiwoom.dynamicCall("SetInputValue(QString, QString)", "종목코드", code)
        self.k.kiwoom.dynamicCall("SetInputValue(QString, QString)", "틱범위", "3")
        self.k.kiwoom.dynamicCall("SetInputValue(QString, QString)", "수정주가구분", "1")
        self.k.kiwoom.dynamicCall("CommRqData(QString, QString, int, QString)", "팝업차트_주식분봉조회", "opt10080", 0, "4000")

    def draw_popup_chart(self, df, target_code):
        dialog = QDialog(self)
        dialog.setWindowTitle(f"{self.chart_target_name} - 3분봉 매매일지")
        dialog.resize(1000, 700)
        layout = QVBoxLayout()
        dialog.setLayout(layout)
        mc = mpf.make_marketcolors(up='r', down='b', edge='inherit', wick='inherit', volume='in')
        s = mpf.make_mpf_style(marketcolors=mc, gridstyle=':')

        buy_annotations, sell_annotations = [], []
        try:
            logs = self.db.cursor.execute(
                f"SELECT timestamp, action, price FROM forward_logs WHERE code='{target_code}' AND is_valid=1").fetchall()
            for ts_str, action, price in logs:
                idx = df.index.get_indexer([pd.to_datetime(ts_str)], method='nearest')[0]
                if idx >= 0:
                    buy_annotations.append((idx, price * 0.995)) if "매수" in action else sell_annotations.append(
                        (idx, price * 1.005))
        except:
            pass

        font_path = "C:/Windows/Fonts/malgun.ttf"
        try:
            font_prop = fm.FontProperties(fname=font_path, size=15)
        except:
            font_prop = None

        fig, axlist = mpf.plot(df, type='candle', style=s, returnfig=True, figsize=(10, 6), ylabel='Price')
        fig.suptitle(f"[{self.chart_target_name}] 3분봉 타점 복기", fontproperties=font_prop) if font_prop else fig.suptitle(
            f"[{self.chart_target_name}] 3 Min Trade Log")
        axlist[0].yaxis.tick_right()

        for idx, pos_price in buy_annotations: axlist[0].text(idx, pos_price, 'B', color='red', fontsize=15,
                                                              fontweight='bold', ha='center', va='center')
        for idx, pos_price in sell_annotations: axlist[0].text(idx, pos_price, 'S', color='blue', fontsize=15,
                                                               fontweight='bold', ha='center', va='center')

        canvas = FigureCanvas(fig)
        layout.addWidget(canvas)
        dialog.exec_()

    def update_portfolio_table(self):
        settings_df = self.db.get_position_settings()
        for scr_no, tm in self.tab_managers.items():
            tbl_port = getattr(self, tm["tbl_port"], None)
            if tbl_port: tbl_port.setRowCount(0)

        for code, info in self.acc_portfolio.items():
            s_row = settings_df[settings_df['code'] == code]
            buy_type_full = s_row['buy_type'].iloc[0] if not s_row.empty else "수동"
            display_type = "자동" if "자동" in buy_type_full else "수동"

            target_tbl_name = "table_portfolio"
            for scr_no, tm in self.tab_managers.items():
                if scr_no in buy_type_full:
                    target_tbl_name = tm["tbl_port"]
                    break

            tbl_port = getattr(self, target_tbl_name, getattr(self, "table_portfolio", None))
            if tbl_port:
                idx = tbl_port.rowCount()
                tbl_port.insertRow(idx)
                tbl_port.setItem(idx, 0, QTableWidgetItem(info['종목명']))
                type_item = QTableWidgetItem(display_type)
                type_item.setForeground(QBrush(QColor("magenta" if display_type == "자동" else "blue")))
                tbl_port.setItem(idx, 1, type_item)
                tbl_port.setItem(idx, 2, QTableWidgetItem(s_row['buy_time'].iloc[0] if not s_row.empty else "-"))
                tbl_port.setItem(idx, 3, QTableWidgetItem(str(s_row['hold_days'].iloc[0]) if not s_row.empty else "-"))
                tbl_port.setItem(idx, 4,
                                 QTableWidgetItem(str(s_row['profit_rate'].iloc[0]) if not s_row.empty else "-"))
                tbl_port.setItem(idx, 5, QTableWidgetItem(str(s_row['loss_rate'].iloc[0]) if not s_row.empty else "-"))
                tbl_port.setItem(idx, 6, QTableWidgetItem(str(info['보유수량'])))
                tbl_port.setItem(idx, 7, QTableWidgetItem(f"{info['매입가']:,}원"))
                rate_item = QTableWidgetItem(f"{info['수익률(%)']:.2f}%")
                rate_item.setForeground(QBrush(QColor("red") if info['수익률(%)'] > 0 else QColor("blue")))
                tbl_port.setItem(idx, 8, rate_item)

    def update_all_pnl_tables(self):
        df = self.db.get_today_realized_pnl(time.strftime('%Y-%m-%d'))
        realized_profit = int(df['profit_amount'].sum()) if not df.empty else 0
        if hasattr(self, 'label_profit_rate_3'):
            self.label_profit_rate_3.setText(f"실현손익: {realized_profit:,}원")

        for scr_no, tm in self.tab_managers.items():
            tbl_pnl = getattr(self, tm.get("tbl_pnl", ""), None)
            if tbl_pnl: self.populate_pnl_widget(tbl_pnl, df, scr_no)

    def populate_pnl_widget(self, widget, df, target_scr):
        widget.setRowCount(0)
        row_idx = 0
        for idx, row_data in df.iterrows():
            code = str(row_data['code'])
            s_row = self.db.cursor.execute(f"SELECT buy_type FROM position_settings WHERE code='{code}'").fetchone()
            buy_type_full = s_row[0] if s_row else "수동"
            if target_scr is not None and target_scr not in buy_type_full: continue

            display_type = "자동" if "자동" in buy_type_full else "수동"
            widget.insertRow(row_idx)
            widget.setItem(row_idx, 0, QTableWidgetItem(str(row_data.get('exec_time', '-'))))
            widget.setItem(row_idx, 1, QTableWidgetItem(code))
            widget.setItem(row_idx, 2, QTableWidgetItem(str(row_data['name'])))

            type_item = QTableWidgetItem(display_type)
            type_item.setForeground(QBrush(QColor("magenta" if display_type == "자동" else "blue")))
            widget.setItem(row_idx, 3, type_item)
            widget.setItem(row_idx, 4, QTableWidgetItem(f"{row_data['buy_price']:,}원"))
            widget.setItem(row_idx, 5, QTableWidgetItem(f"{row_data['sell_price']:,}원"))
            widget.setItem(row_idx, 6, QTableWidgetItem(f"{row_data['qty']}주"))

            pnl_item = QTableWidgetItem(f"{row_data['profit_amount']:,}원 ({row_data['profit_rate']:.2f}%)")
            pnl_item.setForeground(QBrush(QColor("red") if row_data['profit_amount'] > 0 else QColor("blue")))
            widget.setItem(row_idx, 7, pnl_item)
            row_idx += 1

    def load_forward_logs(self):
        df = self.db.get_today_forward_logs(time.strftime('%Y-%m-%d'))
        if not hasattr(self, 'table_forward_logs'): return
        self.table_forward_logs.setRowCount(0)

        row_idx = 0
        for idx, row_data in df.iterrows():
            code = str(row_data['code'])
            s_row = self.db.cursor.execute(f"SELECT buy_type FROM position_settings WHERE code='{code}'").fetchone()
            buy_type_full = s_row[0] if s_row else "수동"

            if "자동" in buy_type_full:
                continue

            self.table_forward_logs.insertRow(row_idx)
            self.table_forward_logs.setItem(row_idx, 0, QTableWidgetItem(str(row_data['id'])))
            chk_box = QTableWidgetItem("")
            chk_box.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            chk_box.setCheckState(Qt.Unchecked)
            self.table_forward_logs.setItem(row_idx, 1, chk_box)
            self.table_forward_logs.setItem(row_idx, 2, QTableWidgetItem(str(row_data['timestamp'])))
            self.table_forward_logs.setItem(row_idx, 3, QTableWidgetItem(str(row_data['code'])))
            self.table_forward_logs.setItem(row_idx, 4, QTableWidgetItem(str(row_data['name'])))
            action_item = QTableWidgetItem(str(row_data['action']))
            action_item.setForeground(QBrush(QColor("red") if row_data['action'] == "매수" else QColor("blue")))
            self.table_forward_logs.setItem(row_idx, 5, action_item)
            self.table_forward_logs.setItem(row_idx, 6, QTableWidgetItem(f"{row_data['price']:,}원"))
            self.table_forward_logs.setItem(row_idx, 7, QTableWidgetItem(f"{row_data.get('qty', 0)}주"))

            row_idx += 1

    def delete_forward_log(self):
        if not hasattr(self, 'table_forward_logs'): return
        for row in range(self.table_forward_logs.rowCount()):
            if self.table_forward_logs.item(row, 1).checkState() == Qt.Checked:
                self.db.delete_forward_log(self.table_forward_logs.item(row, 0).text())
        self.load_forward_logs()

    def download_raw_db(self):
        if self.is_updating_db: return self.log_message("⚠️ 이미 DB 수집이 진행 중입니다.")

        self.log_message("⏳ 제외종목 필터링 중...")
        QApplication.processEvents()
        kospi = self.k.kiwoom.dynamicCall("GetCodeListByMarket(QString)", "0").split(';')
        kosdaq = self.k.kiwoom.dynamicCall("GetCodeListByMarket(QString)", "10").split(';')
        all_codes = [c for c in (kospi + kosdaq) if c.strip()]

        valid_codes = []
        for code in all_codes:
            name = self.k.kiwoom.dynamicCall("GetMasterCodeName(QString)", code).strip()
            if "스팩" in name or "ETF" in name or "ETN" in name or not code.endswith('0'): continue
            state = self.k.kiwoom.dynamicCall("GetMasterStockState(QString)", code)
            if "거래정지" in state or "관리종목" in state or "환기종목" in state or "투자위험" in state or "상장폐지" in state: continue
            valid_codes.append(code)

        try:
            existing_df = pd.read_sql("SELECT DISTINCT code FROM ohlcv", self.db.conn)
            existing_codes = existing_df['code'].tolist()
        except:
            existing_codes = []

        self.db_update_list = [c for c in valid_codes if c not in existing_codes]
        if not self.db_update_list: return self.log_message("✅ 이미 DB 구축이 완료되어 있습니다!")

        self.total_update_cnt = len(self.db_update_list)
        self.current_update_cnt = 0
        self.hourly_req_count = getattr(self, 'hourly_req_count', 0)
        self.is_updating_db = True

        if hasattr(self, 'progressBar_db'): self.progressBar_db.setValue(0)
        self.log_message(f"📥 순수 대상 종목 고속 수집 시작 (누락분 {self.total_update_cnt}개 이어받기)")
        self.db_update_timer.start(600)
        self.request_next_db_data()

    def request_next_db_data(self):
        if self.hourly_req_count >= 900:
            self.db_update_timer.stop()
            self.is_updating_db = False
            self.hourly_req_count = 0
            return self.log_message("⚠️ 1시간 최대 요청 한도 보호 차단.")

        if not self.db_update_list:
            self.db_update_timer.stop()
            self.is_updating_db = False
            self.hourly_req_count = 0
            if hasattr(self, 'progressBar_db'): self.progressBar_db.setValue(100)
            return self.log_message("✅ DB 구축이 완료되었습니다.")

        code = self.db_update_list.pop(0)
        self.current_update_cnt += 1
        self.hourly_req_count += 1

        if hasattr(self, 'progressBar_db'):
            progress_pct = int((self.current_update_cnt / self.total_update_cnt) * 100)
            self.progressBar_db.setValue(progress_pct)

        name = self.k.kiwoom.dynamicCall("GetMasterCodeName(QString)", code).strip()
        if self.current_update_cnt % 20 == 1 or self.current_update_cnt == self.total_update_cnt:
            self.log_message(f"⚡ 고속 수집 중... ({self.current_update_cnt}/{self.total_update_cnt}) - 현재: {name}")

        self.k.kiwoom.dynamicCall("SetInputValue(QString, QString)", "종목코드", code)
        self.k.kiwoom.dynamicCall("SetInputValue(QString, QString)", "기준일자", "")
        self.k.kiwoom.dynamicCall("SetInputValue(QString, QString)", "수정주가구분", "1")
        self.k.kiwoom.dynamicCall("CommRqData(QString, QString, int, QString)", "주식일봉조회_전종목", "opt10081", 0, "5000")

    def run_backtest(self):
        row = getattr(self, "table_searched").currentRow() if hasattr(self, "table_searched") else -1
        if row >= 0:
            code = getattr(self, "table_searched").item(row, 1).text()
            name = getattr(self, "table_searched").item(row, 2).text()
        else:
            code, ok = QInputDialog.getText(self, "백테스트 실행", "테스트할 종목코드를 입력하세요 (예: 005930):")
            if not ok or not code: return
            name = self.k.kiwoom.dynamicCall("GetMasterCodeName(QString)", code).strip()

        try:
            df = pd.read_sql(f"SELECT * FROM ohlcv WHERE code='{code}' ORDER BY date ASC", self.db.conn)
        except:
            df = pd.DataFrame()

        if df.empty: return self.log_message(f"⚠️ [{name}] 과거 데이터가 없습니다. 원본 DB를 다운로드 해주세요.")
        if not hasattr(self, 'combo_backtest_plugin') or not self.combo_backtest_plugin.currentText():
            return self.log_message("⚠️ 선택된 전략 파일이 없습니다.")

        strategy_name = self.combo_backtest_plugin.currentText()
        if strategy_name == "전략 파일 없음": return self.log_message("⚠️ 'strategies' 폴더에 전략 파일(.py)을 추가해 주세요.")

        self.log_message(f"⏱️ [{name}] '{strategy_name}' 플러그인 백테스트 가동...")
        target_profit = self.spin_profit_rate.value() / 100.0 if hasattr(self, 'spin_profit_rate') else 0.03
        target_loss = self.spin_loss_rate.value() / 100.0 if hasattr(self, 'spin_loss_rate') else -0.02
        file_path = os.path.join("strategies", f"{strategy_name}.py")
        try:
            spec = importlib.util.spec_from_file_location(strategy_name, file_path)
            strategy_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(strategy_module)
            trades = strategy_module.analyze(df, target_profit, target_loss)
        except Exception as e:
            return self.log_message(f"❌ 전략 실행 중 오류가 발생했습니다: {str(e)}")

        if hasattr(self, 'table_backtest_result'):
            self.table_backtest_result.setRowCount(0)
            for idx, trade in enumerate(trades):
                self.table_backtest_result.insertRow(idx)
                self.table_backtest_result.setItem(idx, 0, QTableWidgetItem(str(trade[0])))
                self.table_backtest_result.setItem(idx, 1, QTableWidgetItem(f"{int(trade[1]):,}원"))
                self.table_backtest_result.setItem(idx, 2, QTableWidgetItem("1주"))
                self.table_backtest_result.setItem(idx, 3, QTableWidgetItem(str(trade[2])))
                self.table_backtest_result.setItem(idx, 4, QTableWidgetItem(f"{int(trade[3]):,}원"))
                rate_item = QTableWidgetItem(f"{trade[4]:.2f}%")
                rate_item.setForeground(QBrush(QColor("red") if trade[4] > 0 else QColor("blue")))
                self.table_backtest_result.setItem(idx, 5, rate_item)
                self.table_backtest_result.setItem(idx, 6, QTableWidgetItem(trade[5]))

        total_trades = len(trades)
        if total_trades > 0:
            win_count = sum(1 for t in trades if t[4] > 0)
            self.log_message(
                f"📊 [결과] 매매: {total_trades}회 | 승리: {win_count}회 | 승률: {(win_count / total_trades) * 100:.1f}%")
        else:
            self.log_message("⚠️ 해당 기간 동안 진입 타점이 발생하지 않았습니다.")

    def log_message(self, msg):
        self.text_log.append(msg)


if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = BULL_Brain()
    window.show()
    app.exec_()