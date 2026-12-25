"""User settings API: TTS voice/speed defaults, validation and persistence."""

from pathlib import Path

from tests.test_chat import AUTH, FakeLLM, chat_client


async def test_settings_defaults_update_and_validation(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        default = (await client.get("/api/settings", headers=AUTH)).json()
        assert default["tts_voice"] == "alena"
        assert default["tts_speed"] == 1.0
        assert "filipp" in default["voices"]

        updated = await client.put("/api/settings", json={"tts_voice": "jane", "tts_speed": 1.25}, headers=AUTH)
        assert updated.status_code == 200
        assert updated.json()["tts_voice"] == "jane" and updated.json()["tts_speed"] == 1.25

        again = (await client.get("/api/settings", headers=AUTH)).json()
        assert again["tts_voice"] == "jane" and again["tts_speed"] == 1.25

        bad_voice = await client.put("/api/settings", json={"tts_voice": "aidar", "tts_speed": 1.0}, headers=AUTH)
        assert bad_voice.status_code == 422
        bad_speed = await client.put("/api/settings", json={"tts_voice": "jane", "tts_speed": 2.5}, headers=AUTH)
        assert bad_speed.status_code == 422
