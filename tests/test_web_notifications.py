# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
import discord
import pytest

from repositories import notification_repo
from services import notification_service


class FakeUser:
    def __init__(self):
        self.sent = []

    async def send(self, embed):
        self.sent.append(embed)


class FakeBot:
    def __init__(self, user):
        self.user = user

    def get_user(self, user_id):
        return self.user


@pytest.mark.asyncio
async def test_website_leaves_its_notifications_for_the_bot(monkeypatch):
    queued = []

    async def queue(user_id, channel_id, embed):
        queued.append((user_id, channel_id, embed))

    monkeypatch.setattr(notification_service, "_bot", None)
    monkeypatch.setattr(notification_repo, "queue_web_notification", queue)
    embed = discord.Embed(title="Unit Movement Detected")
    await notification_service._dispatch({
        1: ({"mode": "dm", "channel_id": 5}, False),
        2: ({"mode": "channel", "channel_id": 7}, False),
        3: ({"mode": "channel", "channel_id": None}, False),
    }, embed)
    assert [(user_id, channel_id) for user_id, channel_id, _ in queued] == [(1, None), (2, 7)]
    assert queued[0][2]["title"] == "Unit Movement Detected"


@pytest.mark.asyncio
async def test_bot_sends_what_the_website_left(monkeypatch):
    user = FakeUser()

    async def take(limit):
        return [{"id": 1, "user_id": 1, "channel_id": None, "embed": '{"title": "Unit Movement Detected", "type": "rich"}'}]

    monkeypatch.setattr(notification_service, "_bot", FakeBot(user))
    monkeypatch.setattr(notification_repo, "take_web_notifications", take)
    await notification_service.send_web_notifications(20)
    assert [embed.title for embed in user.sent] == ["Unit Movement Detected"]
