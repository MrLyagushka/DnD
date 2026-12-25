"""Speech-to-text via the OpenAI-compatible provider (zveno transcriptions)."""

GAME_PROMPT = (
    "Игрок диктует по-русски своё действие в настольной ролевой игре DnD. "
    "Типичные слова: проверка, кубик, урон, лечение, инвентарь, заклинание, "
    "таверна, трактирщик, подземелье, гоблин, эльф, дворф, бард, плут, паладин, "
    "рассказчик, персонаж, иду, атакую, осматриваю, говорю."
)


async def transcribe(llm, model: str, audio: bytes, filename: str, content_type: str) -> str:
    result = await llm.audio.transcriptions.create(
        model=model,
        file=(filename, audio, content_type),
        language="ru",
        prompt=GAME_PROMPT,
        temperature=0,
    )
    return result.text.strip()
