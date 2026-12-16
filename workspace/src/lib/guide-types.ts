export interface GuideStep {
  id: string
  title?: string
  instruction?: string
  detail?: string
  status?: string
  actor?: string
  actor_label?: string
  url?: string
}

export interface Guide {
  item_id?: string
  steps?: GuideStep[]
  next_step?: string | null
  progress?: { completed?: number; total?: number; pct?: number }
  where_to_go?: { platform_url?: string; opportunity_url?: string; notes?: string }
}
