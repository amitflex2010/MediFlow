// Flat vector pictures drawn from the things a clinic handles: a calendar, a queue token, a pulse.
// Decorative only, so hidden from screen readers; colours follow the app's tokens.

export function ClinicArt() {
  return (
    <svg className="art" viewBox="0 0 520 400" aria-hidden="true">
      <circle cx="270" cy="200" r="190" fill="#fff" opacity=".07" />
      <circle cx="270" cy="200" r="130" fill="#fff" opacity=".07" />

      <g className="art-float">
        <rect x="90" y="70" width="270" height="250" rx="20" fill="#fff" />
        <path d="M90 90a20 20 0 0120-20h230a20 20 0 0120 20v34H90z" fill="#bfe3df" />
        <rect x="135" y="52" width="14" height="38" rx="7" fill="#094e4a" />
        <rect x="301" y="52" width="14" height="38" rx="7" fill="#094e4a" />
        <g fill="#e4f2f0">
          <rect x="116" y="148" width="46" height="34" rx="8" /><rect x="174" y="148" width="46" height="34" rx="8" />
          <rect x="232" y="148" width="46" height="34" rx="8" /><rect x="290" y="148" width="46" height="34" rx="8" />
          <rect x="116" y="194" width="46" height="34" rx="8" /><rect x="290" y="194" width="46" height="34" rx="8" />
          <rect x="174" y="194" width="46" height="34" rx="8" /><rect x="116" y="240" width="46" height="34" rx="8" />
          <rect x="174" y="240" width="46" height="34" rx="8" /><rect x="232" y="240" width="46" height="34" rx="8" />
        </g>
        <rect x="232" y="194" width="46" height="34" rx="8" fill="#0e6b66" />
        <path d="M245 211l7 7 13-14" fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
      </g>

      <g className="art-float late">
        <rect x="318" y="220" width="150" height="120" rx="18" fill="#fdf3e3" />
        <circle cx="352" cy="255" r="17" fill="#8a4b08" />
        <circle cx="352" cy="249" r="6" fill="#fdf3e3" /><path d="M341 265a11 9 0 0122 0z" fill="#fdf3e3" />
        <rect x="379" y="245" width="68" height="9" rx="4.500" fill="#8a4b08" opacity=".75" />
        <rect x="379" y="262" width="46" height="7" rx="3.500" fill="#8a4b08" opacity=".35" />
        <rect x="338" y="292" width="110" height="28" rx="14" fill="#fff" />
        <circle cx="356" cy="306" r="5" fill="#0d6b42" />
        <rect x="369" y="302" width="62" height="8" rx="4" fill="#0d6b42" opacity=".5" />
      </g>

      <g className="art-float early">
        <rect x="42" y="262" width="190" height="86" rx="18" fill="#fff" />
        <path d="M62 310h38l12-28 20 46 14-34 10 16h54" fill="none" stroke="#b42318" strokeWidth="4.500" strokeLinecap="round" strokeLinejoin="round" />
      </g>

      <g className="art-float late">
        <circle cx="406" cy="92" r="46" fill="#bfe3df" />
        <path d="M397 66h18v17h17v18h-17v17h-18v-17h-17V83h17z" fill="#094e4a" />
      </g>
    </svg>
  )
}

export function EmptyArt() {
  return (
    <svg width="64" height="56" viewBox="0 0 64 56" aria-hidden="true" style={{ display: 'block', margin: '0 auto .5rem' }}>
      <ellipse cx="32" cy="50" rx="26" ry="4" fill="#e4f2f0" />
      <rect x="14" y="6" width="36" height="42" rx="6" fill="#e4f2f0" />
      <rect x="24" y="2" width="16" height="9" rx="4" fill="#0e6b66" />
      <path d="M22 22h20M22 30h20M22 38h12" stroke="#7fb5b0" strokeWidth="3" strokeLinecap="round" />
    </svg>
  )
}
