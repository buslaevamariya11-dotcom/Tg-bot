# tg_bot_project/tests/test_logic.py
import pytest
from unittest.mock import patch, call
from app import telegram_handler as handler 

# ====================================================================
# A. ФИКС. ДАННЫЕ (Дополнительные фикстуры)
# ====================================================================

@pytest.fixture
def mock_voice_update():
    """Объект update для голосового сообщения без текста (TG-14)."""
    return {
        "update_id": 12348,
        "message": {
            "message_id": 6791,
            "date": 1672531203,
            "chat": {"id": 123456, "type": "channel"},
            "from": {"id": 98765, "is_bot": False, "username": "testuser"},
            "voice": {"file_id": "VOICE_ID", "duration": 5}
        }
    }


# ====================================================================
# B. ТЕСТЫ: ПОЛУЧЕНИЕ И ОБРАБОТКА СООБЩЕНИЙ
# (TG-01, 02, 05, 07, 10, 14)
# ====================================================================

@patch('app.telegram_handler.spam_filter.is_spam')
@patch('app.telegram_handler.billing.create_pending_entry')
@patch('app.telegram_handler.telegram_api.get_chat_member', return_value={"status": "member"}) 
@patch('app.telegram_handler.billing.charge_balance')
def test_tg_01_url_not_spam_is_processed(mock_charge, mock_get_member, mock_create_entry, mock_is_spam, mock_update):
    """TG-01: Проверяем, что URL не спам и запись создается."""
    mock_is_spam.return_value = False 
    update_data = mock_update
    update_data['message']['text'] = "Подробнее здесь: https://example.com"
    handler.process_update(update_data)
    mock_create_entry.assert_called_once()
    assert "https://example.com" in mock_create_entry.call_args[0][0]['comment_text']


@patch('app.telegram_handler.spam_filter.is_spam', return_value=False)
@patch('app.telegram_handler.billing.create_pending_entry')
@patch('app.telegram_handler.telegram_api.get_chat_member', return_value={"status": "member"}) 
@patch('app.telegram_handler.billing.charge_balance')
def test_tg_02_emojis_are_processed_correctly(mock_charge, mock_get_member, mock_create_entry, mock_is_spam, mock_update):
    """TG-02: Проверяем, что сообщение с эмодзи корректно обрабатывается."""
    update_data = mock_update
    test_text = "Заказ приехал вовремя! 💯"
    update_data['message']['text'] = test_text
    handler.process_update(update_data)
    mock_create_entry.assert_called_once()
    assert mock_create_entry.call_args[0][0]['comment_text'] == test_text


@patch('app.telegram_handler.billing.create_pending_entry')
def test_tg_05_ignore_commands(mock_create_entry, mock_update):
    """TG-05: Проверяем, что команда /help ИГНОРИРУЕТСЯ."""
    update_data = mock_update
    update_data['message']['text'] = "/help"
    handler.process_update(update_data)
    mock_create_entry.assert_not_called()


@patch('app.telegram_handler.billing.update_existing_entry')
def test_tg_07_handle_edited_message(mock_update_entry, mock_edited_update):
    """TG-07: Проверяем, что edited_message КОРРЕКТНО ОБНОВЛЯЕТ запись."""
    handler.process_update(mock_edited_update)
    mock_update_entry.assert_called_once()
    assert mock_update_entry.call_args[0][1]['text'] == "Исправленный текст 2"


@patch('app.telegram_handler.billing.create_pending_entry')
def test_tg_10_ignore_stickers(mock_create_entry, mock_sticker_update):
    """TG-10: Проверяем, что стикеры ИГНОРИРУЮТСЯ."""
    handler.process_update(mock_sticker_update)
    mock_create_entry.assert_not_called()


@patch('app.telegram_handler.billing.create_pending_entry')
def test_tg_14_ignore_voice_without_text(mock_create_entry, mock_voice_update):
    """TG-14: Проверяем, что голосовые сообщения без текста ИГНОРИРУЮТСЯ."""
    handler.process_update(mock_voice_update)
    mock_create_entry.assert_not_called()


# ====================================================================
# C. ТЕСТЫ: ОТВЕТ И ОТПРАВКА
# (TG-03, 09, 12, 13)
# ====================================================================

@patch('app.telegram_handler.telegram_api.send_message')
@patch('app.telegram_handler.billing.update_entry_status')
def test_tg_03_handle_deleted_message_response(mock_update_status, mock_send_message):
    """TG-03: Проверяем, что ошибка 400 (удаленное сообщение) ОБНОВЛЯЕТ статус."""
    mock_send_message.side_effect = Exception("Telegram API error: 400 Bad Request")
    try:
        handler.send_response(message_id=6789, chat_id=123456, text="Ответ")
    except Exception:
        pass 
    mock_update_status.assert_called_once_with(message_id=6789, new_status="error_deleted")


@patch('app.telegram_handler.telegram_api.send_message')
def test_tg_09_markdown_formatting(mock_send_message):
    """TG-09: Проверяем, что устанавливается parse_mode."""
    response_text = "Это *жирный* текст."
    handler.send_response(message_id=6789, chat_id=123456, text=response_text)
    call_args = mock_send_message.call_args[1] 
    assert call_args.get('parse_mode') == 'MarkdownV2'


@patch('app.telegram_handler.telegram_api.send_message')
def test_tg_12_re_raise_unhandled_exception(mock_send_message):
    """TG-12: Проверяем, что необработанные ошибки (не 400/429) пробрасываются."""
    
    mock_send_message.side_effect = Exception("Connection Reset by Peer")
    
    # Ожидаем, что исключение будет проброшено
    with pytest.raises(Exception, match="Connection Reset by Peer"):
        handler.send_response(message_id=6789, chat_id=123456, text="Проверка ошибки")


@patch('app.telegram_handler.telegram_api.send_message')
def test_tg_13_handle_rate_limit(mock_send_message):
    """TG-13: Проверяем, что система повторяет отправку после ошибки 429."""
    mock_send_message.side_effect = [
        Exception("Telegram API error: 429 Too Many Requests"), 
        None
    ]
    handler.send_response(message_id=6789, chat_id=123456, text="Тест Rate Limit")
    assert mock_send_message.call_count == 2


# ====================================================================
# D. ТЕСТЫ: ЛОГИКА АДМИНИСТРАТОРА
# (ADM-TG-02, 03, 04, 05)
# ====================================================================

@patch('app.telegram_handler.billing.create_pending_entry')
@patch('app.telegram_handler.spam_filter.is_spam', return_value=True) 
@patch('app.telegram_handler.billing.charge_balance')
@patch('app.telegram_handler.telegram_api.get_chat_member', return_value={"status": "administrator"}) 
def test_adm_tg_02_admin_spam_is_processed(mock_get_member, mock_charge_balance, mock_is_spam, mock_create_entry, mock_update):
    """ADM-TG-02: Администраторский спам должен быть обработан и баланс НЕ списан."""
    handler.process_update(mock_update)
    mock_charge_balance.assert_not_called()
    mock_create_entry.assert_called_once()
    

@patch('app.telegram_handler.billing.charge_balance')
@patch('app.telegram_handler.telegram_api.get_chat_member')
def test_adm_tg_03_admin_is_immune(mock_get_member, mock_charge_balance, mock_update):
    """ADM-TG-03: Администратор. Проверяем, что баланс НЕ списывается."""
    mock_get_member.return_value = {"status": "administrator"}
    handler.process_update(mock_update)
    mock_charge_balance.assert_not_called()


@patch('app.telegram_handler.billing.charge_balance')
@patch('app.telegram_handler.telegram_api.get_chat_member', return_value={}) 
def test_adm_tg_04_api_failure_defaults_to_non_admin(mock_get_member, mock_charge_balance, mock_update):
    """ADM-TG-04: Если API не дает статуса, считаем пользователя обычным и списываем баланс."""
    
    with patch('app.telegram_handler.spam_filter.is_spam', return_value=False):
        handler.process_update(mock_update)
    
    # Ожидаем, что логика по умолчанию сработает, и баланс будет списан
    mock_charge_balance.assert_called_once()


@patch('app.telegram_handler.billing.charge_balance')
@patch('app.telegram_handler.telegram_api.get_chat_member')
def test_adm_tg_05_non_admin_charged(mock_get_member, mock_charge_balance, mock_update):
    """ADM-TG-05: Обычный пользователь. Проверяем, что баланс СПИСЫВАЕТСЯ."""
    mock_get_member.return_value = {"status": "member"}
    handler.process_update(mock_update)
    mock_charge_balance.assert_called_once()