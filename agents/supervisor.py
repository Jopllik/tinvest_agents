from core.orchestrator import orchestrator
from core.risk_manager import risk_manager
from core.risk_models import risk_models
from agents.base_agent import BaseAgent
from agents.research_news import ResearchNewsAgent
from core.execution_agent import execution_agent
from core.config import settings
from core.stop_cooldown import stops_today
import msvcrt
import time


class Supervisor(BaseAgent):
    """Supervisor / Orchestrator (координатор всех агентов, human-approval, final decision)."""
    def __init__(self):
        super().__init__("Supervisor")
        self.state = {
            "positions_count": 0,
            "last_decision": None,
            "human_approved": False,
            "cycle_count": 0,
        }
        self.orchestrator = orchestrator

    def update_state(self):
        """Обновляет состояние из портфеля и risk models."""
        try:
            portfolio = self.get_portfolio()
            self.state["positions_count"] = len(portfolio.positions) if hasattr(portfolio, 'positions') else risk_manager.get_open_positions_count()
            self.state["human_approved"] = False
        except Exception as e:
            print(f"[{self.name}] Ошибка обновления state: {e}")

    def get_approval(self, proposals: list) -> bool:
        """Human-approval для покупок (rules.txt) in console for test with Enter/Esc."""
        if not proposals:
            return False
        print(f"[{self.name}] Получено {len(proposals)} proposals для подтверждения в консоли:")
        for i, p in enumerate(proposals, 1):
            signal, name, lot_cost, gap_percent = p[0], p[1], p[2], p[3]
            print(f"{i}. {name} ({lot_cost:.0f}₽ gap={gap_percent:.3f}%)")
        print("Нажмите Enter - да (покупаем), Esc - нет (15 мин на решение).")
        start_time = time.time()
        while True:
            if msvcrt.kbhit():
                key = msvcrt.getch()
                if key == b'\r':  # Enter = buy
                    print("Да, покупаем предложенные акции...")
                    for p in proposals:
                        signal = p[0]
                        try:
                            exec_result = execution_agent.execute(signal)
                            print(f"  {exec_result.message}")
                        except Exception as e:
                            print(f"  Покупка {signal.ticker or signal.figi} не выполнена: {e}")
                    self.state["human_approved"] = True
                    return True
                elif key == b'\x1b':  # Esc = no
                    print("Покупки отклонены.")
                    self.state["human_approved"] = False
                    return False
            if time.time() - start_time > 900:  # 15 min timeout
                print("Таймаут 15 мин, assume no, покупки отклонены.")
                self.state["human_approved"] = False
                return False
            time.sleep(0.1)

    def run_full_cycle(self):
        """Полный цикл: news research -> update state -> risk check -> orchestrator -> консольное подтверждение."""
        news_agent = ResearchNewsAgent("ResearchNews")
        news_agent.run()
        self.update_state()
        print(f"[{self.name}] Цикл {self.state['cycle_count'] + 1}. Позиций: {self.state['positions_count']}")

        daily_ban = settings.AUTONOMOUS_DAILY_STOP_BAN and stops_today() >= 3
        if daily_ban:
            print(f"[{self.name}] Покупки запрещены до следующего торгового дня: 3 SL за день")
            proposals = []
        elif not risk_models.can_buy_scan(self.state["positions_count"]):
            print(f"[{self.name}] Покупки заблокированы (позиций >4)")
            proposals = []
        else:
            proposals = self.orchestrator.run_once()
        try:
            sl_count = self.orchestrator.run_sell_analysis() or 0
        except Exception as e:
            print(f"[{self.name}] Анализ продажи прерван: {e}")
            sl_count = 0
        if proposals and sl_count >= 2:
            print(f"[{self.name}] В круге {sl_count} SL — новые покупки пропущены до следующего круга")
            proposals = []
        if proposals:
            self.get_approval(proposals)
        self.state["last_decision"] = "cycle_completed"
        self.state["cycle_count"] += 1
        print(f"[{self.name}] Цикл завершён. State: {self.state}")
        self.print_portfolio_snapshot()

    def print_portfolio_snapshot(self):
        from core.purchase_prices import get_price
        try:
            portfolio = self.get_portfolio()
        except Exception as e:
            print(f"Состояние портфеля не прочитано: {e}")
            return
        longs = [pos for pos in portfolio.positions if pos.quantity > 0]
        purchase_sum = 0.0
        known_now = 0.0
        missing = []
        for pos in longs:
            price = get_price(pos.figi)
            if not price:
                missing.append(pos.ticker or pos.figi)
                continue
            purchase_sum += price * pos.quantity
            known_now += pos.value
        if purchase_sum > 0:
            change = (known_now - purchase_sum) / purchase_sum
            change_text = f"{change:+.2%}"
        else:
            change_text = "нет базы"
        print("Состояние портфеля:")
        print(
            f"  Свободно: {portfolio.free_cash:,.2f} ₽ | "
            f"Всего на счёте: {portfolio.total_value:,.2f} ₽ | "
            f"Позиций: {len(longs)}"
        )
        print(
            f"  Позиции при покупке: {purchase_sum:,.2f} ₽ | "
            f"Позиции сейчас: {known_now:,.2f} ₽ | "
            f"Изменение: {change_text}"
        )
        if missing:
            print(f"  Без цены покупки, не входят в сумму: {', '.join(missing)}")


supervisor = Supervisor()
print(f"[{supervisor.name}] Инициализирован с LangGraph-style state.")
