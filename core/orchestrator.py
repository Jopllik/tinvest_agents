import time
from datetime import datetime
from typing import List

from core.analysis_agent import analysis_agent, AnalysisResult
from core.execution_agent import execution_agent, TradeSignal
from core.portfolio import get_portfolio
from core.instruments import load_shares_from_file
from core.risk_models import risk_models
from core.purchase_prices import get_purchase, recover_from_operations
from core.trading_calendar import as_moscow_date, trading_days_inclusive
from core.stop_cooldown import buy_blocked, record_stop


class Orchestrator:
    """
    Главный оркестратор мультиагентной системы.
    Запускает аналитика → получает сигналы → передаёт их исполнителю.
    """

    def __init__(self):
        self.name = "Orchestrator"
        self.quantity = risk_models.lots_per_position()

        # Загружаем отфильтрованный список акций
        shares = load_shares_from_file("filtered_shares.json")

        if not shares:
            print("Файл filtered_shares.json не найден или пуст. Используется запасной список.")
            self.instruments = [
                ("BBG004730N88", "SBER", 270.0),
            ]
        else:
            self.instruments = [
                (s["figi"], f"{s['ticker']} {s.get('name', '')}".strip(), s.get("lot_cost", s.get("last_price", 300.0)))
                for s in shares
            ]
            print(f"Загружено {len(self.instruments)} акций из filtered_shares.json")

        print(f"Режим исполнения: auto_execute={execution_agent.auto_execute}")

    def run_once(self):
        """Один полный цикл анализа всех инструментов"""
        print("\n" + "=" * 60)
        print(f"[{self.name}] Запуск цикла | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 60)

        # Показываем текущий портфель
        try:
            portfolio = get_portfolio()
            positions_count = len(portfolio.positions)
            print(f"Портфель: {portfolio.total_value:,.2f} ₽ | "
                  f"Свободно: {portfolio.free_cash:,.2f} ₽ | "
                  f"Позиций: {positions_count}")
        except Exception as e:
            print(f"Не удалось получить портфель: {e}")
            print("Покупки не ищем: портфель не прочитан.")
            return

        if positions_count > 4:
            print("Позиций больше 4 — новые покупки не ищем.")
            print("=" * 60)
            return

        print("-" * 60)
        buy_signals = []
        signals_found = 0
        analyzed = 0
        candle_errors = 0
        for figi, name, approx_price in self.instruments:
            print(f"\n→ Анализируем {name} ({figi})")
            analyzed += 1

            try:
                result: AnalysisResult = analysis_agent.analyze(
                    figi=figi,
                    quantity=self.quantity,
                    order_value_rub=approx_price
                )

                if "Ошибка получения свечей" in result.reason or "UNAVAILABLE" in result.reason:
                    candle_errors += 1

                print(f"  Цена: {result.current_price:.2f} | "
                      f"SMA5: {result.sma_fast:.2f} | "
                      f"SMA15: {result.sma_slow:.2f}")
                print(f"  {result.reason}")

                if result.signal:
                    signals_found += 1
                    if result.signal.action == "buy":
                        if any(p.figi == figi for p in portfolio.positions):
                            print("  Уже в портфеле — skip")
                            continue
                        if result.noise_ratio > 0.008:
                            print(f"  Шум {result.noise_ratio:.2%} > 0.80% — покупка пропущена")
                            continue
                        if buy_blocked(figi):
                            print("  SL по этой компании был менее 5 торговых дней назад — покупка пропущена")
                            continue
                        lot_cost = getattr(result.signal, 'order_value_rub', approx_price)
                        if lot_cost > portfolio.free_cash or lot_cost > 1000 or lot_cost < 0.01:
                            print(f"  Lot {lot_cost:.0f}₽ — недостаточно средств или вне лимита")
                            continue
                        gap_percent = 0.0
                        gap_rub = 0.0
                        if result.sma_slow and result.sma_slow > 0:
                            gap_percent = (result.sma_fast - result.sma_slow) / result.sma_slow * 100
                            gap_rub = result.sma_fast - result.sma_slow
                        buy_signals.append((result.signal, name, lot_cost, gap_percent, gap_rub, result))
                        print(f"  BUY сигнал собран (gap {gap_percent:.3f}%)")
                    else:
                        print("  Сигнал продажи здесь не исполняется: закроется в анализе продажи")
                else:
                    print(f"  ○ Сигнала нет")

            except Exception as e:
                print(f"  ⚠ Ошибка при анализе {name}: {e}")
                if any(k in str(e) for k in ["GetCandles", "UNAVAILABLE", "DEADLINE", "handshaker", "timed out"]):
                    candle_errors += 1

        # Basket logic per rules.txt: CHE(0-100), AVE(100-500), EXP(500-1000)
        selected = []
        if buy_signals:
            baskets = {"CHE": [], "AVE": [], "EXP": []}
            for sig_tuple in buy_signals:
                _, _, lot_cost, _, _, _ = sig_tuple
                if lot_cost < 100:
                    b = "CHE"
                elif lot_cost < 500:
                    b = "AVE"
                else:
                    b = "EXP"
                baskets[b].append(sig_tuple)
            print(f"\nКорзины: CHE={len(baskets.get('CHE',[]))}, AVE={len(baskets.get('AVE',[]))}, EXP={len(baskets.get('EXP',[]))}")

            for bname in ["CHE", "AVE", "EXP"]:
                bs = baskets.get(bname, [])
                if bs:
                    sorted_b = sorted(bs, key=lambda x: (-x[3], -x[4]))
                    strongest = sorted_b[0]
                    selected.append(strongest)
                    print(f"Strongest {bname}: {strongest[1]} gap={strongest[3]:.3f}%")

            if len(selected) < 3 and len(buy_signals) >= 3:
                used_figis = {s[0].figi for s in selected}
                remaining = [s for s in buy_signals if s[0].figi not in used_figis]
                if remaining:
                    sorted_rem = sorted(remaining, key=lambda x: (-x[3], -x[4]))
                    for s in sorted_rem:
                        if len(selected) < 3:
                            selected.append(s)
                            print(f"Дополняем strongest overall: {s[1]}")

            if len(selected) >= 3:
                print("\nПредлагаем max 3 бумаги (по корзинам/strongest):")
                for s in selected[:3]:
                    print(f"  {s[1]} ({s[2]:.0f}₽ gap={s[3]:.3f}%)")
                print("Подтверждение покупки — в консоли (Enter / Esc).")
            else:
                print(f"Годных <3 ({len(selected)}), предложение не отправляется.")

        print("\n" + "=" * 60)
        print(f"[{self.name}] Цикл завершён | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Проанализировано: {analyzed} | Ошибка получения свечей: {candle_errors} | Buy-сигналов: {len(buy_signals)}, proposals={len(selected)}")
        print("=" * 60)
        return selected[:3] if len(selected) >= 3 else []

    def _sell_lot(self, pos, reason: str):
        signal = TradeSignal(
            action="sell",
            figi=pos.figi,
            ticker=pos.ticker,
            quantity=risk_models.lots_per_position(),
            order_value_rub=pos.value,
            reason=reason,
        )
        try:
            result = execution_agent.execute(signal)
        except Exception as e:
            print(f"  Ошибка продажи {pos.ticker or pos.figi}: {e}")
            return
        if result.skipped:
            print(f"  Пропущено: {result.message}")
            return False
        if result.success:
            print(f"  Ордер исполнен: {result.order_id}")
            return True
        print(f"  Ошибка исполнения: {result.message}")
        return False

    def _purchase(self, pos):
        purchase = get_purchase(pos.figi)
        if purchase:
            return purchase
        try:
            recover_from_operations(pos.figi, pos.ticker or "")
        except Exception as e:
            print(f"  {pos.ticker or pos.figi}: цена покупки не прочитана ({e})")
            return None
        return get_purchase(pos.figi)

    def run_sell_analysis(self):
        print("\n" + "=" * 60)
        print(f"[{self.name}] Анализ продажи | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("Порядок: SL, затем TP, затем LS")
        print("=" * 60)
        try:
            portfolio = get_portfolio()
        except Exception as e:
            print(f"Анализ продажи пропущен: портфель не прочитан ({e})")
            return
        longs = [pos for pos in portfolio.positions if pos.quantity > 0]
        if not longs:
            print("Позиций 0 — анализ продажи не запускается.")
            return
        print(f"Позиций к проверке: {len(longs)}")
        today = as_moscow_date(datetime.now())
        sl_count = 0
        for pos in longs:
            label = pos.ticker or pos.name or pos.figi
            purchase = self._purchase(pos)
            if not purchase or pos.current_price <= 0:
                print(f"{label}: нет цены покупки или текущей цены — продажа пропущена")
                continue
            buy_price, bought_at = purchase
            change = (pos.current_price - buy_price) / buy_price
            print(f"{label}: покупка {buy_price:.2f} → сейчас {pos.current_price:.2f} ({change:.2%})")
            if change <= -0.01:
                print("  SL: минус 1% или больше — продаём 1 лот")
                if self._sell_lot(pos, "SL: цена на 1% ниже цены покупки лота"):
                    record_stop(pos.figi, pos.ticker or "")
                    sl_count += 1
                continue
            if change >= 0.05:
                print("  TP: плюс 5% или больше — продаём 1 лот без SMA")
                self._sell_lot(pos, "TP: цена на 5% выше цены покупки лота")
                continue
            if change >= 0.02:
                try:
                    result = analysis_agent.analyze(pos.figi, quantity=self.quantity, order_value_rub=pos.value)
                    crossed = bool(result.signal and result.signal.action == "sell")
                except Exception as e:
                    print(f"  TP: свечи не прочитаны ({e})")
                    crossed = False
                if crossed:
                    print("  TP: плюс от 2% до 5% и SMA5 пересекла SMA15 вниз — продаём 1 лот")
                    self._sell_lot(pos, "TP: фиксация прибыли по пересечению SMA")
                    continue
                print("  TP: плюс есть, нужного пересечения SMA нет")
            held_days = trading_days_inclusive(as_moscow_date(bought_at), today)
            print(f"  LS: торговых дней с покупки, включая день покупки: {held_days}")
            if held_days >= 7:
                print("  LS: 7-й торговый день — продаём 1 лот")
                self._sell_lot(pos, "LS: позиция стоит 7 торговых дней")
                continue
            print("  Остаётся в портфеле")
        return sl_count

    def run_loop(self, interval_minutes: int = 15):
        """
        Запускает оркестратор в бесконечном цикле.
        Каждые interval_minutes минут делает новый анализ.
        """
        print(f"[{self.name}] Запущен в режиме цикла (интервал {interval_minutes} мин)")
        print("Для остановки нажми Ctrl+C\n")

        try:
            while True:
                self.run_once()
                print(f"\nЖдём {interval_minutes} минут до следующего цикла...")
                time.sleep(interval_minutes * 60)
        except KeyboardInterrupt:
            print(f"\n[{self.name}] Остановлен пользователем")


# Глобальный экземпляр
orchestrator = Orchestrator()