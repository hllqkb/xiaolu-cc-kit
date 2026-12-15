import type { Register, ThemeSetArgs } from 'claude-code'

import { makeColors } from './make-colors.js'

// 白鹭（浅色，宣纸）和白鹭夜墨（深色），颜色取自 ~/.claude/themes/bailu*.json 和 iTerm 白鹭 profile。
const { theme, problems } = makeColors({
  label: '白鹭',
  roles: { accent: '#b5432f', danger: '#a3263a', success: '#4f6b2a', warning: '#8a6414', pro: '#6b4a6e' },
  light: {
    gray: {
      anchors: {
        'surface-0': '#f3ede1',
        'surface-1': '#f6f1e7',
        'surface-2': '#faf7f0',
        'text-primary': '#22201c',
        'text-secondary': '#4a463e',
        'text-muted': '#6b665c',
      },
    },
  },
  dark: {
    roles: { accent: '#d9654e', danger: '#e0707f', success: '#93b267', warning: '#d4a94a', pro: '#b393b6' },
    gray: {
      anchors: {
        'surface-0': '#1b1a17',
        'surface-1': '#22201c',
        'surface-2': '#2a2823',
        'surface-3': '#322f29',
        'text-primary': '#ece5d6',
        'text-secondary': '#cfc8b9',
        'text-muted': '#a39d90',
      },
    },
  },
})

const BASE: ThemeSetArgs = { colors: theme }

const LOOK: ThemeSetArgs = {
  ...BASE,
  style: {
    // 文楷不能按名字指定，只能选通用字体；12-11 试过 cursive 嫌小，定回 serif。
    Text: { fontFamily: ['serif'] },
    Heading: { fontFamily: ['serif'] },
    UserMessage: { backgroundColor: 'surface-1', radius: 10 },
  },
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const unpainted = problems.find(line => line.startsWith("Desktop won't paint"))

    if (unpainted !== undefined) {
      $.ui.toast(unpainted)
    }
    try {
      await $.theme.set(LOOK)
    } catch (error) {
      $.ui.log(String(error))
      await $.theme.set(BASE)
    }
    // 会话刚开始客户端常常还没接上，主题接上后会自动画，这里不再提示「还没画」。

    return next(e)
  })
}
