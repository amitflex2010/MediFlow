// One stroke, one weight. Paths are drawn on a 24 by 24 grid.
const PATHS = {
  home: 'M4 11l8-7 8 7M6 10v10h12V10M10 20v-6h4v6',
  desk: 'M3 20h18M5 20v-7h14v7M12 13V8M8 8h8a4 4 0 00-8 0z',
  queue: 'M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01',
  calendar: 'M5 5h14v15H5zM5 10h14M9 3v4M15 3v4',
  add: 'M5 5h14v15H5zM9 3v4M15 3v4M12 11v6M9 14h6',
  people: 'M9 11a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM2.5 20a6.5 6.5 0 0113 0M16 4.5a3.5 3.5 0 010 6.5M18 14.5a6.5 6.5 0 013.5 5.5',
  doctor: 'M6 4v5a4 4 0 008 0V4M10 13v2a5 5 0 0010 0v-2M20 13a2 2 0 100-4 2 2 0 000 4z',
  clinic: 'M4 20V8l8-4 8 4v12zM12 9v6M9 12h6',
  bill: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6',
  chart: 'M4 20h16M7 20v-7M12 20V5M17 20v-10',
  message: 'M4 5h16v11H9l-5 4z',
  bell: 'M6 16v-5a6 6 0 1112 0v5l2 2H4zM10 21h4',
  check: 'M5 4h14v16H5zM8.5 12l2.5 2.5 4.5-5',
  pill: 'M10 20a4.2 4.2 0 01-6-6l8-8a4.2 4.2 0 016 6zM8 10l6 6',
  flask: 'M9 3h6M10 3v6l-5 10a1.5 1.5 0 001.4 2h11.2a1.5 1.5 0 001.4-2L14 9V3M8 15h8',
  file: 'M6 3h8l4 4v14H6zM14 3v4h4M9 13h6M9 17h6',
  heart: 'M12 20S4 15 4 9.5A4.5 4.5 0 0112 7a4.5 4.5 0 018 2.500C20 15 12 20 12 20z',
  share: 'M7 12a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zM22 5.500a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zM22 18.500a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zM7 11l10-5M7 13l10 5',
  spark: 'M12 3l2 6 6 3-6 3-2 6-2-6-6-3 6-3z',
  menu: 'M4 7h16M4 12h16M4 17h16',
  search: 'M11 18a7 7 0 100-14 7 7 0 000 14zM20 20l-4-4',
  plus: 'M12 5v14M5 12h14',
  tick: 'M5 12.500l4.500 4.500L19 7.500',
  x: 'M6 6l12 12M18 6L6 18',
  save: 'M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6',
  edit: 'M4 20h4L19 9l-4-4L4 16zM13 7l4 4',
  left: 'M15 6l-6 6 6 6',
  down: 'M6 9l6 6 6-6',
  right: 'M9 6l6 6-6 6',
  signin: 'M14 4h5v16h-5M4 12h11M11 8l4 4-4 4',
  signout: 'M10 4H5v16h5M9 12h11M16 8l4 4-4 4',
  mail: 'M4 6h16v12H4zM4 7l8 6 8-6',
  phone: 'M8 3h8v18H8zM11 18h2',
  play: 'M7 5l11 7-11 7z',
  star: 'M12 4l2.400 5 5.600.700-4 3.900 1 5.400-5-2.700-5 2.700 1-5.400-4-3.900 5.600-.700z',
  upload: 'M12 16V4M7 9l5-5 5 5M5 20h14',
  download: 'M12 4v12M7 11l5 5 5-5M5 20h14',
  print: 'M7 9V4h10v5M7 17H4V9h16v8h-3M7 14h10v6H7z',
  undo: 'M8 5L4 9l4 4M4 9h10a6 6 0 010 12h-3',
  clock: 'M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v5l3 2',
  power: 'M12 3v8M7 6a8 8 0 1010 0',
  logo: 'M12 3a9 9 0 100 18 9 9 0 000-18zM7 13h2.500l1.5-4 3 7 1.5-3H18',
}
export type IconName = keyof typeof PATHS

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}
