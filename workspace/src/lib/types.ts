export interface ApiEnvelope<T> {
  status?: string
  data?: T
  error?: string
  [key: string]: unknown
}

export interface HealthResponse {
  status: string
  version?: string
  [key: string]: unknown
}

export interface WorkspaceNotification {
  id: string | number
  title: string
  body?: string
  category?: string
  severity?: 'info' | 'warning' | 'error' | 'critical' | string
  read?: boolean
  pinned?: boolean
  created_at?: string
  [key: string]: unknown
}

export interface NotificationsResponse {
  notifications?: WorkspaceNotification[]
  unread?: number
  [key: string]: unknown
}

export interface WorkBankItem {
  id: string
  title: string
  source?: string
  status?: string
  reward?: number | string
  currency?: string
  payout?: number | string
  deadline?: string
  url?: string
  [key: string]: unknown
}

export interface WorkBankResponse {
  items?: WorkBankItem[]
  workbank?: WorkBankItem[]
  total?: number
  [key: string]: unknown
}

export interface Opportunity {
  id: string | number
  title: string
  platform?: string
  bounty?: number | string
  status?: string
  score?: number
  url?: string
  [key: string]: unknown
}

export interface OpportunitiesResponse {
  items?: Opportunity[]
  opportunities?: Opportunity[]
  [key: string]: unknown
}

export interface InvestSummary {
  total_value?: number
  total_value_usd?: number
  positions?: unknown[]
  balances?: unknown[]
  pnl?: number
  connections?: { total?: number; connected?: number }
  [key: string]: unknown
}

export interface SystemHealth {
  status?: string
  services?: Record<string, unknown>
  uptime?: number
  [key: string]: unknown
}

export interface AuthUser {
  id?: number
  username?: string
  email?: string
}

export interface LoginResponse {
  access_token: string
  refresh_token?: string
  token_type?: string
  email_verified?: boolean
  user?: AuthUser
  session?: Record<string, unknown>
}
