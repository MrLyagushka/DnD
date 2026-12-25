import { useEffect, useState } from 'react'
import { api } from './api'
import type { DonateInfo } from './types'

const REQUISITE_LABELS: Record<string, string> = {
  card: '💳 Карта РФ',
  sbp_phone: '📱 СБП (телефон)',
  crypto_wallet: '🪙 Криптокошелёк',
}

function Donate({ onBack }: { onBack: () => void }) {
  const [info, setInfo] = useState<DonateInfo | null>(null)
  const [error, setError] = useState('')
  const [thanks, setThanks] = useState(false)
  const [busy, setBusy] = useState(0)
  const [copied, setCopied] = useState('')

  useEffect(() => {
    api<DonateInfo>('/api/donate/info')
      .then(setInfo)
      .catch((err: Error) => setError(err.message))
  }, [])

  const pay = async (amount: number) => {
    const tg = window.Telegram?.WebApp
    if (!tg?.openInvoice) {
      setError('Оплата звёздами доступна только внутри Telegram')
      return
    }
    setBusy(amount)
    setError('')
    try {
      const { link } = await api<{ link: string }>('/api/donate/invoice', {
        method: 'POST',
        body: JSON.stringify({ amount }),
      })
      tg.openInvoice(link, (status) => {
        setBusy(0)
        if (status === 'paid') setThanks(true)
        else if (status === 'failed') setError('Платёж не прошёл — попробуй ещё раз')
      })
    } catch (err) {
      setBusy(0)
      setError(err instanceof Error ? err.message : 'Не удалось создать счёт')
    }
  }

  const copy = async (key: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(key)
      setTimeout(() => setCopied(''), 2000)
    } catch {
      setError('Не удалось скопировать — выдели текст вручную')
    }
  }

  if (!info) {
    return (
      <section className="card">
        {error ? <p className="status status-error">{error}</p> : <p>Загружаем способы поддержки…</p>}
        <button type="button" className="btn" onClick={onBack}>← Назад</button>
      </section>
    )
  }

  const requisites = (['card', 'sbp_phone', 'crypto_wallet'] as const).filter((key) => info[key])

  return (
    <section className="card">
      <h2 className="card-title">💝 Поддержать проект</h2>
      <p className="sheet-hint">
        Донаты оплачивают сервер и ИИ-рассказчика. Спасибо, что помогаешь приключению жить!
      </p>

      {thanks && <p className="status status-ok">Спасибо за поддержку! ⭐ Платёж получен.</p>}

      {info.stars_enabled && (
        <div className="donate-stars">
          {info.amounts.map((amount) => (
            <button
              key={amount}
              type="button"
              className="btn"
              disabled={busy !== 0}
              onClick={() => void pay(amount)}
            >
              {busy === amount ? '⏳ Счёт…' : `⭐ ${amount}`}
            </button>
          ))}
        </div>
      )}

      {requisites.length > 0 && (
        <div className="donate-requisites">
          {requisites.map((key) => (
            <div key={key} className="donate-row">
              <div className="donate-row-info">
                <span className="field-label">{REQUISITE_LABELS[key]}</span>
                <span className="donate-value">{info[key]}</span>
              </div>
              <button type="button" className="btn donate-copy" onClick={() => void copy(key, info[key])}>
                {copied === key ? '✓' : '⧉'}
              </button>
            </div>
          ))}
        </div>
      )}

      {!info.stars_enabled && requisites.length === 0 && (
        <p className="sheet-hint">Способы поддержки скоро появятся.</p>
      )}

      {error && <p className="status status-error">{error}</p>}
      <button type="button" className="btn" onClick={onBack}>← Назад к настройкам</button>
    </section>
  )
}

export default Donate
