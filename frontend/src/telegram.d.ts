interface TelegramWebApp {
  ready(): void
  expand(): void
  initData: string
  initDataUnsafe: {
    user?: {
      id: number
      first_name?: string
      username?: string
    }
  }
  themeParams: {
    bg_color?: string
    text_color?: string
  }
  colorScheme: 'light' | 'dark'
}

interface Window {
  Telegram?: {
    WebApp?: TelegramWebApp
  }
}