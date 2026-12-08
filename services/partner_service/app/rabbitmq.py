import aio_pika
import json
from app.config import settings
import logging

logger = logging.getLogger(__name__)

async def publish_event(event_type: str, payload: dict):
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        # Обменник для партнеров:
        exchange = await channel.declare_exchange("partner_events", aio_pika.ExchangeType.TOPIC, durable=True)
        message = aio_pika.Message(
            body=json.dumps(payload).encode(),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT
        )
        await exchange.publish(message, routing_key=event_type)
    await connection.close()

async def start_consumer():
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    channel = await connection.channel()
    # Очередь для партнеров:
    queue = await channel.declare_queue("partner_service_events", durable=True)
    await queue.consume(process_message)
    return connection

async def process_message(message: aio_pika.IncomingMessage):
    async with message.process():
        data = json.loads(message.body.decode())
        logger.info(
            "RabbitMQ event received",
            extra={
                "event_type": data.get("event"),
                "routing_key": message.routing_key
            }
        )