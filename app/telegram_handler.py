# tg_bot_project/app/telegram_handler.py
import requests
import os
import time
from unittest.mock import Mock

# --- 1. Реализация для РЕАЛЬНОГО взаимодействия с Telegram API ---
class RealTelegramAPI:
    """Реальный класс, который делает сетевые вызовы к Telegram."""
    def __init__(self, token):
        self.base_url = f"https://api.telegram.org/bot{token}"

    def send_message(self, chat_id, text, **kwargs):
        """Отправляет реальное сообщение."""
        url = f"{self.base_url}/sendMessage"
        data = {'chat_id': chat_id, 'text': text, **kwargs}
        response = requests.post(url, data=data)
        response.raise_for_status()
        return response.json()

    def get_chat_member(self, chat_id, user_id):
        """Проверяет реальный статус пользователя."""
        url = f"{self.base_url}/getChatMember"
        data = {'chat_id': chat_id, 'user_id': user_id}
        response = requests.post(url, data=data)
        response.raise_for_status()
        return response.json().get('result', {})

# --- 2. Имитация внешних модулей (Биллинг, Спам-фильтр) ---
class Billing:
    def create_pending_entry(self, data): pass
    def update_existing_entry(self, msg_id, data): pass
    def update_entry_status(self, message_id, new_status): pass
    def charge_balance(self, user_id, amount): pass

class SpamFilter:
    def is_spam(self, text):
        return False

# --- 3. ГЛОБАЛЬНЫЕ ЗАВИСИМОСТИ (Инициализация) ---

# Чтение токена из переменной окружения
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")

# Если токен предоставлен, используем РЕАЛЬНЫЙ API, иначе — MOCK (заглушку)
if TELEGRAM_BOT_TOKEN:
    print("Инициализация: Использование RealTelegramAPI.")
    telegram_api = RealTelegramAPI(TELEGRAM_BOT_TOKEN)
else:
    print("Инициализация: Использование Mock-заглушки для API.")
    # Этот Mock - базовая заглушка, используемая в юнит-тестах
    telegram_api = Mock(
        send_message=Mock(return_value={}),
        get_chat_member=Mock(return_value={"status": "member"})
    )

# Остальные зависимости
billing = Billing()
spam_filter = SpamFilter()


def process_update(update_data):
    """Главный обработчик входящего вебхука."""
    # ... (Остальной код process_update остается без изменений) ...
    
    if "message" not in update_data:
        if "edited_message" in update_data:
            msg = update_data["edited_message"]
            if msg.get("text"):
                billing.update_existing_entry(msg["message_id"], {'text': msg["text"]})
            return
        return

    msg = update_data["message"]
    text = msg.get("text", "")
    user_id = msg["from"]["id"]
    chat_id = msg["chat"]["id"]
    
    if text.startswith('/') or "sticker" in msg or ("voice" in msg and not text):
        return 

    member_status = telegram_api.get_chat_member(chat_id, user_id)
    is_admin = member_status.get("status") in ("administrator", "creator")

    if not is_admin:
        if spam_filter.is_spam(text):
            return
        billing.charge_balance(user_id, 1)

    billing.create_pending_entry({'comment_text': text, 'user_id': user_id})


def send_response(message_id, chat_id, text):
    """Функция для отправки ответа пользователю."""
    params = {}
    
    if any(f in text for f in ('*', '_', '`')):
         params['parse_mode'] = 'MarkdownV2' 

    try:
        response = telegram_api.send_message(chat_id, text, **params)
        return response
    except Exception as e:
        error_msg = str(e)
        
        if "400 Bad Request" in error_msg:
            billing.update_entry_status(message_id=message_id, new_status="error_deleted")
        
        elif "429 Too Many Requests" in error_msg:
            time.sleep(2) # Задержка перед повтором
            try:
                telegram_api.send_message(chat_id, text, **params) 
            except Exception:
                raise
        
        else:
            raise