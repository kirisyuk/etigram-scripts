import azure.functions as func
import logging
import json
import os
import asyncio
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

# Определяем Function App с уровнем авторизации "Function" (требуется ключ)
app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

# --- ИЗМЕНЕНИЕ: Логика адаптирована под авторизацию пользователя через строку сессии ---
async def get_new_messages(api_id, api_hash, session_string, channel, last_id):
    """
    Подключается к Telegram и забирает новые сообщения из канала.
    """
    # Используем StringSession для авторизации по строке
    client = TelegramClient(StringSession(session_string), api_id, api_hash)
    try:
        await client.connect()
        
        # Проверяем, что авторизация прошла успешно
        if not await client.is_user_authorized():
            logging.error("Authorization failed with the provided session string.")
            raise ConnectionError("Telegram authorization failed. Please generate a new session string.")

        messages_data = []
        
        # Асинхронно итерируемся по сообщениям
        async for message in client.iter_messages(channel, min_id=last_id, limit=100):
            if message and message.text:
                messages_data.append({
                    'id': message.id,
                    'text': message.text,
                    'date': message.date.isoformat(),
                    'link': f"https://t.me/{channel}/{message.id}"
                })
                
        return messages_data
    finally:
        # Гарантированно отключаемся от клиента
        if client.is_connected():
            await client.disconnect()

# --- HTTP-триггер, который будет вызывать C# ядро ---
@app.route(route="api/v1/telegram/updates", methods=["POST"])
async def get_telegram_channel_updates(req: func.HttpRequest) -> func.HttpResponse:
    """
    Основной HTTP-эндпоинт для получения обновлений из Telegram-канала.
    """
    logging.info('Python HTTP trigger function "GetTelegramChannelUpdates" received a request.')

    try:
        req_body = req.get_json()
        channel = req_body.get("channel")
        last_id = int(req_body.get("last_id", 0))
    except (ValueError, AttributeError):
        return func.HttpResponse("Invalid JSON body. Please provide {'channel': 'your_channel'}.", status_code=400)

    if not channel:
        return func.HttpResponse("The 'channel' field is required in the request body.", status_code=400)

    try:
        # --- ИЗМЕНЕНИЕ: Читаем строку сессии вместо токена бота ---
        api_id_str = os.environ.get("TELEGRAM_API_ID")
        api_hash = os.environ.get("TELEGRAM_API_HASH")
        session_string = os.environ.get("TELEGRAM_SESSION_STRING")

        if not all([api_id_str, api_hash, session_string]):
            logging.error("One or more Telegram environment variables are not set (TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_SESSION_STRING).")
            raise ValueError("Server configuration is incomplete.")
        
        api_id = int(api_id_str)

        logging.info(f"Fetching new messages for channel '{channel}' after message ID {last_id}")
        # --- ИЗМЕНЕНИЕ: Передаем строку сессии в функцию ---
        new_posts = await get_new_messages(api_id, api_hash, session_string, channel, last_id)
        
        return func.HttpResponse(
            json.dumps(new_posts),
            mimetype="application/json",
            status_code=200
        )

    except Exception as e:
        logging.error(f"Function failed for channel '{channel}': {e}", exc_info=True)
        return func.HttpResponse(f"An internal error occurred: {e}", status_code=500)