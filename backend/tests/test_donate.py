"""Tests for the donate API: Stars invoice links, requisites info, idempotent donation recording."""

from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

from app.api.donate import record_donation
from app.db.models import Donation
from tests.test_chat import AUTH, FakeLLM, chat_client


class FakeBot:
    def __init__(self, link: str = "https://t.me/invoice/test", error: Exception | None = None) -> None:
        self.link = link
        self.error = error
        self.calls: list[dict] = []

        async def close() -> None:
            pass

        self.session = SimpleNamespace(close=close)

    async def create_invoice_link(self, **kwargs) -> str:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.link


async def test_info_defaults(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, _app):
        info = (await client.get("/api/donate/info", headers=AUTH)).json()
        assert info == {
            "stars_enabled": True,
            "amounts": [50, 200, 500],
            "card": "",
            "sbp_phone": "",
            "crypto_wallet": "",
        }


async def test_info_shows_configured_requisites(tmp_path: Path) -> None:
    async with chat_client(
        tmp_path,
        FakeLLM([]),
        donate_card="2200 0000 0000 0000",
        donate_sbp_phone="+7 900 000-00-00",
        donate_crypto_wallet="TXYZwallet",
    ) as (client, _app):
        info = (await client.get("/api/donate/info", headers=AUTH)).json()
        assert info["card"] == "2200 0000 0000 0000"
        assert info["sbp_phone"] == "+7 900 000-00-00"
        assert info["crypto_wallet"] == "TXYZwallet"


async def test_invoice_creates_xtr_link(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, app):
        bot = FakeBot()
        app.state.bot = bot
        response = await client.post("/api/donate/invoice", json={"amount": 200}, headers=AUTH)
        assert response.status_code == 200
        assert response.json() == {"link": "https://t.me/invoice/test"}
        call = bot.calls[0]
        assert call["currency"] == "XTR"
        assert call["provider_token"] == ""
        assert call["prices"][0].amount == 200
        assert call["payload"] == "donate:200:42"


async def test_invoice_rejects_unknown_amount(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, app):
        app.state.bot = FakeBot()
        assert (await client.post("/api/donate/invoice", json={"amount": 100}, headers=AUTH)).status_code == 422


async def test_invoice_503_without_bot(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, app):
        app.state.bot = None
        assert (await client.post("/api/donate/invoice", json={"amount": 50}, headers=AUTH)).status_code == 503


async def test_invoice_502_on_provider_error(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (client, app):
        app.state.bot = FakeBot(error=RuntimeError("telegram down"))
        response = await client.post("/api/donate/invoice", json={"amount": 50}, headers=AUTH)
        assert response.status_code == 502
        assert "telegram down" in response.json()["detail"]


async def test_record_donation_idempotent(tmp_path: Path) -> None:
    async with chat_client(tmp_path, FakeLLM([])) as (_client, app):
        await record_donation(app.state.sessionmaker, tg_id=42, amount=200, charge_id="charge-1")
        await record_donation(app.state.sessionmaker, tg_id=42, amount=200, charge_id="charge-1")
        await record_donation(app.state.sessionmaker, tg_id=42, amount=50, charge_id="charge-2")
        async with app.state.sessionmaker() as session:
            rows = (await session.execute(select(Donation).order_by(Donation.id))).scalars().all()
        assert [(row.amount, row.charge_id) for row in rows] == [(200, "charge-1"), (50, "charge-2")]
        assert all(row.tg_id == 42 for row in rows)


async def test_record_donation_via_bot_handler(tmp_path: Path) -> None:
    """successful_payment handler stores the donation and thanks the user."""
    from app.bot.handlers import build_router

    async with chat_client(tmp_path, FakeLLM([])) as (_client, app):
        router = build_router(app.state.settings, app.state.sessionmaker)
        handler = next(h.callback for h in router.message.handlers if h.callback.__name__ == "successful_payment")
        answers: list[str] = []

        async def fake_answer(**kwargs):
            answers.append(kwargs["text"])

        message = SimpleNamespace(
            successful_payment=SimpleNamespace(total_amount=500, telegram_payment_charge_id="charge-x"),
            from_user=SimpleNamespace(id=42),
            answer=fake_answer,
        )
        await handler(message)
        assert answers and "500" in answers[0]
        async with app.state.sessionmaker() as session:
            row = (await session.execute(select(Donation))).scalar_one()
        assert (row.tg_id, row.amount, row.charge_id) == (42, 500, "charge-x")
