export interface Archetype {
  key: string
  name: string
  description: string
  stats: Record<string, number>
  max_hp: number
  abilities: string[]
  inventory: string[]
}

export interface SkillInfo {
  key: string
  name: string
  ability: string
  ability_name: string
  proficient: boolean
  bonus: number
}

export interface Npc {
  name: string
  role: string
  attitude: string
  hp: number
  max_hp: number
  ac: number
  stats: Record<string, number>
  inventory: string[]
}

export interface Quest {
  key: string
  kind: 'campaign' | 'stage' | 'quest'
  title: string
  fact: string
  status: 'active' | 'progress' | 'done'
}

export interface ClassInfo {
  name: string
  hit_die: number
  saves: string[]
  skills: string[]
  casting: { ability: string; table: string } | null
}

export interface RaceInfo {
  name: string
  bonuses: Record<string, number>
  description: string
  traits?: string[]
  flexible?: { count: number; amount: number; exclude: string[] }
  ancestry?: boolean
  innate_cantrip?: string
}

export interface SubclassInfo {
  name: string
  grant_level: number
  features: { level: number; name: string; description: string }[]
}

export interface DragonAncestry {
  name: string
  damage: string
  breath: string
}

export interface SpellInfo {
  name: string
  level: number
  classes: string[]
}

export interface PointBuy {
  budget: number
  min: number
  max: number
  costs: Record<string, number>
}

export interface Rules {
  abilities: Record<string, string>
  difficulties: Record<string, string>
  archetypes: Archetype[]
  systems: Record<string, string>
  skills: { key: string; name: string; ability: string }[]
  classes: Record<string, ClassInfo>
  point_buy: PointBuy
  spells: Record<string, SpellInfo>
  races: Record<string, RaceInfo>
  subclasses: Record<string, Record<string, SubclassInfo>>
  dragon_ancestries: Record<string, DragonAncestry>
}

export interface CharacterSheet {
  id: number
  name: string
  archetype: string
  archetype_name: string
  backstory: string
  difficulty: string
  system: 'demo' | '5e'
  stats: Record<string, number>
  modifiers: Record<string, number>
  hp: number
  max_hp: number
  level: number
  xp: number
  xp_to_next: number
  abilities: string[]
  inventory: string[]
  class_name?: string
  race_name?: string
  proficiency_bonus?: number
  casting_ability?: string | null
  skills?: SkillInfo[]
  saves_proficient?: string[]
  saves?: Record<string, number>
  ac?: number
  hardcore?: boolean
  dead?: boolean
  fallen?: boolean
  spell_slots?: Record<string, { max: number; used: number }>
  hit_dice?: { die: number; total: number; spent: number }
  pending_asi?: number
  spells?: { key: string; name: string; level: number }[]
  race_traits?: string[]
  subclass?: {
    key: string
    name: string
    grant_level: number
    features: { name: string; description: string }[]
  }
}

export interface CheckResult {
  ability: string
  rolls: number[]
  kept: number
  modifier: number
  total: number
  dc: number
  success: boolean
  critical: boolean
  fumble: boolean
}

export interface DiceResult {
  notation: string
  rolls: number[]
  modifier: number
  total: number
}

export type RollResponse =
  | { kind: 'check'; result: CheckResult; ability_name: string }
  | { kind: 'dice'; result: DiceResult }

export interface CombatEnemy {
  name: string
  hp: number
  max_hp: number
}

export type GameCard =
  | ({ kind: 'check'; ability_name: string; reason: string } & CheckResult)
  | ({ kind: 'damage'; reason: string } & DiceResult)
  | { kind: 'hp'; hp: number; max_hp: number; delta: number; reason: string }
  | { kind: 'item'; action: 'add' | 'remove'; item: string }
  | { kind: 'fact'; key: string; fact: string; status?: 'active' | 'progress' | 'done' }
  | { kind: 'loot'; coins: string; items: string[] }
  | { kind: 'spend'; coins: string; reason: string }
  | { kind: 'combat_start'; enemies: CombatEnemy[]; order: string[]; reason: string }
  | {
      kind: 'attack'
      target: string
      kept: number
      modifier: number
      total: number
      ac: number
      hit: boolean
      critical: boolean
      fumble: boolean
      damage: number | null
      notation: string
      target_hp: number
      target_max_hp: number
      defeated: boolean
      combat_over: boolean
    }
  | {
      kind: 'enemy_attack'
      actor: string
      attack_name?: string
      kept: number
      modifier: number
      total: number
      ac: number
      hit: boolean
      damage: number | null
      hp: number
      max_hp: number
    }
  | { kind: 'combat_end'; reason: string }
  | { kind: 'death'; actor: string; hp: number; max_hp: number; hardcore?: boolean; world_over?: boolean }
  | { kind: 'gm_fix'; reason: string; changes: string }
  | {
      kind: 'xp'
      amount: number
      reason: string
      xp: number
      level: number
      xp_to_next: number
      leveled_up: boolean
      hp: number
      max_hp: number
      pending_asi?: number
    }
  | ({ kind: 'skill_check'; skill_name: string; ability_name: string; proficient: boolean; reason: string } & CheckResult)
  | ({ kind: 'save'; ability_name: string; proficient: boolean; reason: string } & CheckResult)
  | { kind: 'spell'; name: string; level: number; cantrip: boolean; slots_left?: number }
  | { kind: 'rest'; rest: 'short' | 'long'; healed?: number; hit_dice_left: number; hp: number; max_hp: number }

export interface ChatMessage {
  author?: string | null
  id: number
  role: 'user' | 'assistant'
  content: string
  cards: GameCard[]
  speakers?: string[]
  created_at: string
}

export interface HistoryResponse {
  messages: ChatMessage[]
}

export interface SlotCharacter {
  name: string
  archetype_name: string
  level: number
  hp: number
  max_hp: number
}

export interface SlotInfo {
  owner: boolean
  hardcore: boolean
  dead: boolean
  id: number
  name: string
  active: boolean
  character: SlotCharacter | null
  last_played: string | null
}

export interface SlotsResponse {
  slots: SlotInfo[]
  max_slots: number
}

export interface UserSettings {
  tts_voice: string
  tts_speed: number
  voices: string[]
}

export interface VoiceStatus {
  tts_enabled: boolean
  chars_used: number
  char_cap: number
  voice: string
  speed: number
  stt_configured: boolean
}

export interface DonateInfo {
  stars_enabled: boolean
  amounts: number[]
  card: string
  sbp_phone: string
  crypto_wallet: string
}

export interface UsageUserRow {
  tg_id: number
  username: string | null
  turns: number
  tts_chars: number
  stt: number
}

export interface UsageStats {
  month: string
  turns: number
  tts_chars: number
  stt: number
  char_cap: number
  donations_count: number
  donations_xtr: number
  users: UsageUserRow[]
}

export type SseEvent =
  | { type: 'delta'; text: string }
  | { type: 'card'; card: GameCard }
  | { type: 'done'; message_id: number; speakers: string[]; character: CharacterSheet }
  | { type: 'error'; detail: string }