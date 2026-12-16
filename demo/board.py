from pathlib import Path

from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import OriginValidator
from django.conf import settings
from django.core.asgi import get_asgi_application
from django.http import HttpResponse
from django.urls import path

settings.configure(
    SECRET_KEY="disposable-demo-only",
    ROOT_URLCONF=__name__,
    ALLOWED_HOSTS=["127.0.0.1", "localhost"],
    CHANNEL_LAYERS={
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {"hosts": ["redis://:fixture@127.0.0.1:6379"]},
        }
    },
)
board = Path("board.html").read_text()
urlpatterns = [path("", lambda request: HttpResponse(board))]


class Board(AsyncJsonWebsocketConsumer):
    async def connect(self):
        await self.channel_layer.group_add("board", self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard("board", self.channel_name)

    async def receive_json(self, content, **kwargs):
        if content in ("Ready", "Done"):
            await self.channel_layer.group_send(
                "board", {"type": "move", "column": content}
            )

    async def move(self, event):
        await self.send_json(event["column"])


application = ProtocolTypeRouter(
    {
        "http": get_asgi_application(),
        "websocket": OriginValidator(
            URLRouter([path("ws/", Board.as_asgi())]), ["http://127.0.0.1:8766"]
        ),
    }
)
