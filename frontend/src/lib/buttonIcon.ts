import type { IconName } from '../components/icons'

/** One picture per kind of action, chosen from the button's first words, so every screen agrees. */
const RULES: [RegExp, IconName][] = [
  [/^(search|find)/i, 'search'],
  [/^(register|add|new|create|issue)/i, 'plus'],
  [/^(save|update)/i, 'save'],
  [/^undo/i, 'undo'],
  [/^(cancel|reject|deactivate|remove|no show|withdraw|close|revoke)/i, 'x'],
  [/^(confirm|approve|complete|verify|mark|yes|select|check in|reactivate|activate|accept)/i, 'tick'],
  [/^book/i, 'add'],
  [/^(edit|change|amend)/i, 'edit'],
  [/^sign in/i, 'signin'],
  [/^sign out/i, 'signout'],
  [/^(email|send|invite)/i, 'mail'],
  [/^text /i, 'phone'],
  [/^call/i, 'bell'],
  [/^start/i, 'play'],
  [/priority/i, 'star'],
  [/^upload/i, 'upload'],
  [/^(download|export)/i, 'download'],
  [/^print/i, 'print'],
  [/^earlier/i, 'left'],
  [/^later/i, 'right'],
  [/^(move|reschedule)/i, 'calendar'],
  [/^(waiting|to waiting)/i, 'clock'],
  [/^switch/i, 'power'],
]

export const buttonIcon = (label: string): IconName | undefined => RULES.find(([re]) => re.test(label.trim()))?.[1]
