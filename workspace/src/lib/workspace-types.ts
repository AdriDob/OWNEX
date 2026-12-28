export interface NbaAction {
  id?: string
  item_id?: string
  title?: string
  instruction?: string
  actor_label?: string
  url?: string
  platform?: string
  reward_published?: number | null
  reward_caveat?: string
  workbank_item_id?: string | null
  pending_requirements?: Array<{ label?: string; status?: string }>
}

export interface NextActionAlternative {
  item_id?: string
  title?: string
  url?: string
  reward_published?: number | null
}

export interface NextAction {
  action?: NbaAction | null
  reason?: string
  state?: string
  alternatives?: NextActionAlternative[]
}
