import sys
import time
import msvcrt


def ask_start() -> bool:
    print("\n" + "=" * 80)
    print("BotJopTorgoval приветствует тебя!".center(80))
    print("Начнем работу? (Enter — да / Esc — нет)".center(80))
    print("=" * 80 + "\n")
    sys.stdout.flush()
    while True:
        if msvcrt.kbhit():
            key = msvcrt.getch()
            if key in (b"\r", b"\n"):
                return True
            if key == b"\x1b":
                return False
        time.sleep(0.05)


if __name__ == "__main__":
    if not ask_start():
        print("Работа отменена.")
        input("Press Enter to close...")
        sys.exit(0)
    print("Работаю...\n")
    sys.stdout.flush()
    from agents.supervisor import supervisor
    try:
        while True:
            supervisor.run_full_cycle()
            print("Цикл завершён. Следующий через 5 мин...")
            time.sleep(300)
    except KeyboardInterrupt:
        print("\nОстановлено (Ctrl+C).")
    except Exception as e:
        print(f"Ошибка: {e}")
    finally:
        print("System shutdown.")
        input("Press Enter to close console...")
        sys.exit(0)
