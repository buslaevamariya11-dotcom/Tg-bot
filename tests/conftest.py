# tg_bot_project/tests/conftest.py
import pytest

@pytest.fixture
def mock_update():
    """Базовый объект update для нового текстового сообщения."""
    return {
        "update_id": 12345,
        "message": {
            "message_id": 6789,
            "date": 1672531200,
            "chat": {"id": 123456, "type": "channel"},
            "from": {"id": 98765, "is_bot": False, "username": "testuser"},
            "text": "Тестовое сообщение."
        }
    }

@pytest.fixture
def mock_edited_update():
    """Объект update для edited_message (TG-07)."""
    return {
        "update_id": 12346,
        "edited_message": {
            "message_id": 6789,
            "date": 1672531201,
            "chat": {"id": 123456, "type": "channel"},
            "from": {"id": 98765, "is_bot": False, "username": "testuser"},
            "text": "Исправленный текст 2"
        }
    }

@pytest.fixture
def mock_sticker_update():
    """Объект update для стикера (TG-10)."""
    return {
        "update_id": 12347,
        "message": {
            "message_id": 6790,
            "date": 1672531202,
            "chat": {"id": 123456, "type": "channel"},
            "from": {"id": 98765, "is_bot": False, "username": "testuser"},
            "sticker": {"file_id": "AAAABBBCCC", "emoji": "👍"}
        }
    }