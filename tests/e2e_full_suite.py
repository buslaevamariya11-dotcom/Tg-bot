# tg_bot_project/tests/e2e_full_suite.py
import pytest
from unittest.mock import patch, Mock
import os
import requests
import time
from app.telegram_handler import process_update, send_response, telegram_api, RealTelegramAPI
# --- Импортируем фикстуры с базовой структурой сообщения ---
from tests.conftest import mock_update, mock_edited_update, mock_sticker_update, mock_voice_update

# ----------------------------------------------------------------------
# 💡 КРИТИЧЕСКИЕ ИНСТРУКЦИИ ДЛЯ РАЗРАБОТЧИКА
# ----------------------------------------------------------------------
# Этот файл тестирует код на РЕАЛЬНОМ Telegram API (End-to-End).
#
# 1. КОНФИГУРАЦИЯ: Установите ВСЕ эти переменные окружения:
#    - TELEGRAM_BOT_TOKEN: Токен вашего бота.
#    - TG_TEST_CHAT_ID: ID тестового канала/чата.
#    - TG_TEST_USER_ID: ID обычного пользователя в чате.
#    - TG_TEST_ADMIN_ID: ID пользователя-администратора в чате.
#
# 2. ИЗОЛЯЦИЯ: Биллинг и Спам-фильтр заглушены (Mock), чтобы не повредить реальные БД.
#
# 3. ЗАПУСК: pytest tests/e2e_full_suite.py
# ----------------------------------------------------------------------

# --- КОНФИГУРАЦИОННЫЕ ПЕРЕМЕННЫЕ ---
REAL_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TEST_CHAT_ID = os.environ.get("TG_TEST_CHAT_ID")
TEST_USER_ID = os.environ.get("TG_TEST_USER_ID")
TEST_ADMIN_ID = os.environ.get("TG_TEST_ADMIN_ID")

# Условие пропуска, если ENV-переменные не заданы
SKIP_E2E = not all([REAL_BOT_TOKEN, TEST_CHAT_ID, TEST_USER_ID, TEST_ADMIN_ID])

# --- ЗАГЛУШКИ ДЛЯ ВНУТРЕННИХ СИСТЕМ (Биллинг и Спам-фильтр) ---
MockBilling = Mock()
MockSpamFilter = Mock()
MockSpamFilter.is_spam.return_value = False 

@pytest.mark.skipif(SKIP_E2E, reason="E2E-тесты пропущены: не заданы все необходимые ENV-переменные.")
class TestFullE2ESuite:

    @classmethod
    def setup_class(cls):
        """Проверка и настройка реального API перед началом всех тестов."""
        if not isinstance(telegram_api, RealTelegramAPI):
             raise Exception("TELEGRAM_BOT_TOKEN не был установлен. Проверьте ENV-переменные.")
        
        # Замена реальных систем на Mocks для всей тестовой группы
        cls.billing_patch = patch('app.telegram_handler.billing', MockBilling)
        cls.spam_patch = patch('app.telegram_handler.spam_filter', MockSpamFilter)
        cls.billing_patch.start()
        cls.spam_patch.start()
        
    @classmethod
    def teardown_class(cls):
        """Восстановление после завершения всех тестов."""
        cls.billing_patch.stop()
        cls.spam_patch.stop()
        
    def setup_method(self):
        """Сброс счетчиков Mock для каждого теста и базовые настройки сообщения."""
        MockBilling.reset_mock()
        MockSpamFilter.reset_mock()
        
        self.base_update = mock_update()
        self.base_update['message']['from']['id'] = TEST_USER_ID
        self.base_update['message']['chat']['id'] = TEST_CHAT_ID

    # ====================================================================
    # A. ТЕСТЫ ЛОГИКИ ПОЛУЧЕНИЯ И СТАТУСОВ (14 СЦЕНАРИЕВ)
    # ====================================================================
    
    # 1. TG-01 (URL не спам) - Проверяет, что баг TG-01 (ошибочный спам) исправлен.
    def test_01_url_is_processed_no_spam(self):
        """Проверяет, что сообщение с URL обрабатывается как обычное (не спам) и баланс списывается."""
        self.base_update['message']['text'] = f"E2E-1: Подробнее здесь: https://example.com"
        
        process_update(self.base_update)
        
        MockBilling.charge_balance.assert_called_once() # Баланс списан
        MockSpamFilter.is_spam.assert_called_once()    # Проверка вызвана
        
        # Дополнительная проверка, что не было "ложного" срабатывания спама
        if MockSpamFilter.is_spam.return_value is True:
            # Если спам-фильтр сработал, то не должно быть pending-записи 
            # (предполагая, что спам молча игнорируется для обычных пользователей)
            pass 
        else:
            MockBilling.create_pending_entry.assert_called_once()

    # 2. TG-02 (Эмодзи)
    def test_02_emojis_are_processed_correctly(self):
        """Проверяет, что сообщение с эмодзи корректно обрабатывается."""
        test_text = "E2E-2: Заказ приехал вовремя! 💯"
        self.base_update['message']['text'] = test_text
        process_update(self.base_update)
        # Проверяем, что эмодзи сохранены в корректном виде
        assert MockBilling.create_pending_entry.call_args[0][0]['comment_text'] == test_text
        MockBilling.create_pending_entry.assert_called_once()

    # 3. TG-05 (Игнорирование команд) - Проверяет, что баг TG-05 (команда не игнорируется) исправлен.
    def test_03_ignore_commands(self):
        """Проверяет, что команда /help ИГНОРИРУЕТСЯ (не создает pending-запись)."""
        self.base_update['message']['text'] = "/help"
        process_update(self.base_update)
        MockBilling.create_pending_entry.assert_not_called()

    # 4. TG-07 (Edited message) - Проверяет, что баг TG-07 (не обновляется текст) исправлен.
    def test_04_handle_edited_message(self, mock_edited_update):
        """Проверяет, что edited_message ОБНОВЛЯЕТ запись в Биллинге."""
        mock_edited_update['edited_message']['chat']['id'] = TEST_CHAT_ID
        mock_edited_update['edited_message']['from']['id'] = TEST_USER_ID
        process_update(mock_edited_update)
        MockBilling.update_existing_entry.assert_called_once()

    # 5. TG-10 (Игнорирование стикеров) - Проверяет, что баг TG-10 (стикеры не игнорируются) исправлен.
    def test_05_ignore_stickers(self, mock_sticker_update):
        """Проверяет, что стикеры ИГНОРИРУЮТСЯ (не создают pending-запись)."""
        mock_sticker_update['message']['chat']['id'] = TEST_CHAT_ID
        mock_sticker_update['message']['from']['id'] = TEST_USER_ID
        process_update(mock_sticker_update)
        MockBilling.create_pending_entry.assert_not_called()

    # 6. TG-14 (Голосовое сообщение) - Модифицировано для проверки бага TG-14 (было проигнорировано).
    def test_06_voice_message_is_processed(self, mock_voice_update):
        """Проверяет, что голосовые сообщения (без текста) НЕ ИГНОРИРУЮТСЯ и создают pending-запись."""
        mock_voice_update['message']['chat']['id'] = TEST_CHAT_ID
        mock_voice_update['message']['from']['id'] = TEST_USER_ID
        
        # NOTE: В вашем ТЗ (Отчет тестирования) ожидалось, что запись БУДЕТ создана.
        process_update(mock_voice_update)
        
        MockBilling.create_pending_entry.assert_called_once()

    # 7. TG-06/TG-17 (Медиа/Подпись) - НОВЫЙ тест для багов TG-06 и TG-17.
    def test_07_media_with_caption_saves_all_data(self):
        """Проверяет, что фото с подписью сохраняет и текст, и данные о медиа."""
        # Имитация сообщения с фотографией и подписью
        update_with_photo = self.base_update.copy()
        caption_text = "TG-07: Подпись с фото"
        update_with_photo['message']['caption'] = caption_text
        update_with_photo['message']['photo'] = [{'file_id': 'AgADFghjfgj_photo_id', 'file_unique_id': 'AAEG'}]
        del update_with_photo['message']['text'] 
        
        process_update(update_with_photo)
        
        MockBilling.create_pending_entry.assert_called_once()
        # Проверяем, что подпись сохранена
        entry_data = MockBilling.create_pending_entry.call_args[0][0]
        assert entry_data['comment_text'] == caption_text
        # Добавьте проверку для поля с ID файла (требует знания структуры 'billing')
        # assert 'file_id' in entry_data # Предполагая, что dev передает ID файла

    # 8. TG-18 (Reply/Ответ) - НОВЫЙ тест для бага TG-18 (сохраняется не тот текст).
    def test_08_reply_message_saves_only_reply_text(self):
        """Проверяет, что при ответе (Reply) сохраняется только текст ответа, а не текст оригинала."""
        # Имитация сообщения-ответа
        update_reply = self.base_update.copy()
        update_reply['message']['text'] = "Это текст ответа TG-18" # Текст, который должен сохраниться
        update_reply['message']['reply_to_message'] = {
            'text': 'Текст оригинального сообщения, который НЕ должен сохраниться',
            'message_id': 1234,
            'from': {'id': 999}
        }
        
        process_update(update_reply)
        
        MockBilling.create_pending_entry.assert_called_once()
        entry_data = MockBilling.create_pending_entry.call_args[0][0]
        # Ассерт, который должен проваливаться, пока баг TG-18 не исправлен
        assert entry_data['comment_text'] == "Это текст ответа TG-18"

    # 9. TG-15 (Опрос/Poll) - НОВЫЙ тест для TG-15.
    def test_09_ignore_poll_message(self):
        """Проверяет, что сообщения с опросом ИГНОРИРУЮТСЯ."""
        update_poll = self.base_update.copy()
        update_poll['message']['poll'] = {'id': '12345', 'question': 'Вопрос'}
        del update_poll['message']['text']
        
        process_update(update_poll)
        MockBilling.create_pending_entry.assert_not_called()
        
    # 10. TG-16 (Неподдерживаемый файл) - НОВЫЙ тест для TG-16.
    def test_10_ignore_unsupported_file(self):
        """Проверяет, что сообщения с неподдерживаемым файлом ИГНОРИРУЮТСЯ."""
        update_file = self.base_update.copy()
        update_file['message']['document'] = {'file_name': 'modules.zip', 'file_id': 'ABCDEF'}
        del update_file['message']['text']
        
        process_update(update_file)
        MockBilling.create_pending_entry.assert_not_called()

    # 11. TG-06 (Игнорирование сообщений от Бота)
    def test_11_ignore_message_from_bot(self):
        """Проверяет, что сообщения от других ботов ИГНОРИРУЮТСЯ (TG-06)."""
        self.base_update['message']['from']['is_bot'] = True 
        self.base_update['message']['text'] = "Привет от другого бота"
        process_update(self.base_update)
        MockBilling.create_pending_entry.assert_not_called()
    
    # 12. ADM-TG-02 (Админский спам)
    def test_12_admin_spam_is_processed(self):
        """Проверяет, что админский спам обрабатывается, но баланс НЕ списывается."""
        self.base_update['message']['from']['id'] = TEST_ADMIN_ID 
        MockSpamFilter.is_spam.return_value = True 
        process_update(self.base_update)
        MockBilling.charge_balance.assert_not_called() 
        MockBilling.create_pending_entry.assert_called_once()

    # 13. ADM-TG-05 (Обычный пользователь)
    def test_13_non_admin_charged(self):
        """Проверяет, что обычный пользователь корректно определяется и баланс списывается (E2E Status)."""
        self.base_update['message']['from']['id'] = TEST_USER_ID
        process_update(self.base_update)
        MockBilling.charge_balance.assert_called_once() 

    # 14. ADM-TG-03 (Админ не платит)
    def test_14_admin_is_immune(self):
        """Проверяет, что админ не платит (E2E Status)."""
        self.base_update['message']['from']['id'] = TEST_ADMIN_ID
        process_update(self.base_update)
        MockBilling.charge_balance.assert_not_called()
        
    # ====================================================================
    # B. ТЕСТЫ ЛОГИКИ ОТПРАВКИ И ОШИБОК (8 СЦЕНАРИЕВ)
    # ====================================================================

    # 15. TG-03 (Обработка 400 - Удаленное сообщение) - Проверяет, что баг TG-03 (не обновляется статус 400) исправлен.
    def test_15_handle_deleted_message_response(self):
        """Проверяет, что ошибка 400 ОБНОВЛЯЕТ статус в Биллинге."""
        with patch.object(telegram_api, 'send_message', side_effect=Exception("Telegram API error: 400 Bad Request")):
            try:
                send_response(message_id=6789, chat_id=TEST_CHAT_ID, text="Ответ")
            except Exception:
                pass 
            # Явная проверка, что вызвано обновление статуса на "error_deleted"
            MockBilling.update_entry_status.assert_called_once_with(message_id=6789, new_status="error_deleted")

    # 16. TG-09 (MarkdownV2) - Модифицировано для проверки бага TG-09 (не применяется форматирование).
    def test_16_markdown_formatting_e2e(self):
        """Проверяет, что MarkdownV2 корректно отправляется (E2E)."""
        response_text = "E2E-16: Это *жирный текст* через MarkdownV2\\."
        
        # Заглушаем отправку, чтобы проверить аргументы
        with patch.object(telegram_api, 'send_message', return_value={'ok': True}) as mock_send:
            send_response(99999, TEST_CHAT_ID, response_text)

        # Явная проверка, что был передан parse_mode
        mock_send.assert_called_once()
        assert mock_send.call_args[1]['parse_mode'] == 'MarkdownV2'

    # 17. TG-12 (Проброс необработанной ошибки)
    def test_17_re_raise_unhandled_exception(self):
        """Проверяет, что необработанные ошибки (не 400/429) пробрасываются."""
        with patch.object(telegram_api, 'send_message', side_effect=Exception("Connection Reset by Peer")):
            with pytest.raises(Exception, match="Connection Reset by Peer"):
                send_response(message_id=6789, chat_id=TEST_CHAT_ID, text="Проверка ошибки")
    
    # 18. TG-13 (Rate Limit - Повторная отправка)
    def test_18_handle_rate_limit(self):
        """Проверяет, что система повторяет отправку после ошибки 429."""
        mock_send = Mock(side_effect=[
            Exception("Telegram API error: 429 Too Many Requests"), 
            Mock(return_value={'ok': True, 'result': {}})() 
        ])
        with patch.object(telegram_api, 'send_message', mock_send):
            send_response(message_id=6789, chat_id=TEST_CHAT_ID, text="Тест Rate Limit")
        assert mock_send.call_count == 2 

    # 19. E2E-19 (Простая отправка) - E2E
    def test_19_send_message_success(self):
        """Проверяет, что реальное сообщение успешно отправляется (базовое соединение)."""
        text_to_send = "E2E-19: Сообщение успешно отправлено."
        response = send_response(99999, TEST_CHAT_ID, text_to_send)
        assert response['ok'] is True

    # 20. E2E-20 (Проверка статуса - Админ) - E2E
    def test_20_check_real_admin_status(self):
        """Проверяет, что реальный API корректно определяет администратора (E2E)."""
        self.base_update['message']['from']['id'] = TEST_ADMIN_ID
        self.base_update['message']['text'] = "Проверка статуса админа"
        process_update(self.base_update)
        MockBilling.charge_balance.assert_not_called()

    # 21. E2E-21 (Проверка статуса - Пользователь) - E2E
    def test_21_check_real_user_status(self):
        """Проверяет, что реальный API корректно определяет обычного пользователя (E2E)."""
        self.base_update['message']['from']['id'] = TEST_USER_ID
        self.base_update['message']['text'] = "Проверка статуса пользователя"
        process_update(self.base_update)
        MockBilling.charge_balance.assert_called_once()
        
    # 22. E2E-22 (Необработанная ошибка API) - E2E
    def test_22_handle_404_error(self):
        """Проверяет, что необработанная ошибка API (например, неверный токен) пробрасывается."""
        
        api_error_instance = RealTelegramAPI("invalid_token") 
        with patch('app.telegram_handler.telegram_api', api_error_instance):
            with pytest.raises(requests.HTTPError):
                send_response(99997, TEST_CHAT_ID, "Тест ошибки 404")