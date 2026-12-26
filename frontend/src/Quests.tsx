import { useEffect, useState } from 'react'
import { api } from './api'
import type { CharacterSheet, Quest } from './types'

const STEPS = [
  ['active', 'активна'],
  ['progress', 'прогресс'],
  ['done', 'выполнена'],
] as const

function QuestItem({ quest }: { quest: Quest }) {
  const reached = STEPS.findIndex(([key]) => key === quest.status)
  return (
    <li className={`quest${quest.status === 'done' ? ' quest-done' : ''}`}>
      <b>{quest.title}</b>
      <p>{quest.fact}</p>
      <ol className="quest-track" aria-label={`Статус: ${STEPS[reached]?.[1] ?? quest.status}`}>
        {STEPS.map(([key, label], i) => (
          <li key={key} className={i <= reached ? 'quest-step quest-step-on' : 'quest-step'}>
            {label}
          </li>
        ))}
      </ol>
    </li>
  )
}

function QuestCard({ title, quests }: { title: string; quests: Quest[] }) {
  if (quests.length === 0) return null
  return (
    <section className="card">
      <h2 className="card-title">{title}</h2>
      <ul className="quest-list">
        {quests.map((q) => (
          <QuestItem key={q.key} quest={q} />
        ))}
      </ul>
    </section>
  )
}

// sheet меняется после каждого хода — по нему и перечитываем журнал
function Quests({ sheet }: { sheet: CharacterSheet | null }) {
  const [quests, setQuests] = useState<Quest[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let stale = false
    api<{ quests: Quest[] }>('/api/game/quests')
      .then((data) => {
        if (stale) return
        setQuests(data.quests)
        setError('')
      })
      .catch((err: Error) => {
        if (!stale) setError(err.message)
      })
    return () => {
      stale = true
    }
  }, [sheet])

  if (error) return <section className="card"><p className="status status-error">{error}</p></section>
  if (!quests) return <section className="card"><p>Листаем журнал…</p></section>
  if (quests.length === 0) {
    return (
      <section className="card">
        <h2 className="card-title">🎯 Цели</h2>
        <p>Целей пока нет. Они появятся здесь, когда рассказчик даст тебе задание.</p>
      </section>
    )
  }
  return (
    <>
      <QuestCard title="🎯 Текущие" quests={quests.filter((q) => q.status !== 'done')} />
      <QuestCard title="✅ Выполненные" quests={quests.filter((q) => q.status === 'done')} />
    </>
  )
}

export default Quests
