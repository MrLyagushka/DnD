"""Speech-to-text via the OpenAI-compatible provider (zveno transcriptions)."""


async def transcribe(llm, model: str, audio: bytes, filename: str, content_type: str) -> str:
    result = await llm.audio.transcriptions.create(
        model=model,
        file=(filename, audio, content_type),
        language="ru",
    )
    return result.text.strip()
