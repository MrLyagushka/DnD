import type { GameCard } from './types'

type Feel = 'crit' | 'miss' | 'levelup' | 'death'

export function haptic(feel: Feel) {
  const h = window.Telegram?.WebApp?.HapticFeedback
  if (!h) return
  if (feel === 'crit') h.impactOccurred('heavy')
  else if (feel === 'miss') h.notificationOccurred('warning')
  else if (feel === 'levelup') h.notificationOccurred('success')
  else h.notificationOccurred('error')
}

export function cardHaptic(card: GameCard) {
  if (card.kind === 'death') haptic('death')
  else if (card.kind === 'xp' && card.leveled_up) haptic('levelup')
  else if ('critical' in card && card.critical) haptic('crit')
  else if (card.kind === 'attack' && !card.hit) haptic('miss')
}
