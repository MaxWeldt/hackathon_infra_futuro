"""Registra el webhook del bot de Telegram en PUBLIC_BASE_URL/webhooks/telegram (con secret_token).

Uso (desde la raíz del repo, con el .env completo y ngrok corriendo):
    python scripts/telegram_set_webhook.py           # registra y muestra el estado
    python scripts/telegram_set_webhook.py --info    # solo muestra el estado
    python scripts/telegram_set_webhook.py --borrar  # quita el webhook

Telegram necesita una URL https pública (la de ngrok). Si cambia la URL de ngrok, hay que volver a correrlo.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import config  # noqa: E402
from backend.servicios import telegram  # noqa: E402


def estado() -> dict:
    info = telegram.api("getWebhookInfo")
    print(f"  url registrada : {info.get('url') or '(ninguna)'}")
    print(f"  pendientes     : {info.get('pending_update_count')}")
    if info.get("last_error_message"):
        print(f"  último error   : {info.get('last_error_message')}")
    return info


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--info", action="store_true", help="solo mostrar el estado")
    p.add_argument("--borrar", action="store_true", help="quitar el webhook")
    args = p.parse_args(argv)
    if not config.TELEGRAM_BOT_TOKEN:
        print("Falta TELEGRAM_BOT_TOKEN en el .env (créelo con @BotFather).")
        return 1
    try:
        bot = telegram.api("getMe")
        print(f"Bot: @{bot.get('username')} ({bot.get('first_name')})")
        if args.borrar:
            telegram.api("deleteWebhook")
            print("Webhook borrado.")
        elif not args.info:
            url = telegram.url_webhook()
            if not url.startswith("https://") or "localhost" in url or "xxxx" in url:
                print(f"PUBLIC_BASE_URL no sirve para Telegram: {url} (use la URL https de ngrok)")
                return 1
            telegram.api("setWebhook", url=url, secret_token=config.TELEGRAM_WEBHOOK_SECRET,
                         allowed_updates=["message"])
            print(f"Webhook registrado: {url}")
        info = estado()
        if not args.borrar and not args.info and info.get("url") != telegram.url_webhook():
            print("OJO: la URL registrada no coincide con PUBLIC_BASE_URL.")
            return 1
    except telegram.ErrorTelegram as e:
        print(f"Error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
