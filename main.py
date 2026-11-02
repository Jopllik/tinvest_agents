import time
import sys
from agents.supervisor import supervisor
from core.config import settings

if __name__ == "__main__":
    print("\n" + "=" * 80)
    print("BotJopTorgoval приветствует тебя!".center(80))
    print("Начнем работу? (Enter - да / N - нет)".center(80))
    print("=" * 80 + "\n")
    answer = input("Нажмите Enter (да) или введите N (нет): ").strip().lower()
    if answer not in ['', 'y', 'yes', 'да', 'д']:
        print("Работа отменена.")
        input("Press Enter to close...")
        sys.exit(0)
    print("\n=== tinvest_agents Local Stage (.exe) ===")
    print("Human confirmation via TG bot. Auto_execute=True for sandbox test.")
    print("Send /stop in TG to shutdown remotely.\n")
    try:
        while True:
            supervisor.run_full_cycle()
            print("Cycle completed. Waiting 5 min per test...")
            time.sleep(300)
    except KeyboardInterrupt:
        print("\nStopped by user (Ctrl+C).")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        print("System shutdown.")
        input("Press Enter to close console...")
        sys.exit(0)
